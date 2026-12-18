"""Runs validation rules against stored invoices, including database-backed duplicate detection."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import Invoice, ValidationIssue
from app.extraction.normalize import normalize_company, normalize_key
from app.validation.rules import InvoiceSnapshot, Issue, LineSnapshot, run_rules

REVIEW_SEVERITIES = {"error", "warning"}


def snapshot(invoice: Invoice) -> InvoiceSnapshot:
    return InvoiceSnapshot(
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        supplier_name=invoice.supplier_name,
        customer_name=invoice.customer_name,
        subtotal=invoice.subtotal,
        tax=invoice.tax,
        total=invoice.total,
        currency=invoice.currency,
        line_items=[LineSnapshot(li.description, li.quantity, li.unit_price, li.amount) for li in invoice.line_items],
        uncertain_fields=list(invoice.uncertain_fields or []),
        extraction_method=invoice.extraction_method,
    )


def refresh_keys(invoice: Invoice) -> None:
    invoice.invoice_number_norm = normalize_key(invoice.invoice_number)
    invoice.supplier_name_norm = normalize_company(invoice.supplier_name)


def find_duplicates(session: Session, invoice: Invoice) -> list[Invoice]:
    """Same normalised invoice number from the same supplier (or with no supplier on either side).

    Invoices inside the *same spreadsheet document* are skipped only when they are the same record.
    """
    if not invoice.invoice_number_norm:
        return []
    stmt = select(Invoice).where(
        Invoice.invoice_number_norm == invoice.invoice_number_norm,
        Invoice.id != invoice.id,
    )
    if invoice.supplier_name_norm:
        stmt = stmt.where(
            or_(Invoice.supplier_name_norm == invoice.supplier_name_norm, Invoice.supplier_name_norm.is_(None))
        )
    return list(session.scalars(stmt.limit(20)))


def duplicate_issues(session: Session, invoice: Invoice) -> list[Issue]:
    issues = []
    for dup in find_duplicates(session, invoice):
        same_doc = dup.document_id == invoice.document_id
        where = "elsewhere in this document" if same_doc else f"in document {dup.document.original_filename}"
        same_total = dup.total is not None and invoice.total is not None and dup.total == invoice.total
        issues.append(
            Issue(
                "duplicate_invoice",
                "error",
                f"Invoice {invoice.invoice_number} also appears {where}"
                + (" with the same total" if same_total else " with a different total"),
                "invoice_number",
            )
        )
    return issues


def validate_invoice(session: Session, invoice: Invoice) -> list[ValidationIssue]:
    refresh_keys(invoice)
    session.flush()
    issues = run_rules(snapshot(invoice)) + duplicate_issues(session, invoice)

    invoice.issues.clear()
    for issue in issues:
        invoice.issues.append(
            ValidationIssue(rule=issue.rule, field=issue.field, severity=issue.severity, message=issue.message)
        )
    invoice.needs_review = any(i.severity in REVIEW_SEVERITIES for i in issues)
    return invoice.issues
