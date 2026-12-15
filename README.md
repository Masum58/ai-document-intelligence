# AI-Powered Document Intelligence System

An end-to-end document ingestion, OCR, structured AI extraction, financial validation, cross-verification, and semantic search platform built with **FastAPI**, **Celery + Redis**, **PostgreSQL**, **Qdrant**, **Google Gemini**, **PyMuPDF + OpenCV + Tesseract**, and **Next.js**.

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and set your `GEMINI_API_KEY`:
   ```bash
   cp .env.example .env
   ```
2. Build and start all 6 services (`frontend`, `api`, `worker`, `db`, `redis`, `qdrant`):
   ```bash
   docker-compose up -d --build
   ```
   *(After the first build, restart anytime after a PC/Docker reboot with `docker-compose up -d`.)*

3. Verify service health:
   ```bash
   docker-compose ps
   curl -s http://localhost:8000/health
   ```

## Service URLs

| Service | URL | Purpose |
| --- | --- | --- |
| **Next.js Web UI** | http://localhost:3000 | Multi-file upload, live progress, side-by-side review & edit, search, cross-verify |
| **FastAPI Swagger Docs** | http://localhost:8000/docs | Interactive REST API explorer |
| **Health Check** | http://localhost:8000/health | Readiness of API, PostgreSQL, Redis, Qdrant |
| **Qdrant Dashboard** | http://localhost:6333/dashboard | Vector DB collections & points inspector |
| **PostgreSQL** | `localhost:5432` (`docintel`) | Relational database |
| **Redis** | `localhost:6379` | Celery broker & sliding-window rate limiter |

## Key Capabilities

- **Multi-Format Ingestion**: Digital PDF (PyMuPDF), Scanned PDF / JPG / PNG / multi-page TIFF (OpenCV denoising, adaptive binarization, deskew + single-pass Tesseract OCR), and XLSX / XLS / CSV (encoding & delimiter auto-detection, empty-sheet skipping, deterministic multi-row ledger parsing).
- **1000-Page PDF Scalability**: Batch page streaming (`ThreadPoolExecutor` parallel OCR for scanned pages), live `pages_processed / pages_total` progress tracking, invoice boundary segmentation, and Map-Reduce chunking for >10-page single invoices.
- **Anti-Hallucination Grounding**: Strict `null_ungrounded` removal on digital/spreadsheet text, fuzzy `rapidfuzz` grounding on OCR text, and numeric verification across US/European formats.
- **Validation, Dedup & Cross-Verification**: `Decimal` math checks (`subtotal + tax + shipping - discount = total`, line-item sums, `qty * price`), duplicate invoice detection (separating invoices from ledger sheets), and **PDF–PDF** / **PDF–Excel** cross-verification.
- **Search & Auditability**: PostgreSQL keyword + range filtering, Qdrant cosine semantic search (`gemini-embedding-001`, 768-d), and full `processing_history` audit diffs on manual corrections.
- **Security**: Extension & executable magic-byte blocking, sanitized UUID filenames, upload size limits, optional `X-API-Key` authentication, and Redis rate limiting.

## Key API Endpoints (`/api/v1`)

- `POST /documents/upload` — Multi-file upload (`202 Accepted`, queued in Celery)
- `GET /documents` — Keyword (`q`) & structured filters (`status`, `file_type`, `supplier`, `date_from`, `date_to`, `min_total`, `max_total`)
- `GET /documents/{id}/status` — Live page-level progress
- `GET /documents/{id}` & `GET /documents/{id}/file` — Extracted invoices, issues, audit history & inline preview
- `POST /documents/{id}/reprocess` & `DELETE /documents/{id}` — Reprocess failed/review jobs or delete
- `PATCH /invoices/{invoice_id}` — Manual correction, `Decimal` re-validation, audit diff & Qdrant sync
- `GET /search/semantic` — Qdrant vector similarity search with metadata filters
- `POST /verify/cross` & `GET /verify/cross` — Run & inspect PDF–PDF / PDF–Excel cross-verification

## Running Automated Tests & Benchmarks

```bash
# Run pytest suite inside the API container (15 tests)
docker-compose exec -T api pytest -v

# Run 1000-page digital PDF + parallel OCR benchmark
docker-compose exec -T api python - < evaluation/benchmark_1000pages.py
```

## Documentation & Deliverables

- [Architecture Diagram & Design Decisions](docs/architecture.md)
- [Database Schema & Qdrant Index](docs/database_schema.md)
- [Evaluation Report](docs/evaluation_report.md)
- [AI Prompts & Development Disclosure](docs/ai_prompts_and_disclosure.md)
- [Walkthrough Recording Script](docs/walkthrough_script.md)
