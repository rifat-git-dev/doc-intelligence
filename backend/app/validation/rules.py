"""Pure validation rules. Each rule takes an invoice snapshot and returns zero or more issues."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.config import get_settings


@dataclass
class Issue:
    rule: str
    severity: str  # error | warning | info
    message: str
    field: str | None = None


@dataclass
class LineSnapshot:
    description: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    amount: Decimal | None


@dataclass
class InvoiceSnapshot:
    invoice_number: str | None
    invoice_date: str | None
    supplier_name: str | None
    customer_name: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    currency: str | None
    line_items: list[LineSnapshot]
    uncertain_fields: list[str]
    extraction_method: str


REQUIRED_ERROR = ["invoice_number", "invoice_date", "supplier_name", "total"]
REQUIRED_WARNING = ["customer_name", "currency"]
LABELS = {
    "invoice_number": "Invoice number",
    "invoice_date": "Invoice date",
    "supplier_name": "Supplier name",
    "customer_name": "Customer name",
    "subtotal": "Subtotal",
    "tax": "Tax",
    "total": "Total",
    "currency": "Currency",
    "line_items": "Line items",
}


def _tolerance(reference: Decimal) -> Decimal:
    s = get_settings()
    return max(Decimal(str(s.amount_abs_tolerance)), abs(reference) * Decimal(str(s.amount_rel_tolerance)))


def _fmt(v: Decimal) -> str:
    return f"{v:,.2f}"


def check_missing(inv: InvoiceSnapshot) -> list[Issue]:
    issues = []
    for f in REQUIRED_ERROR:
        if getattr(inv, f) in (None, ""):
            issues.append(Issue("missing_field", "error", f"{LABELS[f]} is missing", f))
    for f in REQUIRED_WARNING:
        if getattr(inv, f) in (None, ""):
            issues.append(Issue("missing_field", "warning", f"{LABELS[f]} is missing", f))
    if inv.subtotal is None and inv.tax is None and not inv.line_items:
        issues.append(
            Issue(
                "missing_field", "warning", "No subtotal, tax or line items found; total cannot be verified", "subtotal"
            )
        )
    return issues


def check_numeric(inv: InvoiceSnapshot) -> list[Issue]:
    issues = []
    for f in ("subtotal", "tax", "total"):
        v = getattr(inv, f)
        if v is None:
            continue
        if abs(v) >= Decimal("1e13"):
            issues.append(Issue("invalid_amount", "error", f"{LABELS[f]} value {v} is implausibly large", f))
    if inv.total is not None and inv.total == 0:
        issues.append(Issue("invalid_amount", "warning", "Total is zero", "total"))
    if inv.total is not None and inv.total < 0:
        issues.append(Issue("invalid_amount", "warning", "Total is negative (credit note or refund?)", "total"))
    if inv.tax is not None and inv.tax < 0 and (inv.total is None or inv.total >= 0):
        issues.append(Issue("invalid_amount", "error", "Tax is negative on a non-credit invoice", "tax"))
    if inv.tax is not None and inv.subtotal is not None and inv.subtotal > 0 and inv.tax > inv.subtotal:
        issues.append(Issue("invalid_amount", "warning", "Tax is larger than the subtotal", "tax"))
    if inv.subtotal is not None and inv.subtotal > 0 and inv.tax is not None and inv.tax > 0:
        rate = inv.tax / inv.subtotal * 100
        if rate > 50:
            issues.append(Issue("invalid_amount", "warning", f"Tax rate of {rate:.1f}% is unusually high", "tax"))
    for i, li in enumerate(inv.line_items, start=1):
        if li.quantity is not None and li.quantity < 0 and (li.amount is None or li.amount >= 0):
            issues.append(Issue("invalid_amount", "warning", f"Line {i}: negative quantity", "line_items"))
    return issues


def check_date(inv: InvoiceSnapshot, today: date | None = None) -> list[Issue]:
    if not inv.invoice_date:
        return []
    today = today or date.today()
    try:
        d = date.fromisoformat(inv.invoice_date)
    except ValueError:
        return [
            Issue("invalid_date", "error", f"Invoice date '{inv.invoice_date}' is not a valid date", "invoice_date")
        ]
    if d > today + timedelta(days=1):
        return [Issue("invalid_date", "warning", f"Invoice date {d.isoformat()} is in the future", "invoice_date")]
    if d.year < 2000:
        return [Issue("invalid_date", "warning", f"Invoice date {d.isoformat()} is unusually old", "invoice_date")]
    return []


def check_consistency(inv: InvoiceSnapshot) -> list[Issue]:
    issues = []
    # subtotal + tax = total
    if inv.subtotal is not None and inv.total is not None:
        expected = inv.subtotal + (inv.tax or Decimal("0"))
        diff = inv.total - expected
        if abs(diff) > _tolerance(inv.total):
            label = "Subtotal + tax" if inv.tax is not None else "Subtotal"
            issues.append(
                Issue(
                    "total_mismatch",
                    "error",
                    f"{label} = {_fmt(expected)} but total is {_fmt(inv.total)} (difference {_fmt(diff)})",
                    "total",
                )
            )

    # line items sum = subtotal (or total when there is no subtotal and no tax)
    amounts = [li.amount for li in inv.line_items if li.amount is not None]
    if amounts and len(amounts) == len(inv.line_items):
        line_sum = sum(amounts, Decimal("0"))
        target_field, target = None, None
        if inv.subtotal is not None:
            target_field, target = "subtotal", inv.subtotal
        elif inv.total is not None and not inv.tax:
            target_field, target = "total", inv.total
        if target is not None and abs(line_sum - target) > _tolerance(target):
            issues.append(
                Issue(
                    "line_items_mismatch",
                    "error",
                    f"Line items add up to {_fmt(line_sum)} but {target_field} is {_fmt(target)}",
                    target_field,
                )
            )
    elif amounts:
        issues.append(Issue("line_items_incomplete", "warning", "Some line items have no amount", "line_items"))

    # quantity × unit price = line amount
    for i, li in enumerate(inv.line_items, start=1):
        if li.quantity is not None and li.unit_price is not None and li.amount is not None:
            expected = (li.quantity * li.unit_price).quantize(Decimal("0.01"))
            if abs(expected - li.amount) > _tolerance(li.amount):
                issues.append(
                    Issue(
                        "line_amount_mismatch",
                        "warning",
                        f"Line {i}: {li.quantity} × {li.unit_price} = {_fmt(expected)} but amount is {_fmt(li.amount)}",
                        "line_items",
                    )
                )
    return issues


def check_confidence(inv: InvoiceSnapshot) -> list[Issue]:
    issues = [
        Issue("low_confidence", "warning", f"{LABELS.get(f, f)} was read with low confidence", f)
        for f in inv.uncertain_fields
    ]
    if inv.extraction_method == "heuristic":
        issues.append(
            Issue("low_confidence", "info", "Values were extracted with rule-based fallback, not the AI model", None)
        )
    return issues


ALL_RULES = [check_missing, check_numeric, check_date, check_consistency, check_confidence]


def run_rules(inv: InvoiceSnapshot) -> list[Issue]:
    issues: list[Issue] = []
    for rule in ALL_RULES:
        issues.extend(rule(inv))
    return issues
