"""The extraction contract shared by every extractor (LLM, heuristic, spreadsheet)."""

from dataclasses import dataclass, field
from decimal import Decimal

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
MONEY_FIELDS = {"subtotal", "tax", "total"}


@dataclass
class ExtractedLineItem:
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None


@dataclass
class ExtractedInvoice:
    invoice_number: str | None = None
    invoice_date: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    currency: str | None = None
    line_items: list[ExtractedLineItem] = field(default_factory=list)
    uncertain_fields: list[str] = field(default_factory=list)
    field_confidence: dict[str, float] = field(default_factory=dict)
    method: str = "llm"
    notes: str | None = None
    source_pages: list[int] = field(default_factory=list)
    source_sheet: str | None = None

    def has_content(self) -> bool:
        """True when at least one identifying or monetary field was found."""
        return any(
            getattr(self, f) is not None for f in ("invoice_number", "total", "subtotal", "supplier_name")
        ) or bool(self.line_items)

    def compute_confidence(self, base: float) -> None:
        """Per-field confidence: `base` for found values, halved when flagged uncertain, 0 when missing."""
        conf = {}
        for f in HEADER_FIELDS:
            if getattr(self, f) is None:
                conf[f] = 0.0
            elif f in self.uncertain_fields:
                conf[f] = round(base * 0.5, 2)
            else:
                conf[f] = base
        self.field_confidence = conf


# JSON schema for structured model output. Every field is required but nullable, so the model must
# explicitly answer "not present" (null) rather than silently omitting or inventing a value.
def _nullable(t: str) -> dict:
    return {"anyOf": [{"type": t}, {"type": "null"}]}


LLM_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "invoices": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "invoice_number": _nullable("string"),
                    "invoice_date": _nullable("string"),
                    "supplier_name": _nullable("string"),
                    "customer_name": _nullable("string"),
                    "subtotal": _nullable("number"),
                    "tax": _nullable("number"),
                    "total": _nullable("number"),
                    "currency": _nullable("string"),
                    "line_items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "description": _nullable("string"),
                                "quantity": _nullable("number"),
                                "unit_price": _nullable("number"),
                                "amount": _nullable("number"),
                            },
                            "required": ["description", "quantity", "unit_price", "amount"],
                            "additionalProperties": False,
                        },
                    },
                    "uncertain_fields": {
                        "type": "array",
                        "items": {"type": "string", "enum": HEADER_FIELDS + ["line_items"]},
                    },
                    "notes": _nullable("string"),
                },
                "required": HEADER_FIELDS + ["line_items", "uncertain_fields", "notes"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["invoices"],
    "additionalProperties": False,
}
