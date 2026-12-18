from datetime import date
from decimal import Decimal as D

from app.validation.cross_verify import compare_field
from app.validation.rules import InvoiceSnapshot, LineSnapshot, run_rules


def snap(**over) -> InvoiceSnapshot:
    base = dict(
        invoice_number="INV-1",
        invoice_date="2025-03-14",
        supplier_name="Acme",
        customer_name="Bob",
        subtotal=D("170.00"),
        tax=D("17.00"),
        total=D("187.00"),
        currency="USD",
        line_items=[LineSnapshot("a", D("10"), D("12.50"), D("125.00")), LineSnapshot("b", D("5"), D("9"), D("45.00"))],
        uncertain_fields=[],
        extraction_method="llm",
    )
    base.update(over)
    return InvoiceSnapshot(**base)


def rules(inv):
    return {(i.rule, i.severity) for i in run_rules(inv)}


def test_consistent_invoice_has_no_issues():
    assert run_rules(snap()) == []


def test_missing_required_fields():
    issues = run_rules(snap(invoice_number=None, total=None, customer_name=None))
    fields = {(i.field, i.severity) for i in issues if i.rule == "missing_field"}
    assert ("invoice_number", "error") in fields and ("total", "error") in fields
    assert ("customer_name", "warning") in fields


def test_total_mismatch_detected():
    assert ("total_mismatch", "error") in rules(snap(total=D("200.00")))


def test_rounding_within_tolerance_is_accepted():
    assert run_rules(snap(total=D("187.01"))) == []


def test_line_items_mismatch_detected():
    assert ("line_items_mismatch", "error") in rules(snap(subtotal=D("160.00"), total=D("177.00")))


def test_line_amount_mismatch_warning():
    items = [LineSnapshot("a", D("10"), D("12.50"), D("130.00")), LineSnapshot("b", D("5"), D("9"), D("40.00"))]
    assert ("line_amount_mismatch", "warning") in rules(snap(line_items=items))


def test_negative_tax_and_zero_total():
    assert ("invalid_amount", "error") in rules(snap(tax=D("-5"), total=D("165.00")))
    assert ("invalid_amount", "warning") in rules(snap(subtotal=D("0"), tax=D("0"), total=D("0"), line_items=[]))


def test_future_and_invalid_dates():
    assert ("invalid_date", "warning") in rules(snap(invoice_date=date(2099, 1, 1).isoformat()))
    assert ("invalid_date", "error") in rules(snap(invoice_date="2025-02-30"))


def test_uncertain_fields_produce_review_warnings():
    assert ("low_confidence", "warning") in rules(snap(uncertain_fields=["total"]))


def test_cross_verify_field_comparison():
    assert compare_field("total", D("10.00"), D("10.00")) is None
    assert compare_field("total", D("10.00"), D("12.00"))["kind"] == "value_mismatch"
    assert compare_field("supplier_name", "Acme Ltd", "ACME Limited") is None  # legal suffixes ignored
    assert compare_field("supplier_name", "Acme Ltd", "Globex")["kind"] == "value_mismatch"
    assert compare_field("currency", "USD", None)["kind"] == "missing_on_one_side"
