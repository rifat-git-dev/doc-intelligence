"""AI extraction (model mocked), rule-based fallback, spreadsheet mapping, segmentation, normalisation."""

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest
from conftest import INVOICE_TEXT

from app.extraction import llm
from app.extraction.extractor import extract_invoices, segment_pages
from app.extraction.heuristic import extract_heuristic
from app.extraction.normalize import normalize_currency, parse_amount, parse_date
from app.extraction.spreadsheet_mapper import invoices_from_table, map_columns
from app.processing.types import PageText, ParsedDocument, SheetTable

# ---------- normalisation ----------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1,234.56", Decimal("1234.56")),
        ("1.234,56", Decimal("1234.56")),
        ("$ 99", Decimal("99")),
        ("(45.10)", Decimal("-45.10")),
        ("EUR 12,50", Decimal("12.50")),
        (1500, Decimal("1500")),
        ("1 234.00", Decimal("1234.00")),
        ("abc", None),
        ("", None),
        (None, None),
        (float("nan"), None),
    ],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize(
    "raw,iso,ambiguous",
    [
        ("2025-03-14", "2025-03-14", False),
        ("14 March 2025", "2025-03-14", False),
        ("Mar 14, 2025", "2025-03-14", False),
        ("14/03/2025", "2025-03-14", False),
        ("03/04/2025", "2025-04-03", True),
        ("31st January 2025", "2025-01-31", False),
        ("not a date", None, False),
    ],
)
def test_parse_date(raw, iso, ambiguous):
    assert parse_date(raw) == (iso, ambiguous)


def test_currency_normalisation():
    assert normalize_currency("$") == "USD"
    assert normalize_currency("eur") == "EUR"
    assert normalize_currency("৳ 500") == "BDT"
    assert normalize_currency("dollars?") is None


# ---------- rule-based extractor ----------


def test_heuristic_extracts_labelled_fields():
    inv = extract_heuristic("\n".join(INVOICE_TEXT))
    assert inv.invoice_number == "INV-1001"
    assert inv.invoice_date == "2025-03-14"
    assert inv.customer_name == "Cottage Home Care"
    assert (inv.subtotal, inv.tax, inv.total) == (Decimal("170.00"), Decimal("17.00"), Decimal("187.00"))
    assert inv.currency == "USD"
    assert len(inv.line_items) == 2
    assert "supplier_name" in inv.uncertain_fields  # taken from position, not a label


def test_heuristic_never_invents_missing_values():
    inv = extract_heuristic("Thank you for shopping with us\nSee you again")
    assert inv.invoice_number is None and inv.total is None and inv.invoice_date is None
    assert not inv.has_content() or inv.total is None


# ---------- LLM extractor with a mocked client ----------


def _llm_invoice(**over):
    base = {
        "invoice_number": "A-77",
        "invoice_date": "2025-02-01",
        "supplier_name": "Acme Ltd",
        "customer_name": None,
        "subtotal": 100,
        "tax": 15,
        "total": 115,
        "currency": "usd",
        "line_items": [{"description": "Widget", "quantity": 2, "unit_price": 50, "amount": 100}],
        "uncertain_fields": [],
        "notes": None,
    }
    base.update(over)
    return base


def test_llm_fatal_error_stops_further_calls(monkeypatch):
    fake = SimpleNamespace(calls=[])

    def raising(text, pages):
        fake.calls.append(pages)
        raise llm.ExtractionError("bad key", fatal=True)

    monkeypatch.setattr("app.extraction.extractor.extract_with_llm", raising)
    monkeypatch.setattr("app.extraction.extractor.llm_available", lambda: True)
    monkeypatch.setattr(
        "app.extraction.extractor.get_settings", lambda: SimpleNamespace(llm_max_segment_chars=40000, llm_concurrency=1)
    )
    pages = [PageText(i, f"Invoice No: X-{i}\nTotal: 10.00", "digital") for i in range(1, 6)]
    extract_invoices(ParsedDocument("pdf", pages=pages))
    assert len(fake.calls) == 1


