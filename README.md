# AI-Powered Document Intelligence System

Automated ingestion, OCR, structured AI extraction, financial validation, cross-verification, and searchable web dashboard for invoices, receipts, scanned PDFs, images, Excel spreadsheets, and CSV files.

## Quick Start (After PC / Docker Restart)

1. Make sure Docker is running on your machine.
2. Ensure `.env` exists in the project root (copy from `.env.example` and add your `GEMINI_API_KEY`).
3. Start all services from the project root:

```bash
docker-compose up -d
```

Check running containers & health:

```bash
docker-compose ps
curl -s http://localhost:8000/health
```

Other handy commands:
- Rebuild after changing `Dockerfile` or `requirements.txt`: `docker-compose up -d --build`
- View live logs: `docker-compose logs -f api worker`
- Stop containers (keeps database & uploads): `docker-compose down`

## Service URLs

| Service | URL | Purpose |
| --- | --- | --- |
| Frontend UI *(Step 4)* | http://localhost:3000 | Main web dashboard (upload, inspect, search, verify) |
| Backend API Swagger | http://localhost:8000/docs | Interactive REST API docs & testing |
| Backend Health | http://localhost:8000/health | Status of API, PostgreSQL, Redis, Qdrant |
| Qdrant Dashboard | http://localhost:6333/dashboard | Vector DB collections & points inspector |
| PostgreSQL | `localhost:5432` (`docintel`) | Relational storage |
| Redis | `localhost:6379` | Celery queue & rate limiter |

## Project Structure

```text
doc-intel/
├── backend/
│   ├── app/
│   │   ├── api/         # FastAPI endpoints (upload, status, search, verify)
│   │   ├── core/        # Configuration, security, rate limiting
│   │   ├── db/          # PostgreSQL + Qdrant vector store
│   │   ├── pipeline/    # OCR, streaming PDF, spreadsheet ledger, LLM extractor, grounding, validator, dedup, cross-verify
│   │   ├── schemas/     # Pydantic schemas
│   │   └── workers/     # Celery async tasks
│   ├── tests/           # Pytest suite
│   └── requirements.txt
├── frontend/            # Next.js web interface
├── evaluation/          # Synthetic data generator, batch runner, accuracy & silent-error scripts
├── docs/                # Architecture diagram, DB schema, evaluation report, AI disclosure
└── docker-compose.yml
```
