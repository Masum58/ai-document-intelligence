# Database Schema & Vector Store Design

## PostgreSQL Entity-Relationship Diagram

```mermaid
erDiagram
    DOCUMENTS ||--o{ INVOICES : "contains (1..N)"
    DOCUMENTS ||--o{ VALIDATION_ISSUES : "has"
    DOCUMENTS ||--o{ PROCESSING_HISTORY : "logs"
    INVOICES ||--o{ INVOICE_LINE_ITEMS : "contains"
    INVOICES ||--o{ VALIDATION_ISSUES : "triggers"
    INVOICES ||--o{ CROSS_VERIFICATIONS : "source/target"
    INVOICES o|--o| INVOICES : "duplicate_of"

    DOCUMENTS {
        uuid id PK
        varchar filename
        varchar file_hash "SHA-256 index"
        varchar file_type
        int file_size_bytes
        varchar storage_path
        varchar status "queued|processing|completed|needs_review|failed"
        int pages_total
        int pages_processed
        float ocr_confidence
        text raw_text
        text error_message
        float processing_seconds
        timestamptz created_at
        timestamptz updated_at
    }

    INVOICES {
        uuid id PK
        uuid document_id FK
        int page_start
        int page_end
        varchar invoice_number "indexed"
        date invoice_date "indexed"
        varchar supplier_name "indexed"
        varchar customer_name
        varchar carrier_name
        numeric subtotal "14,2"
        numeric tax "14,2"
        numeric shipping "14,2"
        numeric discount "14,2"
        numeric total "14,2 indexed"
        varchar currency
        varchar source_method
        varchar validation_status "ok|needs_review"
        boolean is_duplicate
        uuid duplicate_of_id FK
        boolean is_verified_manually
        timestamptz created_at
        timestamptz updated_at
    }

    INVOICE_LINE_ITEMS {
        uuid id PK
        uuid invoice_id FK
        int line_number
        text description
        numeric quantity "14,4"
        numeric unit_price "14,4"
        numeric amount "14,2"
    }

    VALIDATION_ISSUES {
        uuid id PK
        uuid document_id FK
        uuid invoice_id FK
        varchar severity "error|warning"
        varchar code "missing_field|total_mismatch|ungrounded|duplicate_invoice|low_ocr_confidence"
        text message
        boolean resolved
        timestamptz created_at
    }

    PROCESSING_HISTORY {
        uuid id PK
        uuid document_id FK
        uuid invoice_id FK
        varchar event_type "uploaded|processing_started|extracted|manual_correction|reprocess_queued|failed"
        jsonb details "audit diff or metadata"
        varchar actor "user|worker|system"
        timestamptz created_at
    }

    CROSS_VERIFICATIONS {
        uuid id PK
        uuid source_invoice_id FK
        uuid target_invoice_id FK
        varchar verification_type "pdf_pdf|pdf_excel"
        varchar match_status "matched|mismatch|missing_in_target|missing_in_source"
        jsonb discrepancies
        timestamptz created_at
    }
```

## Qdrant Vector Collection (`documents`)

- **Vector Config**: `size = 768` (`gemini-embedding-001` with `output_dimensionality=768`), `distance = Cosine`.
- **Point ID**: Deterministic UUID equal to `invoice.id` (prevents duplicates on manual edits or reprocessing).
- **Payload Schema & Keyword Indexes**:
  - `document_id` (`keyword`)
  - `invoice_id` (`keyword`)
  - `supplier_name` (`keyword`)
  - `invoice_number` (`keyword`)
  - `doc_type` (`keyword`)
  - `status` (`keyword`)
  - Additional stored payload fields: `filename`, `customer_name`, `invoice_date`, `total`, `currency`, `snippet`.