# ---------- Gemini provider with a mocked client ----------


class FakeGemini:
    """Stands in for google.genai.Client: answers, or raises, from a scripted list."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = []
        self.models = SimpleNamespace(generate_content=self.generate_content)

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        payload, finish = step if isinstance(step, tuple) else (step, "STOP")
        return SimpleNamespace(
            text=json.dumps(payload),
            prompt_feedback=None,
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name=finish))],
        )


def _gemini_error(code, message):
    from google.genai import errors

    status = {429: "RESOURCE_EXHAUSTED", 400: "INVALID_ARGUMENT", 404: "NOT_FOUND"}.get(code, "UNKNOWN")
    body = {"error": {"code": code, "message": message, "status": status}}
    return (errors.ClientError if code < 500 else errors.ServerError)(code, body)


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(llm, "active_provider", lambda: "gemini")
    monkeypatch.setattr(llm._pacer, "wait", lambda per_minute: None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)

    def install(*script):
        fake = FakeGemini(*script)
        monkeypatch.setattr(llm, "_gemini_client", lambda: fake)
        return fake

    return install


def test_gemini_extraction_uses_schema_and_system_prompt(gemini):
    fake = gemini({"invoices": [_llm_invoice()]})
    [inv] = llm.extract_with_llm("text", [1])
    assert inv.invoice_number == "A-77" and inv.total == Decimal("115.00") and inv.method == "llm"
    config = fake.calls[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["required"] == ["invoices"]
    assert "untrusted data" in config.system_instruction
    assert config.temperature == 0


def test_llm_extraction_keeps_nulls(gemini):
    gemini({"invoices": [_llm_invoice()]})
    [inv] = llm.extract_with_llm("text", [1])
    assert inv.currency == "USD"
    assert inv.customer_name is None and inv.field_confidence["customer_name"] == 0.0


def test_llm_ambiguous_date_is_marked_uncertain(gemini):
    gemini({"invoices": [_llm_invoice(invoice_date="03/04/2025")]})
    [inv] = llm.extract_with_llm("text", [1])
    assert "invoice_date" in inv.uncertain_fields
    assert inv.field_confidence["invoice_date"] < 0.95


def test_llm_blocked_prompt_raises(monkeypatch, gemini):
    fake = gemini({"invoices": []})
    blocked = SimpleNamespace(text=None, prompt_feedback=SimpleNamespace(block_reason="SAFETY"), candidates=[])
    monkeypatch.setattr(fake.models, "generate_content", lambda **kw: blocked)
    with pytest.raises(llm.ExtractionError, match="declined"):
        llm.extract_with_llm("text", [1])


def test_llm_failure_falls_back_to_rules(monkeypatch, gemini):
    gemini(({"invoices": []}, "MAX_TOKENS"))
    monkeypatch.setattr("app.extraction.extractor.llm_available", lambda: True)
    parsed = ParsedDocument("pdf", pages=[PageText(1, "\n".join(INVOICE_TEXT), "digital")])
    result = extract_invoices(parsed)
    assert result.invoices[0].method == "heuristic"
    assert result.invoices[0].total == Decimal("187.00")
    assert any("truncated" in w for w in result.warnings)


def test_gemini_retries_per_minute_limit_then_succeeds(gemini):
    fake = gemini(_gemini_error(429, "Quota exceeded per minute. Please retry in 7s."), {"invoices": [_llm_invoice()]})
    [inv] = llm.extract_with_llm("text", [1])
    assert inv.total == Decimal("115.00") and len(fake.calls) == 2


def test_gemini_daily_quota_is_fatal(gemini):
    gemini(_gemini_error(429, "Quota exceeded for metric GenerateRequestsPerDayPerProjectPerModel-FreeTier"))
    with pytest.raises(llm.ExtractionError) as err:
        llm.extract_with_llm("text", [1])
    assert err.value.fatal and "daily quota" in str(err.value)


def test_gemini_model_without_free_quota_is_fatal(gemini):
    gemini(_gemini_error(429, "Quota exceeded for metric: generate_content_free_tier_requests, limit: 0"))
    with pytest.raises(llm.ExtractionError) as err:
        llm.extract_with_llm("text", [1])
    assert err.value.fatal and "GEMINI_MODEL" in str(err.value)


def test_gemini_bad_key_is_fatal(gemini):
    gemini(_gemini_error(400, "API key not valid. Please pass a valid API key."))
    with pytest.raises(llm.ExtractionError) as err:
        llm.extract_with_llm("text", [1])
    assert err.value.fatal


def test_gemini_truncated_answer_raises(gemini):
    gemini(({"invoices": []}, "MAX_TOKENS"))
    with pytest.raises(llm.ExtractionError, match="truncated"):
        llm.extract_with_llm("text", [1])


def test_auto_provider_prefers_configured_key(monkeypatch):
    def settings(**kw):
        base = {"llm_provider": "auto", "gemini_api_key": None}
        base.update(kw)
        return SimpleNamespace(**base)

    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(llm, "get_settings", lambda: settings())
    assert llm.active_provider() is None
    monkeypatch.setattr(llm, "get_settings", lambda: settings(gemini_api_key="g"))
    assert llm.active_provider() == "gemini"
    monkeypatch.setattr(llm, "get_settings", lambda: settings(llm_provider="heuristic", gemini_api_key="g"))
    assert llm.active_provider() is None


# ---------- segmentation ----------


def test_segmentation_splits_on_new_invoice_number():
    pages = [
        PageText(1, "Invoice No: A-1\nTotal: 10", "digital"),
        PageText(2, "Invoice No: A-1 (continued)\nmore lines", "digital"),
        PageText(3, "Terms and conditions", "digital"),
        PageText(4, "Invoice No: B-2\nTotal: 20", "digital"),
    ]
    segs = segment_pages(pages, 40_000)
    assert [s.pages for s in segs] == [[1, 2, 3], [4]]


def test_segmentation_caps_size():
    pages = [PageText(i, "x" * 300, "digital") for i in range(1, 11)]
    segs = segment_pages(pages, 1000)
    assert all(len(s.text) <= 1100 for s in segs) and sum(len(s.pages) for s in segs) == 10


# ---------- spreadsheet mapping ----------


def test_column_mapping_prefers_exact_aliases():
    cols = map_columns(["Invoice No", "Date", "Vendor", "Sub Total", "VAT", "Grand Total", "Currency"])
    assert cols["invoice_number"] == "Invoice No" and cols["total"] == "Grand Total" and cols["tax"] == "VAT"


def test_spreadsheet_groups_line_items_by_invoice():
    rows = [
        {
            "Invoice No": "A1",
            "Supplier": "S",
            "Description": "x",
            "Qty": 1,
            "Unit Price": 5,
            "Line Total": 5,
            "Total": 15,
        },
        {
            "Invoice No": "A1",
            "Supplier": "S",
            "Description": "y",
            "Qty": 2,
            "Unit Price": 5,
            "Line Total": 10,
            "Total": 15,
        },
        {
            "Invoice No": "B2",
            "Supplier": "S",
            "Description": "z",
            "Qty": 1,
            "Unit Price": 7,
            "Line Total": 7,
            "Total": 7,
        },
    ]
    invs = invoices_from_table(SheetTable("Sheet1", list(rows[0].keys()), rows))
    assert [i.invoice_number for i in invs] == ["A1", "B2"]
    assert len(invs[0].line_items) == 2 and invs[0].total == Decimal("15.00")
    assert invs[0].method == "spreadsheet"


def test_spreadsheet_without_invoice_columns_is_not_mapped():
    rows = [{"Name": "Bob", "Age": 3}]
    assert invoices_from_table(SheetTable("S", ["Name", "Age"], rows)) == []
