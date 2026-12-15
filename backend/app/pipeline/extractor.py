import json
import os
import threading
import time
from typing import Callable, Dict, List, Optional
from google import genai
from google.genai import types

from ..core.config import settings
from ..schemas.invoice import Invoice, LineItemsBatch
from .grounding import add_grounding, find_ungrounded_strings, null_ungrounded
from .pdf_stream import (
    render_pdf_page_images,
    segment_pages_into_invoices,
    stream_pdf_pages,
)
from .processor import PDF_EXT, SHEET_EXT, load_document
from .spreadsheet import parse_spreadsheet_ledgers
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

LINE_ITEMS_PROMPT = """Extract ONLY the invoice line_items from these continuation pages.
Return ONLY items explicitly present in the text. Do NOT invent quantities, prices, or amounts.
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


def _call_gemini_structured(parts, schema, retries=3):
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
                    response_schema=schema,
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


def extract_invoice(text, image_bytes=(), retries=3):
    """Extract structured Invoice JSON via Gemini. Returns (data_dict_or_none, wait_seconds)."""
    parts = [PROMPT + "\nDOCUMENT TEXT:\n" + text[: settings.max_text_chars]]
    parts += [
        types.Part.from_bytes(data=b, mime_type="image/png") for b in image_bytes
    ]
    return _call_gemini_structured(parts, Invoice, retries=retries)


def _extract_large_segment(path: str, segment_pages: List[Dict]):
    """Map-reduce extraction for a single invoice spanning many pages (>10 pages)."""
    header_pages = segment_pages[:2] + segment_pages[-2:]
    seen_pnos = set()
    unique_header = []
    for p in header_pages:
        if p["page_num"] not in seen_pnos:
            seen_pnos.add(p["page_num"])
            unique_header.append(p)

    header_text = "\n".join(
        f"--- PAGE {p['page_num']} ---\n{p['text']}" for p in unique_header
    )
    imgs = render_pdf_page_images(
        path, [p["page_num"] for p in unique_header], settings.max_images
    )
    data, total_waited = extract_invoice(header_text, imgs)
    if data is None:
        return None, total_waited

    all_items = []
    chunk_size = 5
    for start in range(0, len(segment_pages), chunk_size):
        chunk = segment_pages[start : start + chunk_size]
        chunk_text = "\n".join(
            f"--- PAGE {p['page_num']} ---\n{p['text']}" for p in chunk
        )
        batch, waited = _call_gemini_structured(
            [LINE_ITEMS_PROMPT + "\nDOCUMENT TEXT:\n" + chunk_text[: settings.max_text_chars]],
            LineItemsBatch,
        )
        total_waited += waited
        if batch and batch.get("line_items"):
            all_items.extend(batch["line_items"])

    if all_items:
        data["line_items"] = all_items
    return data, total_waited


def _finalize_validation(data, source_text, methods, ocr_conf, doc_warnings):
    is_ocr = "ocr" in methods
    removed, unverified = [], []
    if is_ocr:
        unverified = find_ungrounded_strings(data, source_text, fuzzy=True)
    else:
        data, removed = null_ungrounded(data, source_text)

    validation = add_grounding(validate_invoice(data), data, source_text, fuzzy=is_ocr)
    validation["warnings"].extend(doc_warnings)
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

    if ocr_conf is not None and ocr_conf < settings.low_ocr_confidence:
        validation["errors"].append(f"low OCR confidence ({ocr_conf})")
        validation["status"] = "needs_review"

    return data, validation, removed, unverified


def process_document(path):
    """Run single-invoice pipeline (used by batch evaluation scripts)."""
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

    data, waited = extract_invoice(doc["text"], doc["images"])
    if data is None:
        return {
            "file": path,
            "status": "failed",
            "error": "LLM extraction failed",
            "seconds": round(time.time() - t0 - waited, 2),
        }

    data, validation, removed, unverified = _finalize_validation(
        data, doc["text"], doc["methods"], doc["ocr_confidence"], doc["warnings"]
    )
    secs = round(time.time() - t0 - waited, 2)
    return {
        "file": path,
        "type": doc["type"],
        "pages": doc["pages"],
        "methods": sorted(set(doc["methods"])),
        "ocr_confidence": doc["ocr_confidence"],
        "extracted": data,
        "validation": validation,
        "removed_ungrounded": removed,
        "unverified_fields": unverified,
        "source_text": doc["text"],
        "seconds": secs,
        "rate_limit_wait_seconds": round(waited, 2),
    }


def process_document_multi(
    path: str,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> Dict:
    """Production pipeline supporting 1000-page PDFs, multi-invoice segmentation, and ledger sheets."""
    t0 = time.time()
    ext = os.path.splitext(path)[1].lower()
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return {
            "file": path,
            "status": "failed",
            "error": "ValueError: file is empty or missing",
            "seconds": round(time.time() - t0, 2),
        }

    # 1. Tabular multi-row Excel/CSV ledger fast path (no LLM hallucinations, unlimited rows)
    if ext in SHEET_EXT:
        try:
            ledger_res = parse_spreadsheet_ledgers(path, ext)
        except Exception as exc:
            return {
                "file": path,
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
                "seconds": round(time.time() - t0, 2),
            }
        if ledger_res is not None:
            ledger_invoices, raw_preview, page_count = ledger_res
            if progress_cb:
                progress_cb(page_count, page_count)
            return {
                "file": path,
                "type": ext.lstrip("."),
                "status": "completed",
                "pages": page_count,
                "methods": ["spreadsheet_ledger"],
                "ocr_confidence": None,
                "source_text": raw_preview,
                "invoices": [
                    {
                        "page_start": item["row_number"],
                        "page_end": item["row_number"],
                        "source_method": item["source_method"],
                        "extracted": item["extracted"],
                        "validation": item["validation"],
                    }
                    for item in ledger_invoices
                ],
                "seconds": round(time.time() - t0, 2),
                "rate_limit_wait_seconds": 0.0,
            }

    # 2. Streaming PDF path (supports 1000-page PDFs + multi-invoice segmentation)
    if ext in PDF_EXT:
        try:
            streamed = stream_pdf_pages(path, progress_cb=progress_cb)
        except Exception as exc:
            return {
                "file": path,
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
                "seconds": round(time.time() - t0, 2),
            }

        full_text = "\n".join(
            f"--- PAGE {p['page_num']} ---\n{p['text']}" for p in streamed["pages"]
        )
        if len(full_text.strip()) < 20:
            return {
                "file": path,
                "status": "failed",
                "error": "no text could be extracted",
                "seconds": round(time.time() - t0, 2),
            }

        segments = segment_pages_into_invoices(streamed["pages"])
        invoices_out = []
        total_waited = 0.0
        for seg in segments:
            seg_text = "\n".join(
                f"--- PAGE {p['page_num']} ---\n{p['text']}" for p in seg
            )
            seg_methods = sorted({p["method"] for p in seg})
            seg_confs = [p["ocr_confidence"] for p in seg if p["ocr_confidence"] is not None]
            seg_conf = round(sum(seg_confs) / len(seg_confs), 1) if seg_confs else None

            if len(seg) > 10:
                data, waited = _extract_large_segment(path, seg)
            else:
                imgs = render_pdf_page_images(
                    path, [p["page_num"] for p in seg], settings.max_images
                )
                data, waited = extract_invoice(seg_text, imgs)
            total_waited += waited

            if data is None:
                continue

            seg_warnings = [p["warning"] for p in seg if p.get("warning")]
            data, validation, _, _ = _finalize_validation(
                data, seg_text, seg_methods, seg_conf, seg_warnings
            )
            invoices_out.append(
                {
                    "page_start": seg[0]["page_num"],
                    "page_end": seg[-1]["page_num"],
                    "source_method": "ocr" if "ocr" in seg_methods else "digital_pdf",
                    "extracted": data,
                    "validation": validation,
                }
            )

        if not invoices_out:
            return {
                "file": path,
                "status": "failed",
                "error": "LLM extraction failed for all PDF segments",
                "seconds": round(time.time() - t0 - total_waited, 2),
            }

        return {
            "file": path,
            "type": "pdf",
            "status": "completed",
            "pages": streamed["total_pages"],
            "methods": streamed["methods"],
            "ocr_confidence": streamed["ocr_confidence"],
            "source_text": full_text[:200000],
            "invoices": invoices_out,
            "seconds": round(time.time() - t0 - total_waited, 2),
            "rate_limit_wait_seconds": round(total_waited, 2),
        }

    # 3. Single-image or single-invoice spreadsheet fallback
    single = process_document(path)
    if single.get("status") == "failed":
        return single
    if progress_cb:
        progress_cb(single["pages"], single["pages"])
    return {
        "file": path,
        "type": single["type"],
        "status": "completed",
        "pages": single["pages"],
        "methods": single["methods"],
        "ocr_confidence": single["ocr_confidence"],
        "source_text": single["source_text"],
        "invoices": [
            {
                "page_start": 1,
                "page_end": max(1, single["pages"]),
                "source_method": (
                    "ocr"
                    if "ocr" in single["methods"]
                    else "spreadsheet"
                    if "spreadsheet" in single["methods"]
                    else "digital_pdf"
                ),
                "extracted": single["extracted"],
                "validation": single["validation"],
            }
        ],
        "seconds": single["seconds"],
        "rate_limit_wait_seconds": single["rate_limit_wait_seconds"],
    }
