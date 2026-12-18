from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security import require_api_key
from app.db.models import Correction, Document, DocumentStatus, Invoice, LineItem
from app.db.session import get_db
from app.extraction.normalize import parse_date
from app.schemas.api import InvoiceCorrection, InvoiceDetail, InvoiceList, InvoiceListItem
from app.search.service import InvoiceFilters, search_invoices
from app.validation.engine import find_duplicates, validate_invoice

router = APIRouter(prefix="/invoices", tags=["invoices"], dependencies=[Depends(require_api_key)])

HEADER_FIELDS = [
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
]


def _load(db: Session, invoice_id: str) -> Invoice:
    inv = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id)
        .options(selectinload(Invoice.line_items), selectinload(Invoice.issues), selectinload(Invoice.corrections))
    )
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return inv


def _str(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    return str(v)


@router.get("", response_model=InvoiceList)
def list_invoices(
    q: str | None = Query(default=None, max_length=200),
    supplier: str | None = Query(default=None, max_length=200),
    customer: str | None = Query(default=None, max_length=200),
    invoice_number: str | None = Query(default=None, max_length=100),
    currency: str | None = Query(default=None, pattern=r"^[A-Za-z]{3}$"),
    date_from: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    date_to: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    min_total: Decimal | None = Query(default=None),
    max_total: Decimal | None = Query(default=None),
    needs_review: bool | None = None,
    document_id: str | None = Query(default=None, max_length=36),
    file_type: str | None = Query(default=None, max_length=10),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Keyword search and structured filtering over extracted invoices."""
    filters = InvoiceFilters(
        q=q,
        supplier=supplier,
        customer=customer,
        invoice_number=invoice_number,
        currency=currency,
        date_from=date_from,
        date_to=date_to,
        min_total=min_total,
        max_total=max_total,
        needs_review=needs_review,
        document_id=document_id,
        file_type=file_type,
    )
    rows, total = search_invoices(db, filters, limit, offset)
    items = [
        InvoiceListItem(
            id=r.id,
            document_id=r.document_id,
            document_filename=r.document.original_filename,
            invoice_number=r.invoice_number,
            invoice_date=r.invoice_date,
            supplier_name=r.supplier_name,
            customer_name=r.customer_name,
            total=r.total,
            currency=r.currency,
            needs_review=r.needs_review,
            is_corrected=r.is_corrected,
            issue_count=len(r.issues),
            extraction_method=r.extraction_method,
        )
        for r in rows
    ]
    return InvoiceList(items=items, total=total)


@router.get("/{invoice_id}", response_model=InvoiceDetail)
def get_invoice(invoice_id: str, db: Session = Depends(get_db)):
    return InvoiceDetail.model_validate(_load(db, invoice_id))


@router.patch("/{invoice_id}", response_model=InvoiceDetail)
def correct_invoice(invoice_id: str, body: InvoiceCorrection, request: Request, db: Session = Depends(get_db)):
    """Apply manual corrections. Every changed field is recorded in the audit trail and the invoice is
    re-validated. `mark_reviewed` clears the review flag when no errors remain."""
    inv = _load(db, invoice_id)
    if inv.document.status in DocumentStatus.ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is being processed; try again when it finishes")
    actor = getattr(request.state, "principal", "unknown")
    sent = body.model_fields_set
    changed = False

    if "invoice_date" in sent and body.invoice_date is not None:
        iso, _ = parse_date(body.invoice_date)
        if iso is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invoice_date is not a valid date")

    for field in HEADER_FIELDS:
        if field not in sent:
            continue
        new = getattr(body, field)
        if isinstance(new, str):
            new = new.strip() or None
        old = getattr(inv, field)
        if _str(old) == _str(new):
            continue
        setattr(inv, field, new)
        inv.corrections.append(Correction(field=field, old_value=_str(old), new_value=_str(new), corrected_by=actor))
        uncertain = list(inv.uncertain_fields or [])
        if field in uncertain:
            uncertain.remove(field)
            inv.uncertain_fields = uncertain
        conf = dict(inv.field_confidence or {})
        conf[field] = 1.0 if new is not None else 0.0
        inv.field_confidence = conf
        changed = True

    if "line_items" in sent and body.line_items is not None:
        old_desc = f"{len(inv.line_items)} line item(s)"
        inv.line_items.clear()
        db.flush()
        for i, li in enumerate(body.line_items):
            inv.line_items.append(
                LineItem(
                    position=i,
                    description=li.description,
                    quantity=li.quantity,
                    unit_price=li.unit_price,
                    amount=li.amount,
                )
            )
        inv.corrections.append(
            Correction(
                field="line_items",
                old_value=old_desc,
                new_value=f"{len(body.line_items)} line item(s)",
                corrected_by=actor,
            )
        )
        uncertain = [f for f in (inv.uncertain_fields or []) if f != "line_items"]
        inv.uncertain_fields = uncertain
        changed = True

    if changed:
        inv.is_corrected = True
        db.flush()
        previous_duplicates = {d.id for d in find_duplicates(db, inv)}
        validate_invoice(db, inv)
        # Invoices that were (or now are) duplicates of this one need their flags refreshed too.
        affected = previous_duplicates | {d.id for d in find_duplicates(db, inv)}
        for other in db.scalars(select(Invoice).where(Invoice.id.in_(affected))):
            validate_invoice(db, other)
            _refresh_document_status(db, other.document)

    if body.mark_reviewed:
        if any(i.severity == "error" for i in inv.issues):
            db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Resolve all validation errors before marking the invoice as reviewed"
            )
        inv.needs_review = False
        inv.reviewed_at = datetime.now(UTC)
        inv.corrections.append(Correction(field="review", old_value=None, new_value="approved", corrected_by=actor))

    _refresh_document_status(db, inv.document)
    db.commit()
    return InvoiceDetail.model_validate(_load(db, invoice_id))


def _refresh_document_status(db: Session, doc: Document) -> None:
    if doc.status not in (DocumentStatus.COMPLETED, DocumentStatus.NEEDS_REVIEW):
        return
    db.flush()
    pending = any(i.needs_review for i in doc.invoices)
    doc.status = DocumentStatus.NEEDS_REVIEW if pending or not doc.invoices else DocumentStatus.COMPLETED
