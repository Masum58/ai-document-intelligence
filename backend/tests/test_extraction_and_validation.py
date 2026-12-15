import pymupdf

from app.pipeline import extractor
from app.pipeline.grounding import add_grounding, find_ungrounded_strings, null_ungrounded
from app.pipeline.pdf_stream import segment_pages_into_invoices, stream_pdf_pages
from app.pipeline.validator import validate_invoice


def test_validation_rules():
    ok_inv = {
        "invoice_number": "INV-10",
        "invoice_date": "2025-10-01",
        "supplier_name": "Northwind Traders",
        "customer_name": "Nadia Rahman",
        "subtotal": 100.0,
        "tax": 10.0,
        "shipping": 5.0,
        "discount": 5.0,
        "total": 110.0,
        "currency": "USD",
        "line_items": [
            {"description": "Desk Lamp", "quantity": 2, "unit_price": 50.0, "amount": 100.0}
        ],
    }
    res = validate_invoice(ok_inv)
    assert res["status"] == "ok" and res["errors"] == []

    bad_inv = dict(ok_inv, total=999.0, supplier_name=None)
    bad_inv["line_items"] = [
        {"description": "Desk Lamp", "quantity": 2, "unit_price": 50.0, "amount": 80.0}
    ]
    res_bad = validate_invoice(bad_inv)
    assert res_bad["status"] == "needs_review"
    assert any("missing field: supplier_name" in e for e in res_bad["errors"])
    assert any("total mismatch" in e for e in res_bad["errors"])
    assert any("sum(line items)" in e for e in res_bad["errors"])
    assert any("qty*price" in e for e in res_bad["errors"])


def test_grounding_strict_and_ocr_modes():
    source_text = (
        "Invoice #: INV-501\nSupplier: Northwind Traders\nBill To: Nadia Rahman\n"
        "Wireless Mouse 25.00\nTotal EUR 1.234,56 Discount -10.00"
    )
    data = {
        "invoice_number": "INV-501",
        "supplier_name": "Northwind Traders",
        "customer_name": "Hallucinated Buyer",
        "carrier_name": None,
        "subtotal": 1244.56,
        "tax": None,
        "shipping": None,
        "discount": 10.0,
        "total": 1234.56,
        "line_items": [{"description": "Wireless Mouse", "amount": 25.0}],
    }
    cleaned, removed = null_ungrounded(dict(data), source_text)
    assert cleaned["customer_name"] is None
    assert len(removed) == 1 and removed[0]["field"] == "customer_name"

    ocr_unverified = find_ungrounded_strings(data, "Northwnd Traders INV-501", fuzzy=True)
    assert all(u["field"] != "supplier_name" for u in ocr_unverified)

    val = add_grounding({"status": "ok", "errors": [], "warnings": []}, data, source_text)
    assert any("subtotal 1244.56 not found" in e for e in val["errors"])
    # European 1.234,56 and discount -10.00 should be grounded
    assert not any("total 1234.56" in e for e in val["errors"])
    assert not any("discount 10.0" in e for e in val["errors"])


def test_process_document_mocked_llm(tmp_path, monkeypatch):
    pdf_path = tmp_path / "sample.pdf"
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text(
        (50, 50),
        "INVOICE\nInvoice #: INV-300\nDate: 2025-11-01\nSupplier: ABC Co\nBill To: Buyer X\n"
        "Item A 100.00\nSubtotal: 100.00\nTax: 15.00\nTotal: 115.00 USD",
    )
    doc.save(pdf_path)
    doc.close()

    monkeypatch.setattr(
        extractor,
        "extract_invoice",
        lambda _txt, _imgs=(): (
            {
                "invoice_number": "INV-300",
                "invoice_date": "2025-11-01",
                "supplier_name": "ABC Co",
                "customer_name": "Buyer X",
                "carrier_name": None,
                "subtotal": 100.0,
                "tax": 15.0,
                "shipping": None,
                "discount": None,
                "total": 115.0,
                "currency": "USD",
                "line_items": [
                    {"description": "Item A", "quantity": 1, "unit_price": 100.0, "amount": 100.0}
                ],
            },
            0.0,
        ),
    )

    res = extractor.process_document(str(pdf_path))
    assert res["validation"]["status"] == "ok"
    assert res["extracted"]["invoice_number"] == "INV-300"


def test_multipage_pdf_segmentation_and_large_mapreduce(tmp_path, monkeypatch):
    # 1. Multi-invoice PDF (4 invoices x 3 pages = 12 pages)
    multi_path = tmp_path / "batch.pdf"
    doc = pymupdf.open()
    for i in range(1, 5):
        for p in range(1, 4):
            page = doc.new_page()
            txt = f"TAX INVOICE\nInvoice #: INV-{200 + i}\nPage {p} of 3\nSupplier: Delta Co\nBill To: Client {i}\n"
            if p == 3:
                txt += "Subtotal: 50.00\nTotal: 50.00 USD\n"
            page.insert_text((50, 50), txt)
    doc.save(multi_path)
    doc.close()

    streamed = stream_pdf_pages(str(multi_path), batch_size=5)
    segments = segment_pages_into_invoices(streamed["pages"])
    assert streamed["total_pages"] == 12
    assert len(segments) == 4

    # 2. Single 12-page invoice triggers map-reduce chunking
    big_path = tmp_path / "single_big.pdf"
    big = pymupdf.open()
    for p in range(1, 13):
        page = big.new_page()
        txt = f"INVOICE\nInvoice #: INV-BIG-1\nPage {p} of 12\nSupplier: MegaCorp\nBill To: BigClient\n"
        txt += f"Line item {p} 40.00\n"
        if p == 12:
            txt += "Subtotal: 120.00\nTotal: 120.00 USD\n"
        page.insert_text((50, 50), txt)
    big.save(big_path)
    big.close()

    monkeypatch.setattr(
        extractor,
        "extract_invoice",
        lambda _t, _i=(): (
            {
                "invoice_number": "INV-BIG-1",
                "invoice_date": "2025-11-05",
                "supplier_name": "MegaCorp",
                "customer_name": "BigClient",
                "carrier_name": None,
                "subtotal": 120.0,
                "tax": None,
                "shipping": None,
                "discount": None,
                "total": 120.0,
                "currency": "USD",
                "line_items": [],
            },
            0.0,
        ),
    )
    monkeypatch.setattr(
        extractor,
        "_call_gemini_structured",
        lambda _parts, _schema, retries=3: (
            {"line_items": [{"description": "Line item", "quantity": 1, "unit_price": 40.0, "amount": 40.0}]},
            0.0,
        ),
    )

    out = extractor.process_document_multi(str(big_path))
    assert out["status"] == "completed"
    assert len(out["invoices"]) == 1
    # 12 pages in chunks of 5 -> 3 calls -> 3 line items totalling 120.00
    assert len(out["invoices"][0]["extracted"]["line_items"]) == 3
    assert out["invoices"][0]["validation"]["status"] == "ok"
