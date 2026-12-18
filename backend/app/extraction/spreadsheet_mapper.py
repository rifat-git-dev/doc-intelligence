"""Map tabular rows to invoices when a sheet has recognisable invoice columns (no LLM needed)."""

import re

from app.extraction.normalize import (
    clean_text,
    normalize_currency,
    normalize_key,
    parse_amount,
    parse_date,
    to_money,
)
from app.extraction.schema import ExtractedInvoice, ExtractedLineItem
from app.processing.types import SheetTable

ALIASES: dict[str, list[str]] = {
    "invoice_number": [
        "invoice number",
        "invoice no",
        "invoice num",
        "invoice id",
        "invoice",
        "inv no",
        "inv number",
        "bill no",
        "bill number",
        "receipt no",
        "document no",
        "invoice ref",
    ],
    "invoice_date": ["invoice date", "date", "bill date", "issue date", "document date", "inv date"],
    "supplier_name": ["supplier", "supplier name", "vendor", "vendor name", "seller", "issuer", "from"],
    "customer_name": ["customer", "customer name", "client", "client name", "buyer", "bill to", "billed to"],
    "subtotal": ["subtotal", "sub total", "net amount", "net total", "amount before tax", "net"],
    "tax": ["tax", "vat", "gst", "tax amount", "vat amount", "sales tax", "total tax"],
    "total": [
        "total",
        "grand total",
        "total amount",
        "invoice total",
        "amount due",
        "gross amount",
        "total due",
        "gross total",
    ],
    "currency": ["currency", "ccy", "currency code"],
    "description": ["description", "item", "item description", "product", "service", "details", "particulars"],
    "quantity": ["quantity", "qty", "units"],
    "unit_price": ["unit price", "price", "rate", "unit cost", "price per unit"],
    "amount": ["amount", "line total", "line amount", "item total", "extended price"],
}


def _norm(col: str) -> str:
    return re.sub(r"[^0-9a-z]+", " ", str(col).casefold()).strip()


def map_columns(columns: list[str]) -> dict[str, str]:
    """Return {field: column}. Exact alias matches win over partial matches; each column is used once."""
    normalized = {c: _norm(c) for c in columns}
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for exact in (True, False):
        for field, aliases in ALIASES.items():
            if field in mapping:
                continue
            for alias in aliases:
                for col, n in normalized.items():
                    if col in used:
                        continue
                    if (exact and n == alias) or (not exact and len(alias) > 3 and alias in n):
                        mapping[field] = col
                        used.add(col)
                        break
                if field in mapping:
                    break
    return mapping


def invoices_from_table(table: SheetTable) -> list[ExtractedInvoice]:
    cols = map_columns(table.columns)
    has_header_fields = "invoice_number" in cols and ("total" in cols or "amount" in cols or "subtotal" in cols)
    if not has_header_fields:
        return []

    has_lines = "description" in cols and ("amount" in cols or "unit_price" in cols)
    groups: dict[str, list[tuple[int, dict]]] = {}
    order: list[str] = []
    for idx, row in enumerate(table.rows):
        number = clean_text(row.get(cols["invoice_number"]))
        if not number:
            continue
        key = normalize_key(number) or number
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append((idx, row))

    def get(row: dict, field: str):
        col = cols.get(field)
        return row.get(col) if col else None

    invoices = []
    for key in order:
        rows = groups[key]
        first = rows[0][1]
        uncertain = []
        iso, ambiguous = parse_date(get(first, "invoice_date"))
        if ambiguous:
            uncertain.append("invoice_date")
        inv = ExtractedInvoice(
            invoice_number=clean_text(get(first, "invoice_number")),
            invoice_date=iso,
            supplier_name=clean_text(get(first, "supplier_name")),
            customer_name=clean_text(get(first, "customer_name")),
            subtotal=to_money(get(first, "subtotal")),
            tax=to_money(get(first, "tax")),
            total=to_money(get(first, "total")),
            currency=normalize_currency(get(first, "currency")),
            method="spreadsheet",
            source_sheet=table.sheet_name,
            source_pages=[i + 2 for i, _ in rows],  # spreadsheet row numbers (header is row 1)
        )
        if has_lines:
            for _, row in rows:
                item = ExtractedLineItem(
                    description=clean_text(get(row, "description")),
                    quantity=parse_amount(get(row, "quantity")),
                    unit_price=parse_amount(get(row, "unit_price")),
                    amount=to_money(get(row, "amount")),
                )
                if any(v is not None for v in (item.description, item.quantity, item.unit_price, item.amount)):
                    inv.line_items.append(item)
        if inv.total is None and "total" not in cols and not has_lines and "amount" in cols:
            inv.total = to_money(get(first, "amount"))
        inv.uncertain_fields = uncertain
        inv.compute_confidence(0.99)
        invoices.append(inv)
    return invoices
