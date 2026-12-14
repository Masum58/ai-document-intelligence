import os
import sys
from pathlib import Path
import cv2
import numpy as np
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.pipeline.ocr import ocr_image_file  # noqa: E402

SCANS_DIR = ROOT / "evaluation/data/scans"
SAMPLES_DIR = ROOT / "evaluation/data/samples"
os.makedirs(SCANS_DIR, exist_ok=True)
page = pymupdf.open(str(SAMPLES_DIR / "inv1.pdf"))[0]
page.get_pixmap(dpi=150).save(str(SCANS_DIR / "clean.png"))
img = cv2.imread(str(SCANS_DIR / "clean.png"))
h, w = img.shape[:2]

# fake bad scan: rotate 3 deg, blur, noise
M = cv2.getRotationMatrix2D((w / 2, h / 2), 3, 1.0)
bad = cv2.warpAffine(img, M, (w, h), borderValue=(255, 255, 255))
bad = cv2.GaussianBlur(bad, (3, 3), 0)
noise = np.random.normal(0, 12, bad.shape).astype(np.int16)
bad = np.clip(bad.astype(np.int16) + noise, 0, 255).astype(np.uint8)
cv2.imwrite(str(SCANS_DIR / "bad_scan.png"), bad)

for name in ["clean.png", "bad_scan.png"]:
    r = ocr_image_file(str(SCANS_DIR / name))[0]
    print(f"\n=== {name} === confidence {r['confidence']}  words {r['words']}  deskew {r['deskew_angle']}")
    print(r["text"][:600])
    for key in ["84920", "134.74", "115.50", "Eleanor"]:
        print(f"  contains '{key}':", key in r["text"])
