# AI-Powered Document Intelligence System

Automated ingestion, OCR, structured AI extraction, financial validation, cross-verification, and searchable web dashboard for invoices, receipts, scanned PDFs, images, Excel spreadsheets, and CSV files.

## Project Structure

```text
doc-intel/
├── backend/
│   ├── app/
│   │   ├── api/         # FastAPI endpoints (upload, status, search, verify)
│   │   ├── core/        # Configuration, security, rate limiting
│   │   ├── db/          # PostgreSQL + pgvector models and queries
│   │   ├── pipeline/    # OCR, document loader, LLM extractor, grounding, validator
│   │   ├── schemas/     # Pydantic schemas
│   │   └── workers/     # Celery async tasks
│   ├── tests/           # Pytest suite
│   └── requirements.txt
├── frontend/            # Next.js web interface
├── evaluation/          # Synthetic data generator, batch runner, accuracy & silent-error scripts
└── docs/                # Architecture diagram, DB schema, evaluation report, AI disclosure
```
