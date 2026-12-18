"""Rule-based extractor. Used when no LLM is configured and as a fallback when an LLM call fails.
It only returns values it can find next to a recognised label; everything else stays null."""

import re

from app.extraction.normalize import (
    clean_text,
    normalize_currency,
    parse_amount,
    parse_date,
    to_money,
)
from app.extraction.schema import ExtractedInvoice, ExtractedLineItem

INVOICE_NO_RE = re.compile(
    r"(?:invoice|inv|bill|receipt)\s*(?:no\.?|number|num\.?|#|id)\s*[:#.\-]?\s*"
    r"([A-Z0-9][A-Z0-9\-/_.]{1,40})",
    re.IGNORECASE,
)
INVOICE_NO_LOOSE_RE = re.compile(r"\b(?:invoice|inv)\s*[:#]\s*([A-Z0-9][A-Z0-9\-/_.]{1,40})", re.IGNORECASE)
DATE_LABEL_RE = re.compile(
    r"(?:invoice\s*date|date\s*of\s*issue|issue\s*date|bill\s*date|date)\s*[:\-]?\s*(.{6,30})",
    re.IGNORECASE,
)
DATE_TOKEN_RE = re.compile(
    r"\b(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|"
    r"\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})\b"
)
MONEY_RE = re.compile(r"\(?-?[$€£¥₹৳]?\s?\d[\d,]*(?:\.\d{1,2})?\)?")

SUBTOTAL_RE = re.compile(r"\bsub\s*-?\s*total\b", re.IGNORECASE)
TAX_RE = re.compile(r"\b(?:sales\s+tax|tax|vat|gst|hst)\b", re.IGNORECASE)
TAX_EXCLUDE_RE = re.compile(
    r"\b(?:tax\s*(?:id|no|number|invoice|reg)|vat\s*(?:id|no|number|reg)|excl|incl)", re.IGNORECASE
)
TOTAL_STRONG_RE = re.compile(
    r"\b(?:grand\s+total|total\s+due|amount\s+due|balance\s+due|total\s+amount|invoice\s+total|total\s+payable)\b",
    re.IGNORECASE,
)
TOTAL_RE = re.compile(r"\btotal\b", re.IGNORECASE)

SUPPLIER_LABEL_RE = re.compile(r"^\s*(?:from|supplier|vendor|seller|issued\s+by)\s*[:\-]\s*(.*)$", re.IGNORECASE)
CUSTOMER_LABEL_RE = re.compile(
    r"^\s*(?:bill(?:ed)?\s+to|sold\s+to|customer(?:\s+name)?|client|invoice\s+to)\s*[:\-]?\s*(.*)$",
    re.IGNORECASE,
)
_CUR = r"(?:[$€£₹৳]|[A-Z]{3}\s)?\s?"
LINE_ITEM_RE = re.compile(
    r"^(?P<desc>.*?[A-Za-z].*?)\s+(?P<qty>\d+(?:\.\d+)?)\s+"
    + _CUR
    + r"(?P<price>\d[\d,]*\.\d{2})\s+"
    + _CUR
    + r"(?P<amt>-?\d[\d,]*\.\d{2})\s*$"
)
SKIP_LINE_RE = re.compile(r"total|tax|vat|gst|balance|amount due|subtotal|discount|shipping", re.IGNORECASE)


def find_invoice_number(text: str) -> str | None:
    for regex in (INVOICE_NO_RE, INVOICE_NO_LOOSE_RE):
        for m in regex.finditer(text):
            candidate = m.group(1).strip(".-/_")
            if any(ch.isdigit() for ch in candidate):
                return candidate
    return None


def _amount_on(lines: list[str], i: int) -> str | None:
    """Last money-like token on line i, else on the next line."""
    for j in (i, i + 1):
        if j >= len(lines):
            break
        tokens = [t for t in MONEY_RE.findall(lines[j]) if re.search(r"\d", t)]
        # Ignore percentages such as "VAT 15%"
        tokens = [t for t in tokens if not re.search(re.escape(t.strip()) + r"\s*%", lines[j])]
        if tokens:
            return tokens[-1]
    return None


def _find_labeled_amount(lines: list[str], label: re.Pattern, exclude: list[re.Pattern]) -> str | None:
    found = None
    for i, line in enumerate(lines):
        if label.search(line) and not any(e.search(line) for e in exclude):
            value = _amount_on(lines, i)
            if value is not None:
                found = value  # keep the last match: summary blocks are usually at the bottom
    return found


def _value_after_label(lines: list[str], regex: re.Pattern) -> str | None:
    for i, line in enumerate(lines):
        m = regex.match(line)
        if m:
            value = clean_text(m.group(1))
            if value:
                return value
            if i + 1 < len(lines):
                return clean_text(lines[i + 1])
    return None


def extract_heuristic(text: str, pages: list[int] | None = None) -> ExtractedInvoice:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    inv = ExtractedInvoice(method="heuristic", source_pages=pages or [])
    uncertain: list[str] = []

    inv.invoice_number = find_invoice_number(text)

    raw_date = None
    for m in DATE_LABEL_RE.finditer(text):
        token = DATE_TOKEN_RE.search(m.group(1))
        if token:
            raw_date = token.group(1)
            break
    if raw_date is None:
        token = DATE_TOKEN_RE.search(text)
        if token:
            raw_date = token.group(1)
            uncertain.append("invoice_date")
    if raw_date:
        iso, ambiguous = parse_date(raw_date)
        inv.invoice_date = iso
        if ambiguous:
            uncertain.append("invoice_date")

    inv.subtotal = to_money(_find_labeled_amount(lines, SUBTOTAL_RE, []))
    inv.tax = to_money(_find_labeled_amount(lines, TAX_RE, [SUBTOTAL_RE, TAX_EXCLUDE_RE, TOTAL_STRONG_RE]))
    strong_total = _find_labeled_amount(lines, TOTAL_STRONG_RE, [SUBTOTAL_RE])
    total_raw = strong_total or _find_labeled_amount(lines, TOTAL_RE, [SUBTOTAL_RE, TAX_RE])
    inv.total = to_money(total_raw)

    inv.currency = normalize_currency(total_raw) if total_raw else None
    if inv.currency is None:
        m = re.search(r"\b(USD|EUR|GBP|BDT|INR|AUD|CAD|JPY|CHF|SGD|AED)\b", text)
        inv.currency = m.group(1) if m else normalize_currency(next((s for s in "$€£₹৳" if s in text), None))

    inv.supplier_name = _value_after_label(lines, SUPPLIER_LABEL_RE)
    if inv.supplier_name is None:
        for line in lines[:5]:
            if not re.search(r"invoice|receipt|bill|date|page|\d{3,}", line, re.IGNORECASE) and len(line) > 2:
                inv.supplier_name = clean_text(line)
                uncertain.append("supplier_name")
                break
    inv.customer_name = _value_after_label(lines, CUSTOMER_LABEL_RE)

    for line in lines:
        m = LINE_ITEM_RE.match(line)
        if m and not SKIP_LINE_RE.search(m.group("desc")):
            inv.line_items.append(
                ExtractedLineItem(
                    description=clean_text(m.group("desc")),
                    quantity=parse_amount(m.group("qty")),
                    unit_price=parse_amount(m.group("price")),
                    amount=to_money(m.group("amt")),
                )
            )

    inv.uncertain_fields = sorted(set(uncertain))
    inv.compute_confidence(0.6)
    return inv
