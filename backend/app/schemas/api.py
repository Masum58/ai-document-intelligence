import datetime as dt
import uuid
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class LineItemPayload(BaseModel):
    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None


class LineItemOut(LineItemPayload):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    line_number: int


class ValidationIssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    invoice_id: Optional[uuid.UUID] = None
    severity: str
    code: str
    message: str
    resolved: bool
    created_at: dt.datetime


class ProcessingHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    invoice_id: Optional[uuid.UUID] = None
    event_type: str
    details: Optional[Dict[str, Any]] = None
    actor: str
    created_at: dt.datetime


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    document_id: uuid.UUID
    page_start: int
    page_end: int
    invoice_number: Optional[str] = None
    invoice_date: Optional[dt.date] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    carrier_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    shipping: Optional[float] = None
    discount: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    source_method: str
    validation_status: str
    is_duplicate: bool
    duplicate_of_id: Optional[uuid.UUID] = None
    is_verified_manually: bool
    line_items: List[LineItemOut] = Field(default_factory=list)
    issues: List[ValidationIssueOut] = Field(default_factory=list)


class DocumentSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    filename: str
    file_type: str
    file_size_bytes: int
    status: str
    pages_total: int
    pages_processed: int
    ocr_confidence: Optional[float] = None
    error_message: Optional[str] = None
    processing_seconds: Optional[float] = None
    invoice_count: int = 0
    primary_invoice_number: Optional[str] = None
    primary_supplier: Optional[str] = None
    primary_total: Optional[float] = None
    primary_currency: Optional[str] = None
    top_issue: Optional[str] = None
    created_at: dt.datetime
    updated_at: dt.datetime


class DocumentDetailOut(DocumentSummaryOut):
    raw_text: Optional[str] = None
    invoices: List[InvoiceOut] = Field(default_factory=list)
    issues: List[ValidationIssueOut] = Field(default_factory=list)
    history: List[ProcessingHistoryOut] = Field(default_factory=list)


class DocumentStatusOut(BaseModel):
    id: uuid.UUID
    filename: str
    status: str
    pages_total: int
    pages_processed: int
    progress_pct: float
    error_message: Optional[str] = None
    updated_at: dt.datetime


class InvoicePatchRequest(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[dt.date] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    carrier_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    shipping: Optional[float] = None
    discount: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: Optional[List[LineItemPayload]] = None


class CrossVerifyRequest(BaseModel):
    verification_type: str = Field(..., pattern="^(pdf_pdf|pdf_excel)$")
    source_document_ids: Optional[List[uuid.UUID]] = None
    target_document_ids: Optional[List[uuid.UUID]] = None
