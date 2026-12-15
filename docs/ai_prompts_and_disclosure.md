# AI Prompts & AI-Assisted Development Disclosure

## 1. Production Prompts Used in Extraction Pipeline

All prompts are defined in [extractor.py](../backend/app/pipeline/extractor.py) and enforce `temperature=0` with strict Pydantic structured JSON output (`response_mime_type="application/json"`, `response_schema=Invoice` / `LineItemsBatch`).

### A. Primary Invoice Extraction Prompt

```text
You extract data from an invoice. You get extracted text and sometimes page images.
The text may come from OCR (can contain recognition errors) or from a spreadsheet
(rows of cells). Use images, when given, to understand layout and to verify OCR text
(if OCR text has a minor character typo that contradicts a clear image or domain name, prefer the image).

Rules:
- Return ONLY values explicitly present in the document. If missing or unclear, return null. NEVER guess.
- supplier_name = the company that ISSUES the invoice (seller). A shipping company or
  carrier (FedEx, DHL, etc.) is NOT the supplier; put it in carrier_name.
- customer_name = the party under "Bill To" (the one billed). NOT the "Ship To" party.
- If a label exists but has no value next to it, return null for it.
- shipping = shipping/handling charge. discount = discount amount (positive number).
- currency: ISO code only if explicitly stated (e.g. text says USD). A bare "$" symbol alone is NOT enough, use null.
- Dates as YYYY-MM-DD. Numbers as plain numbers (no symbols or thousand separators).
```

### B. Multi-Page Continuation Line-Items Prompt (Map-Reduce)

```text
Extract ONLY the invoice line_items from these continuation pages.
Return ONLY items explicitly present in the text. Do NOT invent quantities, prices, or amounts.
```

### C. Post-LLM Anti-Hallucination & Grounding Guardrails

1. **Digital PDF & Spreadsheets (`null_ungrounded`)**: Any extracted string value (`invoice_number`, `supplier_name`, `customer_name`, `carrier_name`) not found in normalized source text is set to `null` and logged as a warning.
2. **Scanned / OCR Documents (`find_ungrounded_strings(..., fuzzy=True)`)**: Uses `rapidfuzz` (`partial_ratio >= 85`) to allow minor OCR noise while keeping image-derived values and flagging unverified fields as `needs_review`.
3. **Numeric Grounding (`add_grounding`)**: Verifies all monetary amounts (`subtotal`, `tax`, `shipping`, `discount`, `total`, and `line_items[].amount`) exist in the extracted document numbers (supporting US `1,234.56`, European `1.234,56`, and negative/discount numbers).

---

## 2. Disclosure of AI-Assisted Development

- **AI Pair-Programming Assistance**: AI coding assistants were used during development for architectural planning, boilerplate scaffolding (FastAPI endpoints, SQLAlchemy models, Next.js components, and pytest fixtures), refactoring, and documentation drafting.
- **Human Engineering Ownership**: All system architecture decisions, synthetic evaluation design, failure-mode debugging (e.g., silent error auditing, OCR vs. image conflict handling, Gemini embedding dimension verification, and separating ledger vs. invoice duplicate checks), and live Docker verification were reviewed and tested directly against running services.
- **Runtime AI Models**:
  - Extraction: `gemini-3.5-flash-lite` (configurable via `GEMINI_MODEL`).
  - Semantic Embeddings: `gemini-embedding-001` (`768` dimensions via `output_dimensionality=768`).
