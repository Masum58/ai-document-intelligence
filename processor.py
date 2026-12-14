import os, io, csv
import chardet
import pandas as pd
import pymupdf
from PIL import Image, ImageSequence
from ocr import ocr_image_file, ocr_pdf_page

MIN_TEXT_CHARS = 50
MAX_IMAGES = 6
MAX_SHEET_ROWS = 300
LOW_OCR_CONF = 60
PDF_EXT = {".pdf"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
SHEET_EXT = {".xlsx", ".xls", ".csv"}
SUPPORTED = tuple(PDF_EXT | IMG_EXT | SHEET_EXT)


def _load_pdf(path, r):
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise ValueError("PDF is password protected")
    if len(doc) == 0:
        raise ValueError("PDF has no pages")
    r["pages"] = len(doc)
    parts, confs = [], []
    for i, page in enumerate(doc):
        try:
            text = page.get_text()
            method = "text"
            if len(text.strip()) < MIN_TEXT_CHARS and (page.get_images(full=True) or not text.strip()):  # scanned page
                o = ocr_pdf_page(page)
                text, method = o["text"], "ocr"
                confs.append(o["confidence"])
                if o["confidence"] < LOW_OCR_CONF:
                    r["warnings"].append(f"page {i+1}: low OCR confidence ({o['confidence']})")
            r["methods"].append(method)
            parts.append(f"--- PAGE {i+1} ---\n{text}")
            if i < MAX_IMAGES:
                r["images"].append(page.get_pixmap(dpi=100).tobytes("png"))
        except Exception as e:
            r["warnings"].append(f"page {i+1} failed: {e}")
    r["text"] = "\n".join(parts)
    if confs:
        r["ocr_confidence"] = round(sum(confs) / len(confs), 1)


def _load_image(path, r):
    with Image.open(path) as im:
        im.verify()  # raises if corrupted
    pages = ocr_image_file(path)
    r["pages"] = len(pages)
    r["methods"] = ["ocr"] * len(pages)
    r["text"] = "\n".join(f"--- PAGE {i+1} ---\n{p['text']}" for i, p in enumerate(pages))
    r["ocr_confidence"] = round(sum(p["confidence"] for p in pages) / len(pages), 1)
    if r["ocr_confidence"] < LOW_OCR_CONF:
        r["warnings"].append(f"low OCR confidence ({r['ocr_confidence']})")
    with Image.open(path) as im:
        for i, frame in enumerate(ImageSequence.Iterator(im)):
            if i >= MAX_IMAGES:
                break
            f = frame.convert("RGB")
            f.thumbnail((1600, 1600))
            buf = io.BytesIO()
            f.save(buf, "PNG")
            r["images"].append(buf.getvalue())


def _load_sheet(path, ext, r):
    r["methods"] = ["spreadsheet"]
    if ext == ".csv":
        raw = open(path, "rb").read()
        enc = chardet.detect(raw[:100000])["encoding"] or "utf-8"
        txt = raw.decode(enc, errors="replace")
        try:
            dialect = csv.Sniffer().sniff(txt[:5000], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = [row for row in csv.reader(io.StringIO(txt), dialect)
                if any(c.strip() for c in row)]
        if not rows:
            raise ValueError("CSV is empty")
        if len(rows) > MAX_SHEET_ROWS:
            r["warnings"].append(f"CSV truncated to {MAX_SHEET_ROWS} rows")
            rows = rows[:MAX_SHEET_ROWS]
        out = io.StringIO()
        csv.writer(out).writerows(rows)
        r["text"] = "--- CSV ---\n" + out.getvalue()
        r["pages"] = 1
    else:
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
        parts = []
        for name, df in sheets.items():
            df = df.dropna(how="all").dropna(axis=1, how="all")
            if df.empty:
                r["warnings"].append(f"sheet '{name}' is empty, skipped")
                continue
            if len(df) > MAX_SHEET_ROWS:
                r["warnings"].append(f"sheet '{name}' truncated to {MAX_SHEET_ROWS} rows")
                df = df.head(MAX_SHEET_ROWS)
            parts.append(f"--- SHEET {name} ---\n" + df.fillna("").to_csv(index=False, header=False))
        if not parts:
            raise ValueError("workbook has no data")
        r["text"] = "\n".join(parts)
        r["pages"] = len(parts)


def load_document(path):
    ext = os.path.splitext(path)[1].lower()
    r = {"file": path, "type": ext.lstrip("."), "pages": 0, "text": "", "images": [],
         "methods": [], "ocr_confidence": None, "warnings": [], "error": None}
    try:
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            raise ValueError("file is empty or missing")
        if ext in PDF_EXT:
            _load_pdf(path, r)
        elif ext in IMG_EXT:
            _load_image(path, r)
        elif ext in SHEET_EXT:
            _load_sheet(path, ext, r)
        else:
            raise ValueError(f"unsupported file type: {ext}")
    except Exception as e:
        r["error"] = f"{type(e).__name__}: {e}"
    return r
