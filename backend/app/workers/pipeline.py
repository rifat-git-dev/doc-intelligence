"""The document processing pipeline: parse → extract → validate → index. Runs in a background worker."""

import logging
import time
from datetime import UTC, datetime

from sqlalchemy import delete, select, update

from app.core.storage import read_file
from app.db.models import (
    Chunk,
    Document,
    DocumentPage,
    DocumentStatus,
    Invoice,
    LineItem,
    ProcessingEvent,
)
from app.db.session import session_scope
from app.extraction.extractor import extract_invoices
from app.extraction.schema import ExtractedInvoice
from app.processing.router import parse_document
from app.processing.types import ProcessingError
from app.search.embeddings import chunk_text, embed
from app.validation.engine import find_duplicates, validate_invoice

logger = logging.getLogger(__name__)

# Progress budget per stage (percent of the bar)
STAGES = {"parsing": (5, 55), "extracting": (55, 85), "validating": (85, 90), "indexing": (90, 99)}


class _Progress:
    """Writes progress to the database at most every 0.75 s to avoid write amplification on big files."""

    def __init__(self, document_id: str):
        self.document_id = document_id
        self._last = 0.0

    def set(self, stage: str, done: int = 0, total: int = 1, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last < 0.75:
            return
        self._last = now
        lo, hi = STAGES[stage]
        pct = lo + int((hi - lo) * (done / max(total, 1)))
        with session_scope() as s:
            doc = s.get(Document, self.document_id)
            if doc:
                doc.stage = stage
                doc.progress = min(pct, 99)

    def callback(self, stage: str):
        return lambda done, total: self.set(stage, done, total)


def _event(document_id: str, attempt: int, step: str, status: str, started: float | None = None, message=None):
    with session_scope() as s:
        s.add(
            ProcessingEvent(
                document_id=document_id,
                attempt=attempt,
                step=step,
                status=status,
                duration_ms=int((time.perf_counter() - started) * 1000) if started else None,
                message=(message[:2000] if message else None),
            )
        )


def _invoice_row(doc_id: str, position: int, e: ExtractedInvoice) -> Invoice:
    inv = Invoice(
        document_id=doc_id,
        position=position,
        source_pages=e.source_pages,
        source_sheet=e.source_sheet,
        invoice_number=e.invoice_number[:100] if e.invoice_number else None,
        invoice_date=e.invoice_date,
        supplier_name=e.supplier_name[:255] if e.supplier_name else None,
        customer_name=e.customer_name[:255] if e.customer_name else None,
        subtotal=e.subtotal,
        tax=e.tax,
        total=e.total,
        currency=e.currency,
        field_confidence=e.field_confidence,
        uncertain_fields=e.uncertain_fields,
        extraction_method=e.method,
        extraction_notes=e.notes,
    )
    for i, li in enumerate(e.line_items):
        inv.line_items.append(
            LineItem(
                position=i, description=li.description, quantity=li.quantity, unit_price=li.unit_price, amount=li.amount
            )
        )
    return inv


def _invoice_summary(inv: Invoice) -> str:
    parts = [
        f"Invoice {inv.invoice_number or '(no number)'}",
        f"from {inv.supplier_name}" if inv.supplier_name else "",
        f"to {inv.customer_name}" if inv.customer_name else "",
        f"dated {inv.invoice_date}" if inv.invoice_date else "",
        f"total {inv.total} {inv.currency or ''}".strip() if inv.total is not None else "",
    ]
    items = "; ".join(li.description for li in inv.line_items[:15] if li.description)
    return " ".join(p for p in parts if p) + (f". Items: {items}" if items else "")


_METHOD_LABEL = {"llm": "AI model", "heuristic": "rule-based", "spreadsheet": "spreadsheet columns"}


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _claim(document_id: str, allow_resume: bool) -> bool:
    """Atomically move a queued document to processing, so two workers never run the same job.

    A job redelivered after a worker crash finds the document still marked as processing; `allow_resume`
    lets that delivery take it over.
    """
    allowed = [DocumentStatus.QUEUED, DocumentStatus.PROCESSING] if allow_resume else [DocumentStatus.QUEUED]
    with session_scope() as s:
        result = s.execute(
            update(Document)
            .where(Document.id == document_id, Document.status.in_(allowed))
            .values(status=DocumentStatus.PROCESSING)
        )
        return result.rowcount == 1


def process_document(document_id: str, allow_resume: bool = False) -> None:
    """Process one document end to end. Safe to re-run: previous results are replaced."""
    started_all = time.perf_counter()
    if not _claim(document_id, allow_resume):
        logger.info("Skipping %s: deleted, already processing or not queued", document_id)
        return
    with session_scope() as s:
        doc = s.get(Document, document_id)
        if doc is None:
            return
        doc.stage = "parsing"
        doc.progress = 2
        doc.error_message = None
        doc.warnings = []
        doc.attempts = (doc.attempts or 0) + 1
        attempt = doc.attempts
        stored, file_type = doc.stored_filename, doc.file_type
        # Idempotency: clear results of earlier attempts
        s.execute(delete(Chunk).where(Chunk.document_id == document_id))
        s.execute(delete(DocumentPage).where(DocumentPage.document_id == document_id))
        for inv in list(doc.invoices):
            s.delete(inv)

    progress = _Progress(document_id)
    step = "parse"
    warnings: list[str] = []
    try:
        # 1. Parse
        t = time.perf_counter()
        _event(document_id, attempt, step, "started")
        parsed = parse_document(read_file(stored), file_type, progress.callback("parsing"))
        warnings.extend(parsed.warnings)
        with session_scope() as s:
            doc = s.get(Document, document_id)
            for p in parsed.pages:
                s.add(
                    DocumentPage(
                        document_id=document_id,
                        page_number=p.page_number,
                        sheet_name=p.sheet_name,
                        text=p.text,
                        method=p.method,
                        ocr_confidence=p.confidence,
                    )
                )
            doc.page_count = parsed.page_count if file_type not in {"xlsx", "xls", "csv"} else None
            doc.sheet_count = len(parsed.tables) if parsed.tables else None
            doc.ocr_pages = parsed.ocr_page_count
        _event(
            document_id,
            attempt,
            step,
            "succeeded",
            t,
            f"{_plural(parsed.page_count, 'sheet' if file_type in ('xlsx', 'xls', 'csv') else 'page')}"
            + (f", {parsed.ocr_page_count} read with OCR" if parsed.ocr_page_count else ""),
        )

        # 2. Extract
        step = "extract"
        progress.set("extracting", force=True)
        t = time.perf_counter()
        _event(document_id, attempt, step, "started")
        extraction = extract_invoices(parsed, progress.callback("extracting"))
        warnings.extend(extraction.warnings)
        _event(
            document_id,
            attempt,
            step,
            "succeeded",
            t,
            f"{_plural(len(extraction.invoices), 'invoice')} found"
            f" ({_METHOD_LABEL.get(extraction.method, extraction.method)})",
        )

        # 3. Validate
        step = "validate"
        progress.set("validating", force=True)
        t = time.perf_counter()
        _event(document_id, attempt, step, "started")
        with session_scope() as s:
            rows = [_invoice_row(document_id, i, e) for i, e in enumerate(extraction.invoices)]
            s.add_all(rows)
            s.flush()
            related: set[str] = set()
            for inv in rows:
                validate_invoice(s, inv)
                related.update(d.id for d in find_duplicates(s, inv) if d.document_id != document_id)
            # Re-validate invoices in other documents that are duplicates of these, so both sides get flagged.
            for other in s.scalars(select(Invoice).where(Invoice.id.in_(related))):
                validate_invoice(s, other)
                if other.needs_review and other.document.status == DocumentStatus.COMPLETED:
                    other.document.status = DocumentStatus.NEEDS_REVIEW
            flagged = sum(1 for r in rows if r.needs_review)
        _event(
            document_id,
            attempt,
            step,
            "succeeded",
            t,
            (
                f"{_plural(flagged, 'invoice')} {'needs' if flagged == 1 else 'need'} review"
                if flagged
                else "All checks passed"
            ),
        )

        # 4. Index for semantic search
        step = "index"
        progress.set("indexing", force=True)
        t = time.perf_counter()
        _event(document_id, attempt, step, "started")
        with session_scope() as s:
            pages = s.scalars(select(DocumentPage).where(DocumentPage.document_id == document_id)).all()
            invoices = s.scalars(select(Invoice).where(Invoice.document_id == document_id)).all()
            items: list[tuple[int | None, str | None, str, str]] = []
            for p in pages:
                for c in chunk_text(p.text):
                    items.append((p.page_number, None, "page", c))
            for inv in invoices:
                items.append((None, inv.id, "invoice", _invoice_summary(inv)))
            for start in range(0, len(items), 256):
                batch = items[start : start + 256]
                vectors = embed([b[3] for b in batch])
                for (page_no, inv_id, kind, text), vec in zip(batch, vectors, strict=True):
                    s.add(
                        Chunk(
                            document_id=document_id,
                            invoice_id=inv_id,
                            page_number=page_no,
                            kind=kind,
                            text=text,
                            embedding=vec,
                        )
                    )
                progress.set("indexing", start + len(batch), len(items))
        _event(document_id, attempt, step, "succeeded", t, f"{_plural(len(items), 'search chunk')} indexed")

        with session_scope() as s:
            doc = s.get(Document, document_id)
            needs_review = parsed.degraded or not extraction.invoices or any(inv.needs_review for inv in doc.invoices)
            doc.status = DocumentStatus.NEEDS_REVIEW if needs_review else DocumentStatus.COMPLETED
            doc.stage = "done"
            doc.progress = 100
            doc.warnings = warnings
            doc.completed_at = datetime.now(UTC)
            doc.processing_ms = int((time.perf_counter() - started_all) * 1000)
    except Exception as exc:
        user_message = str(exc) if isinstance(exc, ProcessingError) else "Unexpected processing error"
        if not isinstance(exc, ProcessingError):
            logger.exception("Processing failed for document %s at step %s", document_id, step)
        _event(document_id, attempt, step, "failed", None, f"{type(exc).__name__}: {exc}")
        with session_scope() as s:
            doc = s.get(Document, document_id)
            if doc:
                doc.status = DocumentStatus.FAILED
                doc.stage = step
                doc.error_message = user_message
                doc.warnings = warnings
                doc.processing_ms = int((time.perf_counter() - started_all) * 1000)
