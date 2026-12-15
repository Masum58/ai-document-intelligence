import csv
import datetime as dt
import io
import re
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple

import chardet
import pandas as pd

from .validator import validate_invoice

COLUMN_ALIASES = {
    "invoice_number": {
        "invoicenumber", "invoiceno", "invno", "inv", "invoice", "invoicenum", "docno",
    },
    "invoice_date": {"invoicedate", "date", "issuedate", "issued"},
    "supplier_name": {"suppliername", "supplier", "vendor", "vendorname", "seller", "issuedby"},
    "customer_name": {"customername", "customer", "billto", "billedto", "client", "buyer"},
    "carrier_name": {"carriername", "carrier", "shippingcarrier", "courier"},
    "subtotal": {"subtotal", "netsales", "netamount"},
    "tax": {"tax", "vat", "gst", "taxamount"},
    "shipping": {"shipping", "delivery", "freight", "shippinghandling"},
    "discount": {"discount", "disc"},
    "total": {"total", "totalamount", "amountdue", "grandtotal", "amount"},
    "currency": {"currency", "curr", "ccy"},
}


def _norm_col(val: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(val or "").lower())


def _parse_decimal(val: object) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in {"nan", "none", "null", "-"}:
        return None
    cleaned = re.sub(r"[^\d.\-,()]", "", s)
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts[-1]) == 2:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    try:
        return float(Decimal(cleaned))
    except (InvalidOperation, ValueError):
        return None


def _parse_date_str(val: object) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in {"nan", "none", "null"}:
        return None
    # Strip timestamp suffix if Excel datetime string like "2025-09-05 00:00:00"
    s = s.split(" ")[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return s


def _map_header(row: List[str]) -> Dict[int, str]:
    mapping: Dict[int, str] = {}
    used_fields = set()
    for idx, cell in enumerate(row):
        norm = _norm_col(cell)
        if not norm:
            continue
        for field, aliases in COLUMN_ALIASES.items():
            if field not in used_fields and norm in aliases:
                mapping[idx] = field
                used_fields.add(field)
                break
    return mapping


def _extract_ledger_rows(rows: List[List[str]], sheet_label: str) -> Optional[List[Dict]]:
    """Detect if a sheet is a multi-row invoice ledger and parse every row deterministically."""
    header_idx = None
    col_map: Dict[int, str] = {}
    for idx, row in enumerate(rows[:5]):
        m = _map_header(row)
        fields = set(m.values())
        if "invoice_number" in fields and ("total" in fields or "supplier_name" in fields) and len(fields) >= 3:
            header_idx = idx
            col_map = m
            break
    if header_idx is None:
        return None

    parsed: List[Dict] = []
    numeric_fields = {"subtotal", "tax", "shipping", "discount", "total"}
    for r_idx, row in enumerate(rows[header_idx + 1 :], start=header_idx + 2):
        if not any(str(c or "").strip() for c in row):
            continue
        inv: Dict = {
            "invoice_number": None,
            "invoice_date": None,
            "supplier_name": None,
            "customer_name": None,
            "carrier_name": None,
            "subtotal": None,
            "tax": None,
            "shipping": None,
            "discount": None,
            "total": None,
            "currency": None,
            "line_items": [],
        }
        for c_idx, field in col_map.items():
            val = row[c_idx].strip() if c_idx < len(row) and row[c_idx] is not None else ""
            if not val or val.lower() in {"nan", "none", "null"}:
                continue
            if field in numeric_fields:
                inv[field] = _parse_decimal(val)
            elif field == "invoice_date":
                inv[field] = _parse_date_str(val)
            elif field == "currency":
                inv[field] = val.upper()[:16]
            else:
                inv[field] = val

        # Skip summary/total rows with no invoice number and no supplier
        if not inv["invoice_number"] and not inv["supplier_name"]:
            continue

        validation = validate_invoice(inv)
        parsed.append(
            {
                "sheet": sheet_label,
                "row_number": r_idx,
                "extracted": inv,
                "validation": validation,
                "source_method": "spreadsheet_ledger",
            }
        )
    return parsed if parsed else None


def parse_spreadsheet_ledgers(path: str, ext: str) -> Optional[Tuple[List[Dict], str, int]]:
    """Return (ledger_invoices, raw_text_preview, sheet_count) if file is a tabular ledger, else None."""
    if ext == ".csv":
        with open(path, "rb") as f:
            raw = f.read()
        if not raw:
            raise ValueError("CSV is empty")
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
        ledger = _extract_ledger_rows(rows, "CSV")
        if not ledger:
            return None
        preview_out = io.StringIO()
        csv.writer(preview_out).writerows(rows[:200])
        return ledger, "--- CSV ---\n" + preview_out.getvalue(), 1

    sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
    all_ledger: List[Dict] = []
    preview_parts: List[str] = []
    non_empty = 0
    for name, df in sheets.items():
        df = df.dropna(how="all").dropna(axis=1, how="all")
        if df.empty:
            continue
        non_empty += 1
        rows = [["" if pd.isna(v) else str(v) for v in r] for r in df.values.tolist()]
        ledger = _extract_ledger_rows(rows, str(name))
        if ledger:
            all_ledger.extend(ledger)
        preview_parts.append(
            f"--- SHEET {name} ---\n" + df.head(200).fillna("").to_csv(index=False, header=False)
        )
    if non_empty == 0:
        raise ValueError("workbook has no data")
    if not all_ledger:
        return None
    return all_ledger, "\n".join(preview_parts), non_empty
