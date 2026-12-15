import datetime as dt
import logging
import uuid
from decimal import Decimal
from typing import Dict, Optional

from ..db.models import (
    Document,
    Invoice,
    InvoiceLineItem,
    ProcessingHistory,
    ValidationIssue,
)
from ..db.session import SessionLocal
from ..db.vector_store import delete_document_vectors, upsert_invoice_vector
from ..pipeline.dedup import find_duplicate_invoice
from ..pipeline.extractor import process_document_multi
from .celery_app import celery_app

logger = logging.getLogger(__name__)


def _to_dec(val) -> Optional[Decimal]:
    return Decimal(str(val)) if val is not None else None


def _parse_date(val) -> Optional[dt.date]:
    if not val:
        return None
    if isinstance(val, dt.date):
        return val
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(str(val).strip()[:10], fmt).date()
        except ValueError:
            continue
    return None


def _classify_issue_code(msg: str) -> str:
    low = msg.lower()
    if low.startswith("missing field"):
        return "missing_field"
    if "total mismatch" in low or "qty*price" in low or "sum(line items)" in low:
        return "total_mismatch"
    if "not found in document text" in low or "could not be verified" in low:
        return "ungrounded"
    if "low ocr confidence" in low:
        return "low_ocr_confidence"
    if "duplicate" in low:
        return "duplicate_invoice"
    return "validation_error"


def build_invoice_embedding_text(filename: str, inv: Invoice, line_items) -> str:
    items_txt = "; ".join(
        f"{li.description or ''} (qty={li.quantity}, amount={li.amount})"
        for li in line_items
    )
    return (
        f"File: {filename}\n"
        f"Invoice Number: {inv.invoice_number or ''}\n"
        f"Date: {inv.invoice_date or ''}\n"
        f"Supplier: {inv.supplier_name or ''}\n"
        f"Customer: {inv.customer_name or ''}\n"
        f"Carrier: {inv.carrier_name or ''}\n"
        f"Subtotal: {inv.subtotal} Tax: {inv.tax} Total: {inv.total} {inv.currency or ''}\n"
        f"Line Items: {items_txt}"
    )


def sync_invoice_to_qdrant(doc: Document, inv: Invoice, line_items) -> None:
    text = build_invoice_embedding_text(doc.filename, inv, line_items)
    payload = {
        "document_id": str(doc.id),
        "invoice_id": str(inv.id),
        "filename": doc.filename,
        "doc_type": doc.file_type,
        "supplier_name": inv.supplier_name or "",
        "customer_name": inv.customer_name or "",
        "invoice_number": inv.invoice_number or "",
        "invoice_date": str(inv.invoice_date) if inv.invoice_date else "",
        "total": float(inv.total) if inv.total is not None else None,
        "currency": inv.currency or "",
        "status": inv.validation_status,
        "snippet": text[:400],
    }
    upsert_invoice_vector(str(inv.id), text, payload)


