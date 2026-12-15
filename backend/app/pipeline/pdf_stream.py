import re
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List, Optional

import pymupdf

from ..core.config import settings
from .ocr import ocr_pdf_page

_INV_NUM_RE = re.compile(
    r"(?:inv(?:oice)?\s*(?:#|no\.?|number)?\s*[:#]?\s*)([A-Z0-9][A-Z0-9\-/]{2,})",
    re.IGNORECASE,
)
_PAGE_ONE_RE = re.compile(r"\bpage\s+1\s*(?:of|/)\s*\d+\b", re.IGNORECASE)
_HEADER_RE = re.compile(r"\b(?:tax\s+invoice|proforma\s+invoice|invoice|receipt)\b", re.IGNORECASE)
_BILL_TO_RE = re.compile(r"\b(?:bill\s*to|billed\s*to|customer)\b", re.IGNORECASE)
_TOTAL_RE = re.compile(r"\b(?:grand\s+total|amount\s+due|balance\s+due|total\s+amount|total)\b", re.IGNORECASE)


def _extract_inv_num_hint(text: str) -> Optional[str]:
    for m in _INV_NUM_RE.finditer(text[:1500]):
        cand = re.sub(r"[^a-z0-9]", "", m.group(1).lower())
        # Filter out generic words like "number" or "date"
        if len(cand) >= 3 and any(ch.isdigit() for ch in cand):
            return cand
    return None


def _process_single_pdf_page(path: str, page_idx: int) -> Dict:
    """Open page independently so ThreadPoolExecutor workers never share a mutable MuPDF document."""
    with pymupdf.open(path) as doc:
        page = doc[page_idx]
        text = page.get_text() or ""
        method = "text"
        conf = None
        warning = None
        if len(text.strip()) < settings.min_text_chars and (
            page.get_images(full=True) or not text.strip()
        ):
            ocr_res = ocr_pdf_page(page)
            text = ocr_res["text"]
            method = "ocr"
            conf = ocr_res["confidence"]
            if conf < settings.low_ocr_confidence:
                warning = f"page {page_idx + 1}: low OCR confidence ({conf})"
        return {
            "page_num": page_idx + 1,
            "text": text,
            "method": method,
            "ocr_confidence": conf,
            "warning": warning,
        }


def stream_pdf_pages(
    path: str,
    batch_size: int = 20,
    max_workers: int = 4,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> Dict:
    """Stream PDF pages in memory-safe batches with parallel OCR for scanned pages."""
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("PDF is password protected")
        total_pages = len(doc)
        if total_pages == 0:
            raise ValueError("PDF has no pages")

        # Fast first pass: read native text flags to avoid re-opening digital pages in threads
        digital_pages: Dict[int, str] = {}
        ocr_indices: List[int] = []
        for idx, page in enumerate(doc):
            txt = page.get_text() or ""
            if len(txt.strip()) < settings.min_text_chars and (
                page.get_images(full=True) or not txt.strip()
            ):
                ocr_indices.append(idx)
            else:
                digital_pages[idx] = txt

    pages: List[Optional[Dict]] = [None] * total_pages
    warnings: List[str] = []
    ocr_confs: List[float] = []

    processed = 0
    for start in range(0, total_pages, batch_size):
        end = min(start + batch_size, total_pages)
        batch_ocr = [i for i in range(start, end) if i in ocr_indices]

        for i in range(start, end):
            if i in digital_pages:
                pages[i] = {
                    "page_num": i + 1,
                    "text": digital_pages[i],
                    "method": "text",
                    "ocr_confidence": None,
                    "warning": None,
                }

        if batch_ocr:
            with ThreadPoolExecutor(max_workers=min(max_workers, len(batch_ocr))) as pool:
                for res in pool.map(lambda idx: _process_single_pdf_page(path, idx), batch_ocr):
                    p_idx = res["page_num"] - 1
                    pages[p_idx] = {
                        "page_num": res["page_num"],
                        "text": res["text"],
                        "method": res["method"],
                        "ocr_confidence": res["ocr_confidence"],
                        "warning": res["warning"],
                    }
                    if res["ocr_confidence"] is not None:
                        ocr_confs.append(res["ocr_confidence"])
                    if res["warning"]:
                        warnings.append(res["warning"])

        processed = end
        if progress_cb:
            progress_cb(processed, total_pages)

    avg_conf = round(sum(ocr_confs) / len(ocr_confs), 1) if ocr_confs else None
    return {
        "total_pages": total_pages,
        "pages": pages,
        "warnings": warnings,
        "ocr_confidence": avg_conf,
        "methods": sorted({p["method"] for p in pages if p}),
    }


def segment_pages_into_invoices(pages: List[Dict]) -> List[List[Dict]]:
    """Group streamed PDF pages into logical invoice segments."""
    if not pages:
        return []
    if len(pages) == 1:
        return [pages]

    segments: List[List[Dict]] = [[pages[0]]]
    current_inv = _extract_inv_num_hint(pages[0]["text"])

    for page in pages[1:]:
        txt = page["text"] or ""
        prev_txt = segments[-1][-1]["text"] or ""
        inv_hint = _extract_inv_num_hint(txt)

        new_invoice = False
        if inv_hint and current_inv and inv_hint != current_inv:
            new_invoice = True
        elif _PAGE_ONE_RE.search(txt[:600]):
            new_invoice = True
        elif (
            _TOTAL_RE.search(prev_txt[-1200:])
            and _HEADER_RE.search(txt[:500])
            and (_BILL_TO_RE.search(txt[:1000]) or inv_hint is not None)
        ):
            new_invoice = True

        if new_invoice:
            segments.append([page])
            current_inv = inv_hint
        else:
            segments[-1].append(page)
            if not current_inv and inv_hint:
                current_inv = inv_hint

    return segments


def render_pdf_page_images(path: str, page_numbers: List[int], max_images: int) -> List[bytes]:
    """Render specific 1-based page numbers to PNG bytes on demand (never holding whole PDF in RAM)."""
    images: List[bytes] = []
    if not page_numbers:
        return images
    with pymupdf.open(path) as doc:
        for pno in page_numbers[:max_images]:
            if 1 <= pno <= len(doc):
                images.append(doc[pno - 1].get_pixmap(dpi=100).tobytes("png"))
    return images
