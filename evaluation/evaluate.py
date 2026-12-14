import json, os, re, sys
from collections import defaultdict

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABELS = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "evaluation/data/labels.json")
OUT = sys.argv[2] if len(sys.argv) > 2 else str(ROOT / "evaluation/outputs/output")
FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "carrier_name",
          "subtotal", "tax", "shipping", "discount", "total", "currency"]
NUMERIC = {"subtotal", "tax", "shipping", "discount", "total"}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def same(f, pred, truth):
    if pred is None and truth is None:
        return True
    if pred is None or truth is None:
        return False
    if f in NUMERIC:
        return abs(float(pred) - float(truth)) < 0.01
    return norm(pred) == norm(truth)


labels = json.load(open(LABELS))
stats = {f: {"c": 0, "t": 0, "h": 0, "m": 0} for f in FIELDS}
by_fmt = defaultdict(lambda: [0, 0])
times, times_fmt = [], defaultdict(list)
li_ok = li_tot = 0
tp = fp = fn = tn = 0
processed = failed = 0
details = []

for name, truth in labels.items():
    fmt = truth.get("format") or os.path.splitext(name)[1].lstrip(".")
    path = os.path.join(OUT, name + ".json")
    if not os.path.exists(path):
        failed += 1
        details.append(f"{name} | NO OUTPUT")
        continue
    res = json.load(open(path))
    times.append(res.get("seconds", 0))
    times_fmt[fmt].append(res.get("seconds", 0))
    exp = truth.get("expected_review")
    if res.get("status") == "failed":
        failed += 1
        details.append(f"{name} | PIPELINE FAILED: {res.get('error')}")
        if exp is not None:   # failed docs are surfaced to humans anyway
            tp += int(exp); fp += int(not exp)
        continue
    processed += 1
    pred = res["extracted"]
    for f in FIELDS:
        p, t = pred.get(f), truth.get(f)
        s = stats[f]
        s["t"] += 1
        by_fmt[fmt][1] += 1
        if same(f, p, t):
            s["c"] += 1
            by_fmt[fmt][0] += 1
        else:
            if t is None:
                s["h"] += 1
            elif p is None:
                s["m"] += 1
            details.append(f"{name} | {f}: predicted={p!r} truth={t!r}")
    pa = sorted(round(float(i["amount"]), 2) for i in pred.get("line_items", []) if i.get("amount") is not None)
    ta = sorted(round(float(x), 2) for x in truth.get("line_item_amounts", []))
    li_tot += 1
    li_ok += int(pa == ta)
    if exp is not None:
        flagged = res["validation"]["status"] != "ok"
        tp += int(flagged and exp); fp += int(flagged and not exp)
        fn += int((not flagged) and exp); tn += int((not flagged) and not exp)

n = len(labels)
print(f"\nLabeled documents: {n}  |  processed: {processed}  |  failed: {failed}")
print(f"Document success rate: {processed/n*100:.1f}%   failure rate: {failed/n*100:.1f}%")
print(f"\n{'field':<16}{'accuracy':>9}{'halluc':>8}{'missed':>8}")
for f, s in stats.items():
    if s["t"]:
        print(f"{f:<16}{s['c']/s['t']*100:>8.1f}%{s['h']:>8}{s['m']:>8}")
tc = sum(s["c"] for s in stats.values()); tt = sum(s["t"] for s in stats.values())
if tt:
    print(f"\nOverall field accuracy: {tc}/{tt} = {tc/tt*100:.1f}%")
print(f"Line items fully correct: {li_ok}/{li_tot}")
print("\nAccuracy by format:")
for k, (c, t) in sorted(by_fmt.items()):
    print(f"  {k:<14}{c/t*100:>6.1f}%   ({c}/{t} fields, avg {sum(times_fmt[k])/len(times_fmt[k]):.1f}s/doc)")
if tp + fp + fn + tn:
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    print(f"\nManual-review flagging: TP={tp} FP={fp} FN={fn} TN={tn}  precision={prec:.2f} recall={rec:.2f}")
if times:
    st = sorted(times)
    print(f"\nTime/doc: avg {sum(st)/len(st):.2f}s  median {st[len(st)//2]:.2f}s  "
          f"p95 {st[min(len(st)-1, int(0.95*len(st)))]:.2f}s  max {st[-1]:.2f}s")
print("\nMistakes:")
print("\n".join(details) if details else "none")
