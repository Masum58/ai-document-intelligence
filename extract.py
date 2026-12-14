import os, sys, json, time, glob
from decimal import Decimal
from typing import Optional, List

from pydantic import BaseModel
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
from grounding import add_grounding, null_ungrounded, find_ungrounded_strings
from processor import load_document, SUPPORTED

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_TEXT = 30000
IN_DIR = sys.argv[1] if len(sys.argv) > 1 else "samples"
OUT_DIR = sys.argv[2] if len(sys.argv) > 2 else "output"
MIN_INTERVAL = 60.0 / int(os.getenv("RPM", "14"))   # free tier: 15 requests/min
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                      http_options=types.HttpOptions(timeout=60_000))  # ms
_last_call = [0.0]


class LineItem(BaseModel):
    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None


class Invoice(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None  # YYYY-MM-DD
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    carrier_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    shipping: Optional[float] = None
    discount: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: List[LineItem] = []


PROMPT = """You extract data from an invoice. You get extracted text and sometimes page images.
The text may come from OCR (can contain recognition errors) or from a spreadsheet
(rows of cells). Use images, when given, to understand layout and to verify OCR text.

Rules:
- Return ONLY values explicitly present in the document. If missing or unclear, return null. NEVER guess.
- supplier_name = the company that ISSUES the invoice (seller). A shipping company or
  carrier (FedEx, DHL, etc.) is NOT the supplier; put it in carrier_name.
- customer_name = the party under "Bill To" (the one billed). NOT the "Ship To" party.
- If a label exists but has no value next to it, return null for it.
- shipping = shipping/handling charge. discount = discount amount (positive number).
- currency: ISO code only if explicitly stated (e.g. text says USD). A bare "$" symbol alone is NOT enough, use null.
- Dates as YYYY-MM-DD. Numbers as plain numbers (no symbols or thousand separators).
"""


def extract(text, image_bytes, retries=3):
    """Returns (data, wait_seconds). wait_seconds = time spent on rate limiting / backoff."""
    parts = [PROMPT + "\nDOCUMENT TEXT:\n" + text[:MAX_TEXT]]
    parts += [types.Part.from_bytes(data=b, mime_type="image/png") for b in image_bytes]
    waited = 0.0
    for attempt in range(retries):
        gap = _last_call[0] + MIN_INTERVAL - time.time()
        if gap > 0:
            time.sleep(gap)
            waited += gap
        _last_call[0] = time.time()
        try:
            resp = client.models.generate_content(
                model=MODEL, contents=parts,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=Invoice, temperature=0))
            return json.loads(resp.text), waited
        except Exception as e:
            print(f"  attempt {attempt+1} failed: {str(e)[:110]}")
            back = 8 * (attempt + 1)
            time.sleep(back)
            waited += back
    return None, waited


def D(x):
    return Decimal(str(x)) if x is not None else None


def validate(inv):
    errors, warnings = [], []
    for f in ["invoice_number", "invoice_date", "supplier_name", "customer_name", "total"]:
        if inv.get(f) in (None, ""):
            errors.append(f"missing field: {f}")

    sub, tax, tot = D(inv.get("subtotal")), D(inv.get("tax")), D(inv.get("total"))
    ship, disc = D(inv.get("shipping")), D(inv.get("discount"))
    tol = Decimal("0.01")

    if sub is not None and tot is not None:
        expected = sub + (tax or 0) + (ship or 0) - (disc or 0)
        if abs(expected - tot) > tol:
            errors.append(f"total mismatch: subtotal {sub} + tax {tax or 0} + shipping {ship or 0} "
                          f"- discount {disc or 0} = {expected}, but total = {tot}")
    else:
        warnings.append("cannot verify total (subtotal or total missing)")

    if inv.get("currency") is None:
        warnings.append("currency not explicitly stated")

    items = inv.get("line_items") or []
    amounts = [D(i.get("amount")) for i in items if i.get("amount") is not None]
    if amounts and sub is not None and abs(sum(amounts) - sub) > tol:
        errors.append(f"sum(line items) {sum(amounts)} != subtotal {sub}")
    for n, i in enumerate(items, 1):
        q, p, a = D(i.get("quantity")), D(i.get("unit_price")), D(i.get("amount"))
        if None not in (q, p, a) and abs(q * p - a) > tol:
            errors.append(f"line {n}: qty*price != amount")

    return {"status": "needs_review" if errors else "ok", "errors": errors, "warnings": warnings}


def save(name, result):
    with open(os.path.join(OUT_DIR, name + ".json"), "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    files = sorted(f for f in glob.glob(IN_DIR + "/*") if f.lower().endswith(SUPPORTED))
    summary = {"ok": 0, "needs_review": 0, "failed": 0}
    for path in files:
        name = os.path.basename(path)
        t0 = time.time()
        doc = load_document(path)

        if doc["error"] or len(doc["text"].strip()) < 20:
            reason = doc["error"] or "no text could be extracted"
            save(name, {"file": path, "status": "failed", "error": reason,
                        "seconds": round(time.time() - t0, 2)})
            summary["failed"] += 1
            print(f"{name:<26} FAILED        {reason}")
            continue

        is_ocr = "ocr" in doc["methods"]
        data, waited = extract(doc["text"], doc["images"])
        if data is None:
            save(name, {"file": path, "status": "failed", "error": "LLM extraction failed",
                        "seconds": round(time.time() - t0 - waited, 2)})
            summary["failed"] += 1
            print(f"{name:<26} FAILED        LLM extraction failed")
            continue

        removed, unverified = [], []
        if is_ocr:
            # OCR text is itself error-prone: keep the model's value (it also saw the image)
            # but force manual review when the OCR text cannot confirm it.
            unverified = find_ungrounded_strings(data, doc["text"], fuzzy=True)
        else:
            data, removed = null_ungrounded(data, doc["text"])

        validation = add_grounding(validate(data), data, doc["text"], fuzzy=is_ocr)
        validation["warnings"].extend(doc["warnings"])
        for r_ in removed:
            validation["warnings"].append(
                f"{r_['field']}: model returned '{r_['value']}' which is not in the document text; removed")
        for u in unverified:
            validation["errors"].append(
                f"{u['field']} '{u['value']}' could not be verified in OCR text "
                f"(read from image) - check against the original")
            validation["status"] = "needs_review"
        conf = doc["ocr_confidence"]
        if conf is not None and conf < 60:
            validation["errors"].append(f"low OCR confidence ({conf})")
            validation["status"] = "needs_review"

        secs = round(time.time() - t0 - waited, 2)   # processing time without rate-limit waits
        save(name, {"file": path, "type": doc["type"], "pages": doc["pages"],
                    "methods": sorted(set(doc["methods"])), "ocr_confidence": conf,
                    "extracted": data, "validation": validation,
                    "removed_ungrounded": removed, "unverified_fields": unverified,
                    "source_text": doc["text"], "seconds": secs,
                    "rate_limit_wait_seconds": round(waited, 2)})
        summary[validation["status"]] += 1
        print(f"{name:<26} {validation['status']:<13} {secs}s  methods={sorted(set(doc['methods']))}  ocr_conf={conf}")
        for e in validation["errors"]:
            print(f"      - {e}")

    print(f"\nSummary: {summary}")


if __name__ == "__main__":
    main()
