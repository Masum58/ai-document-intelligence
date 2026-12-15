# System Architecture & Design Decisions

## High-Level Architecture

```mermaid
flowchart TB
    User["User / Reviewer Browser"] --> FE["Next.js Frontend (:3000)"]
    FE -->|REST JSON + Multipart Upload| API["FastAPI Backend (:8000)"]

    subgraph Security["API Guardrails"]
        API --> Auth["X-API-Key Auth + Redis Rate Limiter"]
        Auth --> UploadCheck["Extension, Size & Executable-Signature Check"]
    end

    API -->|Store File| Vol["Shared Uploads Volume (/app/uploads)"]
    API -->|Queue Job| Redis["Redis (:6379)"]
    API -->|Read/Write Metadata & Filter| PG["PostgreSQL (:5432)"]
    API -->|Semantic Search| Qdrant["Qdrant Vector DB (:6333)"]

    Redis --> Worker["Celery Worker (Concurrency=2)"]
    Worker -->|Read File| Vol
    Worker -->|Page Stream / OCR / Ledger Parse| Pipeline["Document Processing Pipeline"]
    Pipeline -->|Structured Extraction + Embeddings| Gemini["Google Gemini API"]
    Worker -->|Persist Results & Audit Trail| PG
    Worker -->|Upsert 768-d Embeddings| Qdrant
```

## Document Ingestion & 1000-Page PDF Pipeline

```mermaid
flowchart LR
    File["Uploaded File"] --> Type{"File Type"}
    Type -->|PDF| Stream["PyMuPDF Batch Streamer (batch=20)"]
    Stream --> CheckText{"Native Text >= 50 chars?"}
    CheckText -->|Yes| DigitalPage["Direct Text Extraction"]
    CheckText -->|No| OCRPool["ThreadPool (4 workers): 300 DPI + OpenCV Deskew + Single-Pass Tesseract"]
    DigitalPage --> Seg["Invoice Boundary Segmentation"]
    OCRPool --> Seg
    Seg -->|<= 10 pages/invoice| LLM["Gemini Structured JSON Extraction"]
    Seg -->|> 10 pages/invoice| MapReduce["Map-Reduce: Header Pages + 5-Page Line-Item Chunks"]

    Type -->|JPG / PNG / TIFF| ImgOCR["OpenCV Preprocess + Multi-Frame Tesseract OCR"]
    ImgOCR --> LLM

    Type -->|XLSX / XLS / CSV| LedgerCheck{"Tabular Multi-Row Ledger?"}
    LedgerCheck -->|Yes| DetParse["Deterministic Pandas/CSV Row Parser"]
    LedgerCheck -->|No| LLM

    LLM --> Ground["Anti-Hallucination Grounding (Strict vs Fuzzy OCR)"]
    DetParse --> Val["Decimal Math, Required Fields & Dedup Checks"]
    Ground --> Val
    Val --> Store["PostgreSQL + Qdrant Sync"]
```

## Key Engineering & Design Decisions

1. **Non-Blocking API + Celery/Redis Workers**:
   - OCR (`fastNlMeansDenoising` + Tesseract) and LLM extraction take seconds to minutes on large files. FastAPI immediately returns `202 Accepted` with a document UUID, while Celery workers update `pages_processed / pages_total` in PostgreSQL per batch so the UI shows live progress.
2. **Streaming + Boundary Segmentation instead of RAG for 1000-Page Extraction**:
   - RAG retrieves only top-$k$ chunks for Q&A and would silently drop invoices or line items during exhaustive extraction. Instead, `pdf_stream.py` streams pages in batches without caching 1000 PNGs in RAM, segments multi-invoice PDFs by invoice-number/header transitions, and uses Map-Reduce chunking for single invoices exceeding 10 pages.
   - Vector search (`Qdrant` + `gemini-embedding-001`) is used strictly where it excels: **post-extraction semantic search** across processed invoices.
3. **PostgreSQL + Dedicated Qdrant Vector DB**:
   - PostgreSQL (`Numeric(14,2)` / `Decimal`) enforces relational integrity, financial precision, keyword/range filtering, and manual correction audit logs.
   - Qdrant provides fast cosine HNSW semantic search (`768`-dim `gemini-embedding-001`) with keyword payload filters (`supplier_name`, `doc_type`, `status`), synchronized deterministically by `invoice_id`.
4. **Deterministic Grounding Layer (`grounding.py`)**:
   - Digital PDFs and spreadsheets enforce strict grounding (`null_ungrounded` strips any LLM value absent from source text).
   - Scanned/OCR documents use fuzzy matching (`rapidfuzz >= 85%`) so image-verified values are preserved when OCR has minor typos, while flagging unverified fields for human review.
5. **Spreadsheet Class Separation for Dedup & Cross-Verification**:
   - Tabular multi-row Excel/CSV ledgers are parsed deterministically without LLM calls (`source_method = "spreadsheet_ledger"`).
   - Duplicate detection separates standard invoices from ledger rows so an invoice present in both a PDF and an Excel ledger is matched during **PDF–Excel cross-verification** rather than falsely flagged as a duplicate upload.
