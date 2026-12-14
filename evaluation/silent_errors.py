import json, os, re, sys

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
labels = json.load(open(sys.argv[1] if len(sys.argv) > 1 else ROOT / "evaluation/data/dataset2/labels.json"))
OUT = sys.argv[2] if len(sys.argv) > 2 else str(ROOT / "evaluation/outputs/output_final")
FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "carrier_name",
          "subtotal", "tax", "shipping", "discount", "total", "currency"]
NUM = {"subtotal", "tax", "shipping", "discount", "total"}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def same(f, p, t):
    if p is None and t is None:
        return True
    if p is None or t is None:
        return False
    if f in NUM:
        return abs(float(p) - float(t)) < 0.01
    return norm(p) == norm(t)


wrong = silent = 0
for name, t in labels.items():
    r = json.load(open(os.path.join(OUT, name + ".json")))
    if r.get("status") == "failed":
        continue
    pred = r["extracted"]
    bad = [f for f in FIELDS if not same(f, pred.get(f), t.get(f))]
    pa = sorted(round(float(i["amount"]), 2) for i in pred.get("line_items", []) if i.get("amount") is not None)
    ta = sorted(round(float(x), 2) for x in t.get("line_item_amounts", []))
    if pa != ta:
        bad.append("line_items")
    if bad:
        wrong += 1
        flagged = r["validation"]["status"] != "ok"
        silent += int(not flagged)
        print(f"{name}  wrong={bad}  flagged_for_review={flagged}")
print(f"\nwrong documents: {wrong} | silent (wrong AND not flagged): {silent}")