@celery_app.task(name="docintel.process_document", bind=True)
def process_document_task(self, document_id: str) -> Dict:
    """Process an uploaded document asynchronously and persist results to PostgreSQL + Qdrant."""
    db = SessionLocal()
    try:
        doc_uuid = uuid.UUID(document_id)
        doc = db.query(Document).filter(Document.id == doc_uuid).first()
        if not doc:
            return {"status": "missing", "document_id": document_id}

        doc.status = "processing"
        doc.error_message = None
        doc.pages_processed = 0
        db.add(
            ProcessingHistory(
                document_id=doc.id,
                event_type="processing_started",
                details={"task_id": self.request.id},
                actor="worker",
            )
        )
        # Clear previous extracted invoices/issues/vectors on reprocess
        db.query(ValidationIssue).filter(ValidationIssue.document_id == doc.id).delete()
        db.query(Invoice).filter(Invoice.document_id == doc.id).delete()
        db.commit()
        try:
            delete_document_vectors(str(doc.id))
        except Exception as exc:
            logger.warning("Failed clearing old Qdrant vectors for %s: %s", document_id, exc)

        def progress_cb(done: int, total: int) -> None:
            doc.pages_processed = done
            doc.pages_total = total
            db.commit()

        result = process_document_multi(doc.storage_path, progress_cb=progress_cb)

        if result.get("status") == "failed":
            err_msg = result.get("error") or "Document processing failed"
            doc.status = "failed"
            doc.error_message = err_msg
            doc.processing_seconds = result.get("seconds")
            db.add(
                ValidationIssue(
                    document_id=doc.id,
                    severity="error",
                    code="processing_failed",
                    message=err_msg,
                )
            )
            db.add(
                ProcessingHistory(
                    document_id=doc.id,
                    event_type="failed",
                    details={"error": err_msg},
                    actor="worker",
                )
            )
            db.commit()
            return {"status": "failed", "document_id": document_id, "error": err_msg}

        doc.pages_total = result.get("pages", 0)
        doc.pages_processed = doc.pages_total
        doc.ocr_confidence = result.get("ocr_confidence")
        doc.raw_text = result.get("source_text")
        doc.processing_seconds = result.get("seconds")

        # File-hash duplicate check against previously completed documents
        prior_file = (
            db.query(Document)
            .filter(
                Document.file_hash == doc.file_hash,
                Document.id != doc.id,
                Document.status.in_(["completed", "needs_review"]),
            )
            .first()
        )

        any_review = False
        created_invoices = []
        for entry in result.get("invoices", []):
            ext_data = entry["extracted"]
            val = entry["validation"]

            inv = Invoice(
                document_id=doc.id,
                page_start=entry.get("page_start", 1),
                page_end=entry.get("page_end", 1),
                invoice_number=ext_data.get("invoice_number"),
                invoice_date=_parse_date(ext_data.get("invoice_date")),
                supplier_name=ext_data.get("supplier_name"),
                customer_name=ext_data.get("customer_name"),
                carrier_name=ext_data.get("carrier_name"),
                subtotal=_to_dec(ext_data.get("subtotal")),
                tax=_to_dec(ext_data.get("tax")),
                shipping=_to_dec(ext_data.get("shipping")),
                discount=_to_dec(ext_data.get("discount")),
                total=_to_dec(ext_data.get("total")),
                currency=ext_data.get("currency"),
                source_method=entry.get("source_method", "digital_pdf"),
                validation_status=val.get("status", "ok"),
            )
            db.add(inv)
            db.flush()

            dup_match = find_duplicate_invoice(
                db,
                ext_data,
                exclude_invoice_id=inv.id,
                source_method=inv.source_method,
            )
            if dup_match:
                inv.is_duplicate = True
                inv.duplicate_of_id = dup_match.id
                inv.validation_status = "needs_review"
                db.add(
                    ValidationIssue(
                        document_id=doc.id,
                        invoice_id=inv.id,
                        severity="error",
                        code="duplicate_invoice",
                        message=(
                            f"Duplicate invoice '{inv.invoice_number}' for '{inv.supplier_name}' "
                            f"(matches invoice {dup_match.id})"
                        ),
                    )
                )
            elif prior_file:
                inv.is_duplicate = True
                inv.validation_status = "needs_review"
                db.add(
                    ValidationIssue(
                        document_id=doc.id,
                        invoice_id=inv.id,
                        severity="warning",
                        code="duplicate_file",
                        message=f"Exact file content already uploaded in '{prior_file.filename}'",
                    )
                )

            line_items = []
            for idx, li in enumerate(ext_data.get("line_items") or [], start=1):
                item_row = InvoiceLineItem(
                    invoice_id=inv.id,
                    line_number=idx,
                    description=li.get("description"),
                    quantity=_to_dec(li.get("quantity")),
                    unit_price=_to_dec(li.get("unit_price")),
                    amount=_to_dec(li.get("amount")),
                )
                db.add(item_row)
                line_items.append(item_row)

            for err_msg in val.get("errors", []):
                db.add(
                    ValidationIssue(
                        document_id=doc.id,
                        invoice_id=inv.id,
                        severity="error",
                        code=_classify_issue_code(err_msg),
                        message=err_msg,
                    )
                )
            for warn_msg in val.get("warnings", []):
                db.add(
                    ValidationIssue(
                        document_id=doc.id,
                        invoice_id=inv.id,
                        severity="warning",
                        code=_classify_issue_code(warn_msg),
                        message=warn_msg,
                    )
                )

            if inv.validation_status != "ok":
                any_review = True
            created_invoices.append((inv, line_items))

        doc.status = "needs_review" if any_review else "completed"
        db.add(
            ProcessingHistory(
                document_id=doc.id,
                event_type="extracted",
                details={
                    "invoice_count": len(created_invoices),
                    "methods": result.get("methods", []),
                    "seconds": doc.processing_seconds,
                },
                actor="worker",
            )
        )
        db.commit()

        # Sync embeddings to Qdrant after PostgreSQL commit
        for inv, line_items in created_invoices:
            try:
                sync_invoice_to_qdrant(doc, inv, line_items)
            except Exception as exc:
                logger.warning("Qdrant sync failed for invoice %s: %s", inv.id, exc)

        return {
            "status": doc.status,
            "document_id": document_id,
            "invoices": len(created_invoices),
        }
    except Exception as exc:
        logger.exception("Unhandled error processing document %s", document_id)
        doc = db.query(Document).filter(Document.id == uuid.UUID(document_id)).first()
        if doc:
            doc.status = "failed"
            doc.error_message = f"{type(exc).__name__}: {exc}"
            db.add(
                ProcessingHistory(
                    document_id=doc.id,
                    event_type="failed",
                    details={"error": doc.error_message},
                    actor="worker",
                )
            )
            db.commit()
        raise
    finally:
        db.close()
