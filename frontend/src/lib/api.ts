export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const API_KEY = process.env.NEXT_PUBLIC_API_KEY || "";

export interface LineItem {
  id?: string;
  line_number?: number;
  description: string | null;
  quantity: number | null;
  unit_price: number | null;
  amount: number | null;
}

export interface ValidationIssue {
  id: string;
  invoice_id: string | null;
  severity: "error" | "warning";
  code: string;
  message: string;
  resolved: boolean;
  created_at: string;
}

export interface ProcessingHistoryItem {
  id: string;
  invoice_id: string | null;
  event_type: string;
  details: Record<string, unknown> | null;
  actor: string;
  created_at: string;
}

export interface InvoiceRecord {
  id: string;
  document_id: string;
  page_start: number;
  page_end: number;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  carrier_name: string | null;
  subtotal: number | null;
  tax: number | null;
  shipping: number | null;
  discount: number | null;
  total: number | null;
  currency: string | null;
  source_method: string;
  validation_status: string;
  is_duplicate: boolean;
  duplicate_of_id: string | null;
  is_verified_manually: boolean;
  line_items: LineItem[];
  issues: ValidationIssue[];
}

export interface DocumentSummary {
  id: string;
  filename: string;
  file_type: string;
  file_size_bytes: number;
  status: string;
  pages_total: number;
  pages_processed: number;
  ocr_confidence: number | null;
  error_message: string | null;
  processing_seconds: number | null;
  invoice_count: number;
  primary_invoice_number: string | null;
  primary_supplier: string | null;
  primary_total: number | null;
  primary_currency: string | null;
  top_issue: string | null;
  created_at: string;
  updated_at: string;
}

export interface StatusCounts {
  all: number;
  completed: number;
  needs_review: number;
  processing: number;
  queued: number;
  failed: number;
}

export interface DocumentDetail extends DocumentSummary {
  raw_text: string | null;
  invoices: InvoiceRecord[];
  issues: ValidationIssue[];
  history: ProcessingHistoryItem[];
}

export interface SemanticHit {
  id: string;
  score: number;
  payload: {
    document_id: string;
    invoice_id: string;
    filename: string;
    doc_type: string;
    supplier_name: string;
    customer_name: string;
    invoice_number: string;
    invoice_date: string;
    total: number | null;
    currency: string;
    status: string;
    snippet: string;
  };
}

export interface CrossVerifyResult {
  id?: string;
  source_invoice_id: string;
  target_invoice_id: string | null;
  source_filename?: string | null;
  target_filename?: string | null;
  supplier_name?: string | null;
  invoice_number?: string | null;
  verification_type?: string;
  match_status: "matched" | "mismatch" | "missing_in_target" | "missing_in_source";
  discrepancies: Array<Record<string, unknown>>;
  created_at?: string;
}

export interface CrossVerifyRunResponse {
  verification_type: string;
  summary: {
    matched: number;
    mismatch: number;
    missing_in_target: number;
    missing_in_source: number;
  };
  results: CrossVerifyResult[];
}

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { ...(extra || {}) };
  if (API_KEY) {
    headers["X-API-Key"] = API_KEY;
  }
  return headers;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: authHeaders(init?.headers as Record<string, string> | undefined),
  });
  if (!res.ok) {
    const errText = await res.text();
    let msg = errText;
    try {
      const parsed = JSON.parse(errText);
      msg = parsed.detail || errText;
    } catch {
      // keep raw text
    }
    throw new Error(msg || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export async function getHealth(): Promise<{ status: string; services: Record<string, string> }> {
  return apiFetch("/health");
}

export async function uploadDocuments(files: File[]): Promise<DocumentSummary[]> {
  const form = new FormData();
  for (const f of files) {
    form.append("files", f);
  }
  return apiFetch("/api/v1/documents/upload", {
    method: "POST",
    body: form,
  });
}

export async function listDocuments(params: {
  q?: string;
  status?: string;
  file_type?: string;
  supplier?: string;
  date_from?: string;
  date_to?: string;
  min_total?: string;
  max_total?: string;
  limit?: number;
  offset?: number;
}): Promise<{ total: number; status_counts?: StatusCounts; items: DocumentSummary[] }> {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") sp.set(k, String(v));
  });
  return apiFetch(`/api/v1/documents?${sp.toString()}`);
}

export async function getDocumentDetail(id: string): Promise<DocumentDetail> {
  return apiFetch(`/api/v1/documents/${id}`);
}

export function getDocumentFileUrl(id: string): string {
  return `${API_BASE}/api/v1/documents/${id}/file`;
}

export async function reprocessDocument(id: string): Promise<{ status: string }> {
  return apiFetch(`/api/v1/documents/${id}/reprocess`, { method: "POST" });
}

export async function deleteDocument(id: string): Promise<{ deleted: string }> {
  return apiFetch(`/api/v1/documents/${id}`, { method: "DELETE" });
}

export async function updateInvoice(
  invoiceId: string,
  payload: Partial<
    Omit<
      InvoiceRecord,
      | "id"
      | "document_id"
      | "issues"
      | "validation_status"
      | "is_duplicate"
      | "duplicate_of_id"
      | "is_verified_manually"
      | "source_method"
      | "page_start"
      | "page_end"
    >
  >
): Promise<InvoiceRecord> {
  return apiFetch(`/api/v1/invoices/${invoiceId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function semanticSearch(params: {
  q: string;
  status?: string;
  doc_type?: string;
  supplier_name?: string;
  limit?: number;
}): Promise<{ query: string; count: number; results: SemanticHit[] }> {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") sp.set(k, String(v));
  });
  return apiFetch(`/api/v1/search/semantic?${sp.toString()}`);
}

export async function runCrossVerify(
  verification_type: "pdf_pdf" | "pdf_excel",
  source_document_ids?: string[],
  target_document_ids?: string[]
): Promise<CrossVerifyRunResponse> {
  return apiFetch("/api/v1/verify/cross", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      verification_type,
      source_document_ids: source_document_ids?.length ? source_document_ids : null,
      target_document_ids: target_document_ids?.length ? target_document_ids : null,
    }),
  });
}

export async function listCrossVerifications(): Promise<{
  count: number;
  items: CrossVerifyResult[];
}> {
  return apiFetch("/api/v1/verify/cross?limit=100");
}
