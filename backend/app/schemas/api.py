"""Request and response models for the REST API."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer, field_validator

# Money is stored as Decimal; serialise as a JSON number for clients.
Num = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]


def _as_utc(value: datetime) -> datetime:
    # SQLite drops tzinfo on read; every timestamp is written in UTC, so restore it.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


UtcDatetime = Annotated[datetime, AfterValidator(_as_utc)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UploadedDocument(BaseModel):
    id: str
    filename: str
    status: str
    duplicate_of: str | None = None


class UploadRejected(BaseModel):
    filename: str
    reason: str


class UploadResponse(BaseModel):
    accepted: list[UploadedDocument]
    rejected: list[UploadRejected]


class DocumentSummary(ORM):
    id: str
    original_filename: str
    file_type: str
    size_bytes: int
    status: str
    stage: str | None
    progress: int
    page_count: int | None
    sheet_count: int | None
    ocr_pages: int
    error_message: str | None
    warnings: list[str]
    attempts: int
    duplicate_of: str | None
    processing_ms: int | None
    created_at: UtcDatetime
    completed_at: UtcDatetime | None
    invoice_count: int = 0
    review_count: int = 0


class DocumentList(BaseModel):
    items: list[DocumentSummary]
    total: int


class StatusOut(ORM):
    id: str
    status: str
    stage: str | None
    progress: int
    error_message: str | None
    attempts: int


class LineItemOut(ORM):
    id: int
    position: int
    description: str | None
    quantity: Num | None
    unit_price: Num | None
    amount: Num | None


class IssueOut(ORM):
    id: int
    rule: str
    field: str | None
    severity: str
    message: str


class CorrectionOut(ORM):
    id: int
    field: str
    old_value: str | None
    new_value: str | None
    corrected_by: str
    created_at: UtcDatetime


class InvoiceOut(ORM):
    id: str
    document_id: str
    position: int
    source_pages: list[int]
    source_sheet: str | None
    invoice_number: str | None
    invoice_date: str | None
    supplier_name: str | None
    customer_name: str | None
    subtotal: Num | None
    tax: Num | None
    total: Num | None
    currency: str | None
    field_confidence: dict[str, float]
    uncertain_fields: list[str]
    extraction_method: str
    extraction_notes: str | None
    needs_review: bool
    is_corrected: bool
    reviewed_at: UtcDatetime | None
    line_items: list[LineItemOut]
    issues: list[IssueOut]


class InvoiceDetail(InvoiceOut):
    corrections: list[CorrectionOut]


class InvoiceListItem(ORM):
    id: str
    document_id: str
    document_filename: str
    invoice_number: str | None
    invoice_date: str | None
    supplier_name: str | None
    customer_name: str | None
    total: Num | None
    currency: str | None
    needs_review: bool
    is_corrected: bool
    issue_count: int
    extraction_method: str


class InvoiceList(BaseModel):
    items: list[InvoiceListItem]
    total: int


class EventOut(ORM):
    id: int
    attempt: int
    step: str
    status: str
    duration_ms: int | None
    message: str | None
    created_at: UtcDatetime


class PageOut(ORM):
    page_number: int
    sheet_name: str | None
    method: str
    ocr_confidence: float | None
    text: str


class DocumentDetail(DocumentSummary):
    invoices: list[InvoiceOut]


class LineItemIn(BaseModel):
    description: str | None = Field(default=None, max_length=2000)
    quantity: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    unit_price: Decimal | None = Field(default=None, max_digits=18, decimal_places=4)
    amount: Decimal | None = Field(default=None, max_digits=18, decimal_places=2)


class InvoiceCorrection(BaseModel):
    """Partial update: only fields that are present are changed. Send null to clear a value."""

    model_config = ConfigDict(extra="forbid")

    invoice_number: str | None = Field(default=None, max_length=100)
    invoice_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    supplier_name: str | None = Field(default=None, max_length=255)
    customer_name: str | None = Field(default=None, max_length=255)
    subtotal: Decimal | None = Field(default=None, max_digits=18, decimal_places=2)
    tax: Decimal | None = Field(default=None, max_digits=18, decimal_places=2)
    total: Decimal | None = Field(default=None, max_digits=18, decimal_places=2)
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    line_items: list[LineItemIn] | None = Field(default=None, max_length=1000)
    mark_reviewed: bool = False

    @field_validator("currency")
    @classmethod
    def _upper(cls, v: str | None) -> str | None:
        return v.upper() if v else v


class SearchHit(BaseModel):
    document_id: str
    document_filename: str
    invoice_id: str | None
    page_number: int | None
    kind: str
    score: float
    snippet: str


class SemanticResults(BaseModel):
    query: str
    embedding_backend: str
    hits: list[SearchHit]


class CrossVerifyRequest(BaseModel):
    left_document_id: str = Field(max_length=36)
    right_document_id: str = Field(max_length=36)


class CrossVerifyOut(ORM):
    id: str
    left_document_id: str
    right_document_id: str
    summary: dict
    results: list[dict]
    created_at: UtcDatetime


class ReprocessResponse(BaseModel):
    queued: list[str]


class Stats(BaseModel):
    documents: int
    by_status: dict[str, int]
    invoices: int
    invoices_needing_review: int
    total_amount_by_currency: dict[str, float]
    avg_processing_ms: float | None
    success_rate: float | None
    llm_enabled: bool
    llm_provider: str | None = None
    llm_model: str | None = None
    embedding_backend: str
