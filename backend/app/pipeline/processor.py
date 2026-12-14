import csv
import io
import os
import chardet
import pandas as pd
import pymupdf
from PIL import Image, ImageSequence

from ..core.config import settings
from .ocr import ocr_image_file, ocr_pdf_page

PDF_EXT = {".pdf"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
SHEET_EXT = {".xlsx", ".xls", ".csv"}
SUPPORTED = tuple(PDF_EXT | IMG_EXT | SHEET_EXT)


def _load_pdf(path, result):
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise ValueError("PDF is password protected")
    if len(doc) == 0:
        raise ValueError("PDF has no pages")
    result["pages"] = len(doc)
    parts, confs = [], []
    for i, page in enumerate(doc):
        try:
            text = page.get_text()
            method = "text"
            if len(text.strip()) < settings.min_text_chars and (
                page.get_images(full=True) or not text.strip()
            ):
                ocr_res = ocr_pdf_page(page)
                text, method = ocr_res["text"], "ocr"
                confs.append(ocr_res["confidence"])
                if ocr_res["confidence"] < settings.low_ocr_confidence:
                    result["warnings"].append(
                        f"page {i + 1}: low OCR confidence ({ocr_res['confidence']})"
                    )
            result["methods"].append(method)
            parts.append(f"--- PAGE {i + 1} ---\n{text}")
            if i < settings.max_images:
                result["images"].append(page.get_pixmap(dpi=100).tobytes("png"))
        except Exception as exc:
            result["warnings"].append(f"page {i + 1} failed: {exc}")
    result["text"] = "\n".join(parts)
    if confs:
        result["ocr_confidence"] = round(sum(confs) / len(confs), 1)


def _load_image(path, result):
    with Image.open(path) as im:
        im.verify()
    pages = ocr_image_file(path)
    result["pages"] = len(pages)
    result["methods"] = ["ocr"] * len(pages)
    result["text"] = "\n".join(
        f"--- PAGE {i + 1} ---\n{p['text']}" for i, p in enumerate(pages)
    )
    result["ocr_confidence"] = round(
        sum(p["confidence"] for p in pages) / len(pages), 1
    )
    if result["ocr_confidence"] < settings.low_ocr_confidence:
        result["warnings"].append(f"low OCR confidence ({result['ocr_confidence']})")
    with Image.open(path) as im:
        for i, frame in enumerate(ImageSequence.Iterator(im)):
            if i >= settings.max_images:
                break
            f = frame.convert("RGB")
            f.thumbnail((1600, 1600))
            buf = io.BytesIO()
            f.save(buf, "PNG")
            result["images"].append(buf.getvalue())


def _load_sheet(path, ext, result):
    result["methods"] = ["spreadsheet"]
    if ext == ".csv":
        with open(path, "rb") as f:
            raw = f.read()
        enc = chardet.detect(raw[:100000])["encoding"] or "utf-8"
        txt = raw.decode(enc, errors="replace")
        try:
            dialect = csv.Sniffer().sniff(txt[:5000], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = [
            row
            for row in csv.reader(io.StringIO(txt), dialect)
            if any(c.strip() for c in row)
        ]
        if not rows:
            raise ValueError("CSV is empty")
        if len(rows) > settings.max_sheet_rows:
            result["warnings"].append(
                f"CSV truncated to {settings.max_sheet_rows} rows"
            )
            rows = rows[: settings.max_sheet_rows]
        out = io.StringIO()
        csv.writer(out).writerows(rows)
        result["text"] = "--- CSV ---\n" + out.getvalue()
        result["pages"] = 1
    else:
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
        parts = []
        for name, df in sheets.items():
            df = df.dropna(how="all").dropna(axis=1, how="all")
            if df.empty:
                result["warnings"].append(f"sheet '{name}' is empty, skipped")
                continue
            if len(df) > settings.max_sheet_rows:
                result["warnings"].append(
                    f"sheet '{name}' truncated to {settings.max_sheet_rows} rows"
                )
                df = df.head(settings.max_sheet_rows)
            parts.append(
                f"--- SHEET {name} ---\n"
                + df.fillna("").to_csv(index=False, header=False)
            )
        if not parts:
            raise ValueError("workbook has no data")
        result["text"] = "\n".join(parts)
        result["pages"] = len(parts)


def load_document(path):
    """Extract raw text, preview images, and metadata from PDF/image/spreadsheet files."""
    ext = os.path.splitext(path)[1].lower()
    result = {
        "file": path,
        "type": ext.lstrip("."),
        "pages": 0,
        "text": "",
        "images": [],
        "methods": [],
        "ocr_confidence": None,
        "warnings": [],
        "error": None,
    }
    try:
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            raise ValueError("file is empty or missing")
        if ext in PDF_EXT:
            _load_pdf(path, result)
        elif ext in IMG_EXT:
            _load_image(path, result)
        elif ext in SHEET_EXT:
            _load_sheet(path, ext, result)
        else:
            raise ValueError(f"unsupported file type: {ext}")
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result
