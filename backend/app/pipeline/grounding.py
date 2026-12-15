import re
from decimal import Decimal, InvalidOperation
from rapidfuzz import fuzz

STR_FIELDS = ["invoice_number", "supplier_name", "customer_name", "carrier_name"]
NUM_FIELDS = ["subtotal", "tax", "shipping", "discount", "total"]


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def _words(s):
    return re.findall(r"[a-z0-9]+", str(s).lower())


def _numbers_in(text):
    found = set()
    for pat in (
        r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?",
        r"-?\d{1,3}(?:\.\d{3})+,\d+",
        r"-?\d+(?:\.\d+)?",
    ):
        for m in re.findall(pat, text):
            try:
                if "," in m and "." in m and m.rfind(",") > m.rfind("."):
                    val = m.replace(".", "").replace(",", ".")
                else:
                    val = m.replace(",", "")
                d = Decimal(val)
                found.add(d)
                found.add(abs(d))
            except InvalidOperation:
                pass
    return found


def _found(value, ntext, fuzzy):
    nv = _norm(value)
    if not nv or nv in ntext:
        return True
    return fuzzy and len(nv) >= 6 and fuzz.partial_ratio(nv, ntext) >= 85


def _desc_found(desc, tokens, fuzzy):
    words = _words(desc)
    if not words:
        return True
    hit = sum(1 for w in words if w in tokens)
    return hit / len(words) >= (0.7 if fuzzy else 1.0)


def find_ungrounded_strings(inv, text, fuzzy=False):
    """Return string fields whose value cannot be found in the source text."""
    ntext = _norm(text)
    return [
        {"field": f, "value": inv[f]}
        for f in STR_FIELDS
        if inv.get(f) and not _found(inv[f], ntext, fuzzy)
    ]


def null_ungrounded(inv, text, fuzzy=False):
    """Strict mode (reliable text: digital PDF, spreadsheets): remove unfound values."""
    removed = []
    for item in find_ungrounded_strings(inv, text, fuzzy):
        removed.append({**item, "reason": "not found in source text"})
        inv[item["field"]] = None
    return inv, removed


def add_grounding(validation, inv, text, fuzzy=False):
    """Check numbers and line items against the source text."""
    nums, tokens = _numbers_in(text), set(_words(text))
    issues = []
    for f in NUM_FIELDS:
        v = inv.get(f)
        if v is not None and Decimal(str(v)) not in nums:
            issues.append(f"{f} {v} not found in document text")
    for n, it in enumerate(inv.get("line_items") or [], 1):
        d, a = it.get("description"), it.get("amount")
        if d and not _desc_found(d, tokens, fuzzy):
            issues.append(f"line {n} description '{d}' not found in document text")
        if a is not None and Decimal(str(a)) not in nums:
            issues.append(f"line {n} amount {a} not found in document text")
    validation["errors"].extend(issues)
    if issues:
        validation["status"] = "needs_review"
    return validation
