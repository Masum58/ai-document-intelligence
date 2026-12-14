import glob
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.pipeline.extractor import process_document  # noqa: E402
from app.pipeline.processor import SUPPORTED  # noqa: E402

IN_DIR = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "evaluation/data/samples")
OUT_DIR = sys.argv[2] if len(sys.argv) > 2 else str(ROOT / "evaluation/outputs/output")


def save(out_dir, name, result):
    with open(os.path.join(out_dir, name + ".json"), "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    files = sorted(f for f in glob.glob(os.path.join(IN_DIR, "*")) if f.lower().endswith(SUPPORTED))
    summary = {"ok": 0, "needs_review": 0, "failed": 0}
    for path in files:
        name = os.path.basename(path)
        result = process_document(path)
        save(OUT_DIR, name, result)
        if result.get("status") == "failed":
            summary["failed"] += 1
            print(f"{name:<26} FAILED        {result.get('error')}")
            continue
        validation = result["validation"]
        summary[validation["status"]] += 1
        print(
            f"{name:<26} {validation['status']:<13} {result['seconds']}s  "
            f"methods={result['methods']}  ocr_conf={result['ocr_confidence']}"
        )
        for err in validation["errors"]:
            print(f"      - {err}")

    print(f"\nSummary: {summary}")


if __name__ == "__main__":
    main()
