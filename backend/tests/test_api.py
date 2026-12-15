import datetime as dt
from decimal import Decimal

from app.core.config import settings
from app.db.models import Document, Invoice, InvoiceLineItem, ValidationIssue


def test_upload_security_validation_and_dispatch(api_client):
    # Unsupported extension rejected
    r_bad_ext = api_client.post(
        "/api/v1/documents/upload",
        files={"files": ("malware.exe", b"hello", "application/octet-stream")},
    )
    assert r_bad_ext.status_code == 400

    # Executable signature disguised as PDF rejected
    r_fake_pdf = api_client.post(
        "/api/v1/documents/upload",
        files={"files": ("evil.pdf", b"MZ\x90\x00fake", "application/pdf")},
    )
    assert r_fake_pdf.status_code == 400

    # Valid upload accepted and queued
    r_ok = api_client.post(
        "/api/v1/documents/upload",
        files=[
            ("files", ("inv1.pdf", b"%PDF-1.4\n%fake", "application/pdf")),
            ("files", ("corrupted.pdf", b"broken-bytes", "application/pdf")),
        ],
    )
    assert r_ok.status_code == 202
    body = r_ok.json()
    assert len(body) == 2
    assert len(api_client.dispatched_tasks) == 2

    doc_id = body[0]["id"]
    st = api_client.get(f"/api/v1/documents/{doc_id}/status")
    assert st.status_code == 200 and st.json()["status"] == "queued"

    # Inline file download
    f_resp = api_client.get(f"/api/v1/documents/{doc_id}/file")
    assert f_resp.status_code == 200
    assert "inline" in f_resp.headers.get("content-disposition", "")


def test_api_key_auth_enforcement(api_client, monkeypatch):
    monkeypatch.setattr(settings, "api_key", "super-secret-key")
    assert api_client.get("/api/v1/documents").status_code == 401
    assert api_client.get("/api/v1/documents", headers={"X-API-Key": "wrong"}).status_code == 401
    assert api_client.get("/api/v1/documents", headers={"X-API-Key": "super-secret-key"}).status_code == 200


def test_search_manual_correction_reprocess_and_delete(api_client, db_session):
    doc = Document(
        filename="inv_review.pdf",
        file_hash="abc123",
        file_type="pdf",
        file_size_bytes=512,
        storage_path="/tmp/does_not_need_file.pdf",
        status="needs_review",
        pages_total=1,
        pages_processed=1,
        raw_text="Supplier Northwind Traders Invoice INV-404 Total 110.00",
    )
    db_session.add(doc)
    db_session.flush()

    inv = Invoice(
        document_id=doc.id,
        invoice_number="INV-404",
        invoice_date=dt.date(2025, 10, 10),
        supplier_name="Northwind Traders",
        customer_name="Buyer A",
        subtotal=Decimal("100.00"),
        tax=Decimal("10.00"),
        total=Decimal("999.00"),  # intentional mismatch
        currency="USD",
        validation_status="needs_review",
    )
    db_session.add(inv)
    db_session.flush()
    db_session.add(
        InvoiceLineItem(
            invoice_id=inv.id,
            line_number=1,
            description="Keyboard",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            amount=Decimal("100.00"),
        )
    )
    db_session.add(
        ValidationIssue(
            document_id=doc.id,
            invoice_id=inv.id,
            severity="error",
            code="total_mismatch",
            message="total mismatch",
        )
    )
    db_session.commit()

    # Keyword filter
    r_list = api_client.get("/api/v1/documents?q=Northwind&min_total=500")
    assert r_list.status_code == 200 and r_list.json()["total"] == 1

    # Semantic search (mocked vector store)
    r_sem = api_client.get("/api/v1/search/semantic?q=keyboard")
    assert r_sem.status_code == 200 and r_sem.json()["count"] == 1

    # Manual correction fixes total -> validation_status becomes ok & document becomes completed
    r_patch = api_client.patch(f"/api/v1/invoices/{inv.id}", json={"total": 110.0})
    assert r_patch.status_code == 200
    assert r_patch.json()["validation_status"] == "ok"
    assert r_patch.json()["is_verified_manually"] is True

    detail = api_client.get(f"/api/v1/documents/{doc.id}").json()
    assert detail["status"] == "completed"
    assert any(h["event_type"] == "manual_correction" for h in detail["history"])

    # Delete
    r_del = api_client.delete(f"/api/v1/documents/{doc.id}")
    assert r_del.status_code == 200
    assert api_client.get(f"/api/v1/documents/{doc.id}").status_code == 404
