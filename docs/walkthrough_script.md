# Walkthrough Video Recording Script (3–5 Minutes)

Record your screen (e.g. QuickTime `Cmd + Shift + 5` or Loom/OBS) while running the Docker stack (`docker-compose up -d`).

## Suggested Flow

1. **0:00 – 0:30 | System Overview & Stack Health**
   - Show terminal: `docker-compose ps` (6 running containers: `frontend`, `api`, `worker`, `db`, `redis`, `qdrant`).
   - Open `http://localhost:8000/health` (or point to the green `API Online` pill in the top-right of `http://localhost:3000`).

2. **0:30 – 1:30 | Multi-Format Upload & Live Progress**
   - Open `http://localhost:3000`.
   - Drag & drop multiple files at once from `evaluation/data/samples/` (e.g., `inv1.pdf`, `inv1_scan.png`, `inv1_sheet.xlsx`, `corrupted.pdf`).
   - Show live `queued -> processing -> completed / needs_review / failed` status updates.
   - Highlight `corrupted.pdf` failing gracefully without crashing the worker, and click **Reprocess**.

3. **1:30 – 2:45 | Side-by-Side Inspection, Validation & Manual Correction**
   - Click **Inspect** on a `needs_review` (or `completed`) invoice.
   - Show original document preview on the left + extracted raw/OCR text, and editable fields + validation badges on the right.
   - Edit a value (e.g., fix `total` or fill `currency`), click **Save Corrections & Re-validate**, and show:
     - Status updating to `ok` / `completed`
     - **Processing & Audit History** recording the exact `before -> after` diff.

4. **2:45 – 3:30 | Keyword Filtering & Semantic AI Search**
   - Back on the main dashboard, filter by keyword/format/status.
   - Switch toggle to **Semantic AI**, search `"ergonomic keyboard"` or `"office supplies"`, and show Qdrant similarity scores (`%`) and matching results.

5. **3:30 – 4:15 | PDF–PDF & PDF–Excel Cross-Verification**
   - Upload a CSV/Excel ledger alongside PDFs (e.g. with one matching invoice and one intentional total mismatch).
   - Switch to the **Cross-Verify** tab, click **Run PDF ↔ Excel Verification**, and show the KPI cards (`Matched`, `Discrepancies`, `Missing`) and exact `diff` table.

6. **4:15 – 4:30 | Tests & Evaluation Wrap-Up**
   - Briefly show terminal output of `docker-compose exec api pytest -v` (`15 passed`) and mention `docs/evaluation_report.md` (`99.8%` field accuracy on unseen synthetic test set, `0.102s` 1000-page PDF streaming benchmark).
