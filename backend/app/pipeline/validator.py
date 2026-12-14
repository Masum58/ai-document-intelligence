from decimal import Decimal


def to_decimal(x):
    return Decimal(str(x)) if x is not None else None


def validate_invoice(inv):
    """Validate required fields, totals, and line-item arithmetic."""
    errors, warnings = [], []
    for f in ["invoice_number", "invoice_date", "supplier_name", "customer_name", "total"]:
        if inv.get(f) in (None, ""):
            errors.append(f"missing field: {f}")

    sub = to_decimal(inv.get("subtotal"))
    tax = to_decimal(inv.get("tax"))
    tot = to_decimal(inv.get("total"))
    ship = to_decimal(inv.get("shipping"))
    disc = to_decimal(inv.get("discount"))
    tol = Decimal("0.01")

    if sub is not None and tot is not None:
        expected = sub + (tax or 0) + (ship or 0) - (disc or 0)
        if abs(expected - tot) > tol:
            errors.append(
                f"total mismatch: subtotal {sub} + tax {tax or 0} + shipping {ship or 0} "
                f"- discount {disc or 0} = {expected}, but total = {tot}"
            )
    else:
        warnings.append("cannot verify total (subtotal or total missing)")

    if inv.get("currency") is None:
        warnings.append("currency not explicitly stated")

    items = inv.get("line_items") or []
    amounts = [to_decimal(i.get("amount")) for i in items if i.get("amount") is not None]
    if amounts and sub is not None and abs(sum(amounts) - sub) > tol:
        errors.append(f"sum(line items) {sum(amounts)} != subtotal {sub}")
    for n, item in enumerate(items, 1):
        q = to_decimal(item.get("quantity"))
        p = to_decimal(item.get("unit_price"))
        a = to_decimal(item.get("amount"))
        if None not in (q, p, a) and abs(q * p - a) > tol:
            errors.append(f"line {n}: qty*price != amount")

    return {
        "status": "needs_review" if errors else "ok",
        "errors": errors,
        "warnings": warnings,
    }
