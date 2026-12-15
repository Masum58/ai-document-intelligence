import re
from typing import Dict, Optional
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from ..db.models import Invoice


def _norm(val: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (val or "").lower())


def find_duplicate_invoice(
    db: Session,
    invoice_data: Dict,
    exclude_invoice_id=None,
    source_method: Optional[str] = None,
) -> Optional[Invoice]:
    """Detect duplicate invoices within the same document class (invoices vs ledger sheets)."""
    inv_num_norm = _norm(invoice_data.get("invoice_number"))
    supplier_norm = _norm(invoice_data.get("supplier_name"))
    total = invoice_data.get("total")
    inv_date = str(invoice_data.get("invoice_date") or "")

    if not inv_num_norm:
        return None

    query = db.query(Invoice).filter(Invoice.invoice_number.isnot(None))
    if source_method == "spreadsheet_ledger":
        query = query.filter(Invoice.source_method == "spreadsheet_ledger")
    elif source_method:
        query = query.filter(Invoice.source_method != "spreadsheet_ledger")

    candidates = query.all()
    for cand in candidates:
        if exclude_invoice_id and cand.id == exclude_invoice_id:
            continue
        if _norm(cand.invoice_number) != inv_num_norm:
            continue

        cand_sup = _norm(cand.supplier_name)
        if supplier_norm and cand_sup:
            if supplier_norm == cand_sup or fuzz.token_sort_ratio(supplier_norm, cand_sup) >= 85:
                return cand
        # Fallback: same invoice_number + same total and date
        if total is not None and cand.total is not None and abs(float(total) - float(cand.total)) < 0.01:
            if not inv_date or not cand.invoice_date or str(cand.invoice_date) == inv_date:
                return cand
    return None
