import json
import threading
import time
from google import genai
from google.genai import types

from ..core.config import settings
from ..schemas.invoice import Invoice
from .grounding import add_grounding, find_ungrounded_strings, null_ungrounded
from .processor import load_document
from .validator import validate_invoice

PROMPT = """You extract data from an invoice. You get extracted text and sometimes page images.
The text may come from OCR (can contain recognition errors) or from a spreadsheet
(rows of cells). Use images, when given, to understand layout and to verify OCR text
(if OCR text has a minor character typo that contradicts a clear image or domain name, prefer the image).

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

_client_lock = threading.Lock()
_client = None
_rate_lock = threading.Lock()
_last_call = 0.0


def get_client():
    """Lazily initialize the Gemini client so importing this module never requires an API key."""
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                if not settings.gemini_api_key:
                    raise RuntimeError("GEMINI_API_KEY is not configured")
                _client = genai.Client(
                    api_key=settings.gemini_api_key,
                    http_options=types.HttpOptions(timeout=60_000),
                )
    return _client


def extract_invoice(text, image_bytes=(), retries=3):
    """Extract structured Invoice JSON via Gemini. Returns (data_dict_or_none, wait_seconds)."""
    parts = [PROMPT + "\nDOCUMENT TEXT:\n" + text[: settings.max_text_chars]]
    parts += [
        types.Part.from_bytes(data=b, mime_type="image/png") for b in image_bytes
    ]
    min_interval = 60.0 / max(1, settings.rpm_limit)
    waited = 0.0
    client = get_client()

    for attempt in range(retries):
        with _rate_lock:
            global _last_call
            gap = _last_call + min_interval - time.time()
            if gap > 0:
                time.sleep(gap)
                waited += gap
            _last_call = time.time()

        try:
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=parts,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=Invoice,
                    temperature=0,
                ),
            )
            return json.loads(resp.text), waited
        except Exception as exc:
            print(f"  attempt {attempt + 1} failed: {str(exc)[:110]}")
            back = 8 * (attempt + 1)
            time.sleep(back)
            waited += back
    return None, waited


def process_document(path):
    """Run full load -> extract -> grounding -> validation pipeline for a single file."""
    t0 = time.time()
    doc = load_document(path)
    if doc["error"] or len(doc["text"].strip()) < 20:
        reason = doc["error"] or "no text could be extracted"
        return {
            "file": path,
            "status": "failed",
            "error": reason,
            "seconds": round(time.time() - t0, 2),
        }

    is_ocr = "ocr" in doc["methods"]
    data, waited = extract_invoice(doc["text"], doc["images"])
    if data is None:
        return {
            "file": path,
            "status": "failed",
            "error": "LLM extraction failed",
            "seconds": round(time.time() - t0 - waited, 2),
        }

    removed, unverified = [], []
    if is_ocr:
        unverified = find_ungrounded_strings(data, doc["text"], fuzzy=True)
    else:
        data, removed = null_ungrounded(data, doc["text"])

    validation = add_grounding(validate_invoice(data), data, doc["text"], fuzzy=is_ocr)
    validation["warnings"].extend(doc["warnings"])
    for item in removed:
        validation["warnings"].append(
            f"{item['field']}: model returned '{item['value']}' which is not in the document text; removed"
        )
    for item in unverified:
        validation["errors"].append(
            f"{item['field']} '{item['value']}' could not be verified in OCR text "
            f"(read from image) - check against the original"
        )
        validation["status"] = "needs_review"

    conf = doc["ocr_confidence"]
    if conf is not None and conf < settings.low_ocr_confidence:
        validation["errors"].append(f"low OCR confidence ({conf})")
        validation["status"] = "needs_review"

    secs = round(time.time() - t0 - waited, 2)
    return {
        "file": path,
        "type": doc["type"],
        "pages": doc["pages"],
        "methods": sorted(set(doc["methods"])),
        "ocr_confidence": conf,
        "extracted": data,
        "validation": validation,
        "removed_ungrounded": removed,
        "unverified_fields": unverified,
        "source_text": doc["text"],
        "seconds": secs,
        "rate_limit_wait_seconds": round(waited, 2),
    }
