import json, csv, os, shutil
from pathlib import Path
import pymupdf
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data"
SAMPLES = DATA_DIR / "samples"
SCANS = DATA_DIR / "scans"
LABELS_FILE = DATA_DIR / "labels.json"

os.makedirs(SAMPLES, exist_ok=True)

# scanned PDF (image only, no text layer) and image file, from the degraded scan
img = pymupdf.open(str(SCANS / "bad_scan.png"))
pymupdf.open("pdf", img.convert_to_pdf()).save(str(SAMPLES / "inv1_scan.pdf"))
shutil.copy(SCANS / "bad_scan.png", SAMPLES / "inv1_scan.png")

kv = [["PROFORMA INVOICE", ""], ["Supplier", "ABC Trading"], ["Website", "www.abctrading.com"],
      ["Bill To", "Eleanor Vance"], ["Ship To", "Marcus Brody"], ["Invoice #", "84920"],
      ["Invoice Date", "2023-10-01"], ["Carrier", "SwiftLogistics"], ["Subtotal", 115.5],
      ["Tax ($)", 9.24], ["Shipping ($)", 10], ["Total Amount", 134.74],
      ["Notes", "This invoice is in USD."]]
items = [["Description", "Price", "Quantity", "Amount"],
         ["Ergonomic Keyboard", 45.0, 2, 90.0], ["Wireless Mouse", 25.5, 1, 25.5]]

with pd.ExcelWriter(SAMPLES / "inv1_sheet.xlsx") as w:   # 3 sheets, one empty
    pd.DataFrame(kv).to_excel(w, sheet_name="Invoice", header=False, index=False)
    pd.DataFrame(items).to_excel(w, sheet_name="Items", header=False, index=False)
    pd.DataFrame().to_excel(w, sheet_name="Empty")

with open(SAMPLES / "inv1_sheet.csv", "w", newline="") as f:
    cw = csv.writer(f)
    cw.writerows(kv)
    cw.writerow([])
    cw.writerows(items)

# failure scenarios
open(SAMPLES / "corrupted.pdf", "wb").write(os.urandom(2048))
open(SAMPLES / "corrupted.xlsx", "wb").write(os.urandom(2048))
open(SAMPLES / "empty.csv", "wb").write(b"")

# same invoice in new formats -> same ground truth
labels = json.load(open(LABELS_FILE))
for n in ["inv1_scan.pdf", "inv1_scan.png", "inv1_sheet.xlsx", "inv1_sheet.csv"]:
    labels[n] = dict(labels["inv1.pdf"])
json.dump(labels, open(LABELS_FILE, "w"), indent=2)
print("test files created, labels updated:", len(labels), "documents")
