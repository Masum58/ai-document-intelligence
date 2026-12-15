import datetime as dt
import hashlib
import os
import uuid
from decimal import Decimal
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from ..core.config import settings
from ..core.security import (
    rate_limit,
    require_api_key,
    sanitize_filename,
    validate_upload_bytes,
)
from ..db.models import (
    CrossVerification,
    Document,
    Invoice,
    InvoiceLineItem,
    ProcessingHistory,
    ValidationIssue,
)
from ..db.session import get_db
from ..db.vector_store import delete_document_vectors, search_vectors
from ..pipeline.cross_verify import run_cross_verification
from ..pipeline.dedup import find_duplicate_invoice
from ..pipeline.validator import validate_invoice
from ..schemas.api import (
    CrossVerifyRequest,
    DocumentDetailOut,
    DocumentStatusOut,
    DocumentSummaryOut,
    InvoiceOut,
    InvoicePatchRequest,
)
from ..workers.tasks import _classify_issue_code, process_document_task, sync_invoice_to_qdrant

router = APIRouter(
    prefix="/api/v1",
    dependencies=[Depends(require_api_key), Depends(rate_limit("api", max_requests=180, window_seconds=60))],
)


def _to_dec(val) -> Optional[Decimal]:
    return Decimal(str(val)) if val is not None else None


