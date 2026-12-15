import csv
import cv2
import numpy as np
import pandas as pd
import pymupdf
from PIL import Image, ImageDraw

from app.pipeline.processor import load_document
from app.pipeline.spreadsheet import parse_spreadsheet_ledgers


def _make_invoice_image(path, rotate_deg=0.0):
    img = Image.new("RGB", (1200, 600), "white")
    draw = ImageDraw.Draw(img)
    lines = [
        "TAX INVOICE",
        "Invoice No: INV-7788",
        "Supplier: Sunrise Electronics",
        "Bill To: Nadia Rahman",
        "Subtotal: 200.00",
        "Tax: 20.00",
        "Total: 220.00 USD",
    ]
    y = 40
    for line in lines:
        draw.text((60, y), line, fill="black")
        y += 55
    if rotate_deg:
        img = img.rotate(rotate_deg, expand=False, fillcolor="white")
    img.save(path)


def test_load_digital_pdf(tmp_path):
    pdf_path = tmp_path / "digital.pdf"
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text(
        (50, 50),
        "INVOICE\nInvoice #: INV-100\nSupplier: Northwind Traders\nBill To: Buyer Co\nTotal: 150.00 USD",
    )
    doc.save(pdf_path)
    doc.close()

    res = load_document(str(pdf_path))
    assert res["error"] is None
    assert res["pages"] == 1
    assert res["methods"] == ["text"]
    assert "INV-100" in res["text"]
    assert len(res["images"]) == 1


def test_load_scanned_pdf_triggers_ocr(tmp_path):
    img_path = tmp_path / "scan.png"
    _make_invoice_image(img_path, rotate_deg=2.5)

    pdf_path = tmp_path / "scanned.pdf"
    img_doc = pymupdf.open(str(img_path))
    pdf_bytes = img_doc.convert_to_pdf()
    img_doc.close()
    pdf_path.write_bytes(pdf_bytes)

    res = load_document(str(pdf_path))
    assert res["error"] is None
    assert res["pages"] == 1
    assert res["methods"] == ["ocr"]
    assert res["ocr_confidence"] is not None and res["ocr_confidence"] > 0
    assert "INV-7788" in res["text"] or "220.00" in res["text"]


def test_load_image_and_multipage_tiff(tmp_path):
    png_path = tmp_path / "inv.png"
    _make_invoice_image(png_path)
    res_png = load_document(str(png_path))
    assert res_png["error"] is None
    assert res_png["pages"] == 1
    assert res_png["methods"] == ["ocr"]

    # Multi-page TIFF
    p1 = Image.open(png_path)
    p2 = p1.copy()
    tiff_path = tmp_path / "multi.tiff"
    p1.save(tiff_path, save_all=True, append_images=[p2])
    res_tif = load_document(str(tiff_path))
    assert res_tif["error"] is None
    assert res_tif["pages"] == 2
    assert res_tif["methods"] == ["ocr", "ocr"]


def test_load_xlsx_skips_empty_sheet_and_csv_delimiter(tmp_path):
    xlsx_path = tmp_path / "inv.xlsx"
    with pd.ExcelWriter(xlsx_path) as writer:
        pd.DataFrame([["Supplier", "ABC"], ["Total", 100]]).to_excel(
            writer, sheet_name="Invoice", header=False, index=False
        )
        pd.DataFrame().to_excel(writer, sheet_name="Empty")

    res_x = load_document(str(xlsx_path))
    assert res_x["error"] is None
    assert res_x["pages"] == 1
    assert any("empty, skipped" in w for w in res_x["warnings"])

    csv_path = tmp_path / "semi.csv"
    csv_path.write_text("Supplier;Total\nABC;100.00\n", encoding="utf-8")
    res_c = load_document(str(csv_path))
    assert res_c["error"] is None
    assert "ABC,100.00" in res_c["text"]


def test_tabular_ledger_parser(tmp_path):
    csv_path = tmp_path / "ledger.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Invoice No", "Date", "Supplier", "Customer", "Subtotal", "Tax", "Total", "Currency"])
        w.writerow(["INV-1", "2025-01-10", "Alpha Co", "Beta", "100.00", "10.00", "110.00", "USD"])
        w.writerow(["INV-2", "2025-01-11", "Alpha Co", "Gamma", "100.00", "10.00", "999.00", "USD"])

    parsed = parse_spreadsheet_ledgers(str(csv_path), ".csv")
    assert parsed is not None
    rows, _, pages = parsed
    assert pages == 1 and len(rows) == 2
    assert rows[0]["validation"]["status"] == "ok"
    assert rows[1]["validation"]["status"] == "needs_review"


def test_failure_scenarios(tmp_path):
    # Empty file
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_bytes(b"")
    assert load_document(str(empty_csv))["error"] is not None

    # Corrupted PDF
    bad_pdf = tmp_path / "bad.pdf"
    bad_pdf.write_bytes(b"not-a-valid-pdf-bytes")
    assert load_document(str(bad_pdf))["error"] is not None

    # Corrupted XLSX
    bad_xlsx = tmp_path / "bad.xlsx"
    bad_xlsx.write_bytes(b"corrupted-xlsx-payload")
    assert load_document(str(bad_xlsx))["error"] is not None

    # Password-protected PDF
    locked_pdf = tmp_path / "locked.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Secret invoice")
    doc.save(locked_pdf, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="pw", user_pw="pw")
    doc.close()
    res_locked = load_document(str(locked_pdf))
    assert res_locked["error"] is not None and "password" in res_locked["error"].lower()

    # Unsupported extension
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("hello")
    assert "unsupported" in load_document(str(txt_file))["error"].lower()
