import datetime as dt
from decimal import Decimal

from app.db.models import Document, Invoice
from app.pipeline.cross_verify import run_cross_verification
from app.pipeline.dedup import find_duplicate_invoice


def test_duplicate_detection_separates_invoices_from_ledgers(db_session):
    d_pdf1 = Document(
        filename="inv1.pdf",
        file_hash="h1",
        file_type="pdf",
        file_size_bytes=100,
        storage_path="/tmp/1.pdf",
        status="completed",
    )
    d_pdf2 = Document(
        filename="inv2.pdf",
        file_hash="h2",
        file_type="pdf",
        file_size_bytes=100,
        storage_path="/tmp/2.pdf",
        status="completed",
    )
    d_csv = Document(
        filename="ledger.csv",
        file_hash="h3",
        file_type="csv",
        file_size_bytes=100,
        storage_path="/tmp/3.csv",
        status="completed",
    )
    db_session.add_all([d_pdf1, d_pdf2, d_csv])
    db_session.flush()

    i_pdf = Invoice(
        document_id=d_pdf1.id,
        invoice_number="INV-800",
        supplier_name="Acme Corp",
        invoice_date=dt.date(2025, 10, 1),
        total=Decimal("100.00"),
        source_method="digital_pdf",
    )
    i_csv = Invoice(
        document_id=d_csv.id,
        invoice_number="INV-800",
        supplier_name="Acme Corp",
        invoice_date=dt.date(2025, 10, 1),
        total=Decimal("100.00"),
        source_method="spreadsheet_ledger",
    )
    db_session.add_all([i_pdf, i_csv])
    db_session.commit()

    # PDF should NOT be flagged duplicate against a spreadsheet ledger
    assert (
        find_duplicate_invoice(
            db_session,
            {"invoice_number": "INV-800", "supplier_name": "Acme Corp"},
            exclude_invoice_id=i_pdf.id,
            source_method="digital_pdf",
        )
        is None
    )

    # Second PDF with same invoice_number + supplier SHOULD be flagged duplicate
    i_pdf2 = Invoice(
        document_id=d_pdf2.id,
        invoice_number="inv800",
        supplier_name="Acme Corp.",
        source_method="digital_pdf",
    )
    db_session.add(i_pdf2)
    db_session.flush()
    dup = find_duplicate_invoice(
        db_session,
        {"invoice_number": "inv800", "supplier_name": "Acme Corp."},
        exclude_invoice_id=i_pdf2.id,
        source_method="digital_pdf",
    )
    assert dup is not None and dup.id == i_pdf.id


def test_cross_verification_pdf_excel_and_pdf_pdf(db_session):
    d_pdf1 = Document(filename="p1.pdf", file_hash="p1", file_type="pdf", file_size_bytes=10, storage_path="/tmp/p1", status="completed")
    d_pdf2 = Document(filename="p2.pdf", file_hash="p2", file_type="pdf", file_size_bytes=10, storage_path="/tmp/p2", status="completed")
    d_xls = Document(filename="l.xlsx", file_hash="lx", file_type="xlsx", file_size_bytes=10, storage_path="/tmp/lx", status="completed")
    db_session.add_all([d_pdf1, d_pdf2, d_xls])
    db_session.flush()

    ip1 = Invoice(
        document_id=d_pdf1.id,
        invoice_number="INV-1",
        supplier_name="Vendor A",
        invoice_date=dt.date(2025, 9, 1),
        subtotal=Decimal("100.00"),
        tax=Decimal("10.00"),
        total=Decimal("110.00"),
        source_method="digital_pdf",
    )
    ip2 = Invoice(
        document_id=d_pdf2.id,
        invoice_number="INV-1",
        supplier_name="Vendor A",
        invoice_date=dt.date(2025, 9, 1),
        subtotal=Decimal("100.00"),
        tax=Decimal("10.00"),
        total=Decimal("110.00"),
        source_method="digital_pdf",
    )
    ix1 = Invoice(
        document_id=d_xls.id,
        invoice_number="INV-1",
        supplier_name="Vendor A",
        invoice_date=dt.date(2025, 9, 1),
        subtotal=Decimal("100.00"),
        tax=Decimal("15.00"),
        total=Decimal("115.00"),
        source_method="spreadsheet_ledger",
    )
    ix2 = Invoice(
        document_id=d_xls.id,
        invoice_number="INV-2",
        supplier_name="Vendor B",
        total=Decimal("50.00"),
        source_method="spreadsheet_ledger",
    )
    db_session.add_all([ip1, ip2, ix1, ix2])
    db_session.commit()

    # PDF vs PDF exact match
    res_pp = run_cross_verification(
        db_session,
        "pdf_pdf",
        source_document_ids=[d_pdf1.id],
        target_document_ids=[d_pdf2.id],
    )
    assert res_pp["summary"]["matched"] == 1

    # PDF vs Excel mismatch + missing_in_source
    res_pe = run_cross_verification(
        db_session,
        "pdf_excel",
        source_document_ids=[d_pdf1.id],
        target_document_ids=[d_xls.id],
    )
    assert res_pe["summary"]["mismatch"] == 1
    assert res_pe["summary"]["missing_in_source"] == 1