def _doc_summary_dict(
    doc: Document,
    inv_count: int,
    primary_inv: Optional[Invoice] = None,
    top_issue: Optional[str] = None,
) -> DocumentSummaryOut:
    return DocumentSummaryOut(
        id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        status=doc.status,
        pages_total=doc.pages_total,
        pages_processed=doc.pages_processed,
        ocr_confidence=doc.ocr_confidence,
        error_message=doc.error_message,
        processing_seconds=doc.processing_seconds,
        invoice_count=inv_count,
        primary_invoice_number=primary_inv.invoice_number if primary_inv else None,
        primary_supplier=primary_inv.supplier_name if primary_inv else None,
        primary_total=(
            float(primary_inv.total)
            if primary_inv and primary_inv.total is not None
            else None
        ),
        primary_currency=primary_inv.currency if primary_inv else None,
        top_issue=top_issue or doc.error_message,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


@router.post(
    "/documents/upload",
    response_model=List[DocumentSummaryOut],
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_documents(
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    """Upload one or more PDF, image, Excel, or CSV files for background processing."""
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    upload_root = Path(settings.upload_dir)
    upload_root.mkdir(parents=True, exist_ok=True)

    created_docs: List[Document] = []
    for upload in files:
        content = await upload.read()
        file_type = validate_upload_bytes(upload.filename or "upload", content)
        doc_id = uuid.uuid4()
        safe_name = sanitize_filename(upload.filename or "upload")
        dest_path = upload_root / f"{doc_id}_{safe_name}"
        dest_path.write_bytes(content)

        file_hash = hashlib.sha256(content).hexdigest()
        doc = Document(
            id=doc_id,
            filename=safe_name,
            file_hash=file_hash,
            file_type=file_type,
            file_size_bytes=len(content),
            storage_path=str(dest_path),
            status="queued",
        )
        db.add(doc)
        db.flush()
        db.add(
            ProcessingHistory(
                document_id=doc.id,
                event_type="uploaded",
                details={"filename": safe_name, "size_bytes": len(content), "sha256": file_hash},
                actor="user",
            )
        )
        created_docs.append(doc)

    db.commit()
    for doc in created_docs:
        process_document_task.delay(str(doc.id))

    return [_doc_summary_dict(d, 0) for d in created_docs]


@router.get("/documents")
def list_documents(
    q: Optional[str] = Query(None, description="Keyword search across filename, text, supplier, invoice #"),
    status_filter: Optional[str] = Query(None, alias="status"),
    file_type: Optional[str] = Query(None),
    supplier: Optional[str] = Query(None),
    date_from: Optional[dt.date] = Query(None),
    date_to: Optional[dt.date] = Query(None),
    min_total: Optional[float] = Query(None),
    max_total: Optional[float] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """List documents with keyword and structured filtering."""
    query = db.query(Document)

    if status_filter:
        query = query.filter(Document.status == status_filter)
    if file_type:
        query = query.filter(Document.file_type == file_type.lower().lstrip("."))

    need_inv_join = any(
        v is not None and v != ""
        for v in (q, supplier, date_from, date_to, min_total, max_total)
    )
    if need_inv_join:
        query = query.outerjoin(Invoice, Invoice.document_id == Document.id)

    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Document.filename.ilike(like),
                Document.raw_text.ilike(like),
                Invoice.invoice_number.ilike(like),
                Invoice.supplier_name.ilike(like),
                Invoice.customer_name.ilike(like),
            )
        )
    if supplier:
        query = query.filter(Invoice.supplier_name.ilike(f"%{supplier.strip()}%"))
    if date_from:
        query = query.filter(Invoice.invoice_date >= date_from)
    if date_to:
        query = query.filter(Invoice.invoice_date <= date_to)
    if min_total is not None:
        query = query.filter(Invoice.total >= Decimal(str(min_total)))
    if max_total is not None:
        query = query.filter(Invoice.total <= Decimal(str(max_total)))

    if need_inv_join:
        query = query.distinct()

    total = query.count()
    docs = query.order_by(Document.created_at.desc()).offset(offset).limit(limit).all()

    doc_ids = [d.id for d in docs]
    counts = {}
    primary_invs = {}
    top_issues = {}
    if doc_ids:
        rows = (
            db.query(Invoice.document_id, func.count(Invoice.id))
            .filter(Invoice.document_id.in_(doc_ids))
            .group_by(Invoice.document_id)
            .all()
        )
        counts = {doc_id: cnt for doc_id, cnt in rows}

        inv_rows = (
            db.query(Invoice)
            .filter(Invoice.document_id.in_(doc_ids))
            .order_by(Invoice.page_start.asc(), Invoice.created_at.asc())
            .all()
        )
        for inv_row in inv_rows:
            if inv_row.document_id not in primary_invs:
                primary_invs[inv_row.document_id] = inv_row

        issue_rows = (
            db.query(ValidationIssue)
            .filter(
                ValidationIssue.document_id.in_(doc_ids),
                ValidationIssue.severity == "error",
            )
            .order_by(ValidationIssue.created_at.asc())
            .all()
        )
        for iss in issue_rows:
            if iss.document_id not in top_issues:
                top_issues[iss.document_id] = iss.message

    status_rows = db.query(Document.status, func.count(Document.id)).group_by(Document.status).all()
    status_counts = {
        "all": sum(c for _, c in status_rows),
        "completed": 0,
        "needs_review": 0,
        "processing": 0,
        "queued": 0,
        "failed": 0,
    }
    for st, cnt in status_rows:
        status_counts[st] = cnt

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "status_counts": status_counts,
        "items": [
            _doc_summary_dict(
                d,
                counts.get(d.id, 0),
                primary_invs.get(d.id),
                top_issues.get(d.id),
            )
            for d in docs
        ],
    }


@router.get("/documents/{document_id}/status", response_model=DocumentStatusOut)
def get_document_status(document_id: uuid.UUID, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    pct = (
        round((doc.pages_processed / doc.pages_total) * 100, 1)
        if doc.pages_total > 0
        else (100.0 if doc.status in {"completed", "needs_review"} else 0.0)
    )
    return DocumentStatusOut(
        id=doc.id,
        filename=doc.filename,
        status=doc.status,
        pages_total=doc.pages_total,
        pages_processed=doc.pages_processed,
        progress_pct=pct,
        error_message=doc.error_message,
        updated_at=doc.updated_at,
    )


@router.get("/documents/{document_id}", response_model=DocumentDetailOut)
def get_document_detail(document_id: uuid.UUID, db: Session = Depends(get_db)):
    doc = (
        db.query(Document)
        .options(
            selectinload(Document.invoices).selectinload(Invoice.line_items),
            selectinload(Document.invoices).selectinload(Invoice.issues),
            selectinload(Document.issues),
            selectinload(Document.history),
        )
        .filter(Document.id == document_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    detail = DocumentDetailOut(
        id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        status=doc.status,
        pages_total=doc.pages_total,
        pages_processed=doc.pages_processed,
        ocr_confidence=doc.ocr_confidence,
        error_message=doc.error_message,
        processing_seconds=doc.processing_seconds,
        invoice_count=len(doc.invoices),
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        raw_text=doc.raw_text,
        invoices=[InvoiceOut.model_validate(inv) for inv in doc.invoices],
        issues=doc.issues,
        history=sorted(doc.history, key=lambda h: h.created_at, reverse=True),
    )
    return detail


@router.get("/documents/{document_id}/file")
def download_document_file(document_id: uuid.UUID, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc or not os.path.exists(doc.storage_path):
        raise HTTPException(status_code=404, detail="Document file not found")
    media_map = {
        "pdf": "application/pdf",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "tif": "image/tiff",
        "tiff": "image/tiff",
        "csv": "text/csv",
    }
    return FileResponse(
        path=doc.storage_path,
        filename=doc.filename,
        media_type=media_map.get(doc.file_type.lower(), "application/octet-stream"),
        content_disposition_type="inline",
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_200_OK)
def delete_document(document_id: uuid.UUID, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    storage_path = doc.storage_path
    db.delete(doc)
    db.commit()
    try:
        delete_document_vectors(str(document_id))
    except Exception:
        pass
    if storage_path and os.path.exists(storage_path):
        try:
            os.remove(storage_path)
        except OSError:
            pass
    return {"deleted": str(document_id)}


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=DocumentStatusOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def reprocess_document(document_id: uuid.UUID, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if not os.path.exists(doc.storage_path):
        raise HTTPException(status_code=400, detail="Stored file missing; cannot reprocess")

    doc.status = "queued"
    doc.pages_processed = 0
    doc.error_message = None
    db.add(
        ProcessingHistory(
            document_id=doc.id,
            event_type="reprocess_queued",
            details={"previous_status": doc.status},
            actor="user",
        )
    )
    db.commit()
    process_document_task.delay(str(doc.id))
    return DocumentStatusOut(
        id=doc.id,
        filename=doc.filename,
        status=doc.status,
        pages_total=doc.pages_total,
        pages_processed=0,
        progress_pct=0.0,
        error_message=None,
        updated_at=doc.updated_at,
    )


@router.patch("/invoices/{invoice_id}", response_model=InvoiceOut)
def update_invoice(
    invoice_id: uuid.UUID,
    payload: InvoicePatchRequest,
    db: Session = Depends(get_db),
):
    """Apply manual corrections, re-validate financials, log audit diff, and sync Qdrant."""
    inv = (
        db.query(Invoice)
        .options(selectinload(Invoice.line_items), selectinload(Invoice.issues))
        .filter(Invoice.id == invoice_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    doc = db.query(Document).filter(Document.id == inv.document_id).first()
    before = {
        "invoice_number": inv.invoice_number,
        "invoice_date": str(inv.invoice_date) if inv.invoice_date else None,
        "supplier_name": inv.supplier_name,
        "customer_name": inv.customer_name,
        "carrier_name": inv.carrier_name,
        "subtotal": float(inv.subtotal) if inv.subtotal is not None else None,
        "tax": float(inv.tax) if inv.tax is not None else None,
        "shipping": float(inv.shipping) if inv.shipping is not None else None,
        "discount": float(inv.discount) if inv.discount is not None else None,
        "total": float(inv.total) if inv.total is not None else None,
        "currency": inv.currency,
    }

    updates = payload.model_dump(exclude_unset=True)
    decimal_fields = {"subtotal", "tax", "shipping", "discount", "total"}
    for field, val in updates.items():
        if field == "line_items":
            continue
        setattr(inv, field, _to_dec(val) if field in decimal_fields else val)

    if "line_items" in updates and payload.line_items is not None:
        db.query(InvoiceLineItem).filter(InvoiceLineItem.invoice_id == inv.id).delete()
        new_items = []
        for idx, li in enumerate(payload.line_items, start=1):
            row = InvoiceLineItem(
                invoice_id=inv.id,
                line_number=idx,
                description=li.description,
                quantity=_to_dec(li.quantity),
                unit_price=_to_dec(li.unit_price),
                amount=_to_dec(li.amount),
            )
            db.add(row)
            new_items.append(row)
        db.flush()
        inv.line_items = new_items

    inv_dict = {
        "invoice_number": inv.invoice_number,
        "invoice_date": str(inv.invoice_date) if inv.invoice_date else None,
        "supplier_name": inv.supplier_name,
        "customer_name": inv.customer_name,
        "carrier_name": inv.carrier_name,
        "subtotal": float(inv.subtotal) if inv.subtotal is not None else None,
        "tax": float(inv.tax) if inv.tax is not None else None,
        "shipping": float(inv.shipping) if inv.shipping is not None else None,
        "discount": float(inv.discount) if inv.discount is not None else None,
        "total": float(inv.total) if inv.total is not None else None,
        "currency": inv.currency,
        "line_items": [
            {
                "description": li.description,
                "quantity": float(li.quantity) if li.quantity is not None else None,
                "unit_price": float(li.unit_price) if li.unit_price is not None else None,
                "amount": float(li.amount) if li.amount is not None else None,
            }
            for li in inv.line_items
        ],
    }

    val_res = validate_invoice(inv_dict)
    dup_match = find_duplicate_invoice(
        db,
        inv_dict,
        exclude_invoice_id=inv.id,
        source_method=inv.source_method,
    )
    inv.is_duplicate = dup_match is not None
    inv.duplicate_of_id = dup_match.id if dup_match else None

    # Replace old validation issues on this invoice after manual review
    db.query(ValidationIssue).filter(ValidationIssue.invoice_id == inv.id).delete()
    for err_msg in val_res["errors"]:
        db.add(
            ValidationIssue(
                document_id=inv.document_id,
                invoice_id=inv.id,
                severity="error",
                code=_classify_issue_code(err_msg),
                message=err_msg,
            )
        )
    for warn_msg in val_res["warnings"]:
        db.add(
            ValidationIssue(
                document_id=inv.document_id,
                invoice_id=inv.id,
                severity="warning",
                code=_classify_issue_code(warn_msg),
                message=warn_msg,
            )
        )
    if dup_match:
        db.add(
            ValidationIssue(
                document_id=inv.document_id,
                invoice_id=inv.id,
                severity="error",
                code="duplicate_invoice",
                message=f"Duplicate invoice '{inv.invoice_number}' (matches {dup_match.id})",
            )
        )

    inv.validation_status = (
        "needs_review" if (val_res["errors"] or dup_match) else "ok"
    )
    inv.is_verified_manually = True

    after = {k: inv_dict[k] for k in before}
    diff = {
        k: {"before": before[k], "after": after[k]}
        for k in before
        if before[k] != after[k]
    }
    db.add(
        ProcessingHistory(
            document_id=inv.document_id,
            invoice_id=inv.id,
            event_type="manual_correction",
            details={"changed_fields": diff, "validation_status": inv.validation_status},
            actor="user",
        )
    )
    db.flush()

    if doc:
        sibling_statuses = [
            s[0]
            for s in db.query(Invoice.validation_status)
            .filter(Invoice.document_id == doc.id)
            .all()
        ]
        doc.status = (
            "needs_review" if any(s != "ok" for s in sibling_statuses) else "completed"
        )

    db.commit()
    db.refresh(inv)

    if doc:
        try:
            sync_invoice_to_qdrant(doc, inv, inv.line_items)
        except Exception:
            pass

    return InvoiceOut.model_validate(inv)


@router.get("/search/semantic")
def semantic_search(
    q: str = Query(..., min_length=2),
    limit: int = Query(10, ge=1, le=50),
    supplier_name: Optional[str] = Query(None),
    doc_type: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
):
    """Search processed invoices semantically using Gemini embeddings + Qdrant."""
    filters = {
        "supplier_name": supplier_name or "",
        "doc_type": doc_type or "",
        "status": status_filter or "",
    }
    hits = search_vectors(query=q, limit=limit, filters=filters)
    return {"query": q, "count": len(hits), "results": hits}


@router.post("/verify/cross")
def cross_verify_invoices(payload: CrossVerifyRequest, db: Session = Depends(get_db)):
    """Run PDF-PDF or PDF-Excel cross-verification across processed invoices."""
    return run_cross_verification(
        db=db,
        verification_type=payload.verification_type,
        source_document_ids=payload.source_document_ids,
        target_document_ids=payload.target_document_ids,
    )


@router.get("/verify/cross")
def list_cross_verifications(
    verification_type: Optional[str] = Query(None),
    match_status: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Retrieve saved cross-verification results."""
    query = db.query(CrossVerification)
    if verification_type:
        query = query.filter(CrossVerification.verification_type == verification_type)
    if match_status:
        query = query.filter(CrossVerification.match_status == match_status)
    rows = query.order_by(CrossVerification.created_at.desc()).limit(limit).all()
    inv_ids = {
        iid
        for r in rows
        for iid in (r.source_invoice_id, r.target_invoice_id)
        if iid is not None
    }
    inv_meta = {}
    if inv_ids:
        joined = (
            db.query(Invoice, Document.filename)
            .join(Document, Invoice.document_id == Document.id)
            .filter(Invoice.id.in_(inv_ids))
            .all()
        )
        inv_meta = {
            inv.id: {
                "filename": fname,
                "invoice_number": inv.invoice_number,
                "supplier_name": inv.supplier_name,
            }
            for inv, fname in joined
        }

    return {
        "count": len(rows),
        "items": [
            {
                "id": str(r.id),
                "source_invoice_id": str(r.source_invoice_id),
                "target_invoice_id": str(r.target_invoice_id) if r.target_invoice_id else None,
                "source_filename": (
                    inv_meta.get(r.source_invoice_id, {}).get("filename")
                    if r.match_status != "missing_in_source"
                    else None
                ),
                "target_filename": (
                    inv_meta.get(r.target_invoice_id, {}).get("filename")
                    if r.target_invoice_id
                    else (
                        inv_meta.get(r.source_invoice_id, {}).get("filename")
                        if r.match_status == "missing_in_source"
                        else None
                    )
                ),
                "invoice_number": inv_meta.get(r.source_invoice_id, {}).get("invoice_number")
                or (
                    inv_meta.get(r.target_invoice_id, {}).get("invoice_number")
                    if r.target_invoice_id
                    else None
                ),
                "supplier_name": inv_meta.get(r.source_invoice_id, {}).get("supplier_name"),
                "verification_type": r.verification_type,
                "match_status": r.match_status,
                "discrepancies": (r.discrepancies or {}).get("mismatches", []),
                "created_at": r.created_at,
            }
            for r in rows
        ],
    }
