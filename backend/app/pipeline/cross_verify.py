import re
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from ..db.models import CrossVerification, Document, Invoice


def _norm(val: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (val or "").lower())


def _to_dec(val) -> Optional[Decimal]:
    return Decimal(str(val)) if val is not None else None


def _compare_pair(src: Invoice, tgt: Invoice) -> Tuple[str, Dict]:
    """Compare two matched invoices field-by-field and return (match_status, discrepancies)."""
    mismatches: List[Dict] = []

    if src.supplier_name and tgt.supplier_name:
        s_norm, t_norm = _norm(src.supplier_name), _norm(tgt.supplier_name)
        if s_norm != t_norm and fuzz.token_sort_ratio(s_norm, t_norm) < 85:
            mismatches.append(
                {"field": "supplier_name", "source": src.supplier_name, "target": tgt.supplier_name}
            )

    if src.invoice_date and tgt.invoice_date and src.invoice_date != tgt.invoice_date:
        mismatches.append(
            {
                "field": "invoice_date",
                "source": str(src.invoice_date),
                "target": str(tgt.invoice_date),
            }
        )

    if src.currency and tgt.currency and src.currency.upper() != tgt.currency.upper():
        mismatches.append(
            {"field": "currency", "source": src.currency, "target": tgt.currency}
        )

    tol = Decimal("0.01")
    for field in ("subtotal", "tax", "shipping", "discount", "total"):
        sv = _to_dec(getattr(src, field))
        tv = _to_dec(getattr(tgt, field))
        if sv is not None and tv is not None and abs(sv - tv) > tol:
            mismatches.append(
                {
                    "field": field,
                    "source": float(sv),
                    "target": float(tv),
                    "diff": float(sv - tv),
                }
            )

    status = "mismatch" if mismatches else "matched"
    return status, {"mismatches": mismatches}


def _find_best_match(src: Invoice, targets: List[Invoice], used_target_ids: set) -> Optional[Invoice]:
    src_num = _norm(src.invoice_number)
    src_sup = _norm(src.supplier_name)

    if src_num:
        for tgt in targets:
            if tgt.id in used_target_ids:
                continue
            if _norm(tgt.invoice_number) == src_num:
                tgt_sup = _norm(tgt.supplier_name)
                if not src_sup or not tgt_sup or fuzz.token_sort_ratio(src_sup, tgt_sup) >= 75:
                    return tgt

    # Fallback by supplier + date + total
    if src_sup and src.total is not None:
        for tgt in targets:
            if tgt.id in used_target_ids or tgt.total is None:
                continue
            tgt_sup = _norm(tgt.supplier_name)
            if tgt_sup and fuzz.token_sort_ratio(src_sup, tgt_sup) >= 85:
                if abs(float(src.total) - float(tgt.total)) <= 0.01:
                    if not src.invoice_date or not tgt.invoice_date or src.invoice_date == tgt.invoice_date:
                        return tgt
    return None


def run_cross_verification(
    db: Session,
    verification_type: str,
    source_document_ids: Optional[List] = None,
    target_document_ids: Optional[List] = None,
) -> Dict:
    """Run PDF-PDF or PDF-Excel cross-verification and persist records in PostgreSQL."""
    if verification_type not in {"pdf_pdf", "pdf_excel"}:
        raise ValueError("verification_type must be 'pdf_pdf' or 'pdf_excel'")

    src_q = db.query(Invoice).join(Document, Invoice.document_id == Document.id)
    tgt_q = db.query(Invoice).join(Document, Invoice.document_id == Document.id)

    if source_document_ids:
        src_q = src_q.filter(Invoice.document_id.in_(source_document_ids))
    else:
        src_q = src_q.filter(Document.file_type.in_(["pdf", "jpg", "jpeg", "png", "tif", "tiff"]))

    if target_document_ids:
        tgt_q = tgt_q.filter(Invoice.document_id.in_(target_document_ids))
    elif verification_type == "pdf_excel":
        tgt_q = tgt_q.filter(Document.file_type.in_(["xlsx", "xls", "csv"]))
    else:
        tgt_q = tgt_q.filter(Document.file_type.in_(["pdf", "jpg", "jpeg", "png", "tif", "tiff"]))

    sources = src_q.all()
    targets = tgt_q.all()
    doc_names = {
        d.id: d.filename
        for d in db.query(Document).all()
    }

    # For pdf_pdf without explicit disjoint sets, avoid matching an invoice with itself
    used_targets = set()
    results = []
    summary = {"matched": 0, "mismatch": 0, "missing_in_target": 0, "missing_in_source": 0}

    for src in sources:
        pool = [t for t in targets if t.id != src.id] if verification_type == "pdf_pdf" else targets
        match = _find_best_match(src, pool, used_targets)
        if match:
            used_targets.add(match.id)
            if verification_type == "pdf_pdf":
                used_targets.add(src.id)
            match_status, discrepancies = _compare_pair(src, match)
            record = CrossVerification(
                source_invoice_id=src.id,
                target_invoice_id=match.id,
                verification_type=verification_type,
                match_status=match_status,
                discrepancies=discrepancies,
            )
            db.add(record)
            summary[match_status] += 1
            results.append(
                {
                    "source_invoice_id": str(src.id),
                    "target_invoice_id": str(match.id),
                    "source_filename": doc_names.get(src.document_id),
                    "target_filename": doc_names.get(match.document_id),
                    "supplier_name": src.supplier_name or match.supplier_name,
                    "invoice_number": src.invoice_number or match.invoice_number,
                    "match_status": match_status,
                    "discrepancies": discrepancies["mismatches"],
                }
            )
        else:
            if verification_type == "pdf_pdf" and src.id in used_targets:
                continue
            record = CrossVerification(
                source_invoice_id=src.id,
                target_invoice_id=None,
                verification_type=verification_type,
                match_status="missing_in_target",
                discrepancies={"mismatches": [{"reason": "No counterpart found in target set"}]},
            )
            db.add(record)
            summary["missing_in_target"] += 1
            results.append(
                {
                    "source_invoice_id": str(src.id),
                    "target_invoice_id": None,
                    "source_filename": doc_names.get(src.document_id),
                    "target_filename": None,
                    "supplier_name": src.supplier_name,
                    "invoice_number": src.invoice_number,
                    "match_status": "missing_in_target",
                    "discrepancies": [{"reason": "No counterpart found in target set"}],
                }
            )

    if verification_type == "pdf_excel":
        for tgt in targets:
            if tgt.id not in used_targets:
                record = CrossVerification(
                    source_invoice_id=tgt.id,
                    target_invoice_id=None,
                    verification_type=verification_type,
                    match_status="missing_in_source",
                    discrepancies={"mismatches": [{"reason": "Present in spreadsheet, missing in PDFs"}]},
                )
                db.add(record)
                summary["missing_in_source"] += 1
                results.append(
                    {
                        "source_invoice_id": str(tgt.id),
                        "target_invoice_id": None,
                        "source_filename": None,
                        "target_filename": doc_names.get(tgt.document_id),
                        "supplier_name": tgt.supplier_name,
                        "invoice_number": tgt.invoice_number,
                        "match_status": "missing_in_source",
                        "discrepancies": [{"reason": "Present in spreadsheet, missing in PDFs"}],
                    }
                )

    db.commit()
    return {"verification_type": verification_type, "summary": summary, "results": results}
