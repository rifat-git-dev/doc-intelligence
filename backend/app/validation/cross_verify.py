"""Cross-verification between two documents (PDF↔PDF, PDF↔Excel): match invoices by number, compare fields."""

from decimal import Decimal
from difflib import SequenceMatcher

from app.config import get_settings
from app.db.models import Invoice
from app.extraction.normalize import normalize_company, normalize_key

COMPARED_FIELDS = ["invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"]


def _amount_equal(a: Decimal, b: Decimal) -> bool:
    s = get_settings()
    tol = max(Decimal(str(s.amount_abs_tolerance)), max(abs(a), abs(b)) * Decimal(str(s.amount_rel_tolerance)))
    return abs(a - b) <= tol


def _name_similarity(a: str, b: str) -> float:
    na, nb = normalize_company(a) or "", normalize_company(b) or ""
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def compare_field(field: str, left, right) -> dict | None:
    """Return a mismatch dict, or None when the values agree (or one side is missing)."""
    if left is None or right is None:
        if left is None and right is None:
            return None
        return {"field": field, "left": _s(left), "right": _s(right), "kind": "missing_on_one_side"}
    if field in {"subtotal", "tax", "total"}:
        if not _amount_equal(Decimal(left), Decimal(right)):
            return {
                "field": field,
                "left": _s(left),
                "right": _s(right),
                "kind": "value_mismatch",
                "difference": _s(Decimal(left) - Decimal(right)),
            }
        return None
    if field in {"supplier_name", "customer_name"}:
        sim = _name_similarity(left, right)
        if sim < 0.85:
            return {"field": field, "left": left, "right": right, "kind": "value_mismatch", "similarity": round(sim, 2)}
        return None
    if str(left).strip().casefold() != str(right).strip().casefold():
        return {"field": field, "left": _s(left), "right": _s(right), "kind": "value_mismatch"}
    return None


def _s(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    return str(v)


def cross_verify(left: list[Invoice], right: list[Invoice]) -> tuple[dict, list[dict]]:
    left_by = {normalize_key(i.invoice_number): i for i in left if normalize_key(i.invoice_number)}
    right_by = {normalize_key(i.invoice_number): i for i in right if normalize_key(i.invoice_number)}

    results = []
    for key in sorted(set(left_by) | set(right_by)):
        li, ri = left_by.get(key), right_by.get(key)
        if li is None or ri is None:
            present = li or ri
            results.append(
                {
                    "invoice_number": present.invoice_number,
                    "status": "missing_in_left" if li is None else "missing_in_right",
                    "left_invoice_id": li.id if li else None,
                    "right_invoice_id": ri.id if ri else None,
                    "mismatches": [],
                }
            )
            continue
        mismatches = [m for f in COMPARED_FIELDS if (m := compare_field(f, getattr(li, f), getattr(ri, f)))]
        hard = [m for m in mismatches if m["kind"] == "value_mismatch"]
        results.append(
            {
                "invoice_number": li.invoice_number,
                "status": "mismatch" if hard else ("partial" if mismatches else "match"),
                "left_invoice_id": li.id,
                "right_invoice_id": ri.id,
                "mismatches": mismatches,
            }
        )

    summary = {
        "left_invoices": len(left),
        "right_invoices": len(right),
        "matched": sum(1 for r in results if r["status"] == "match"),
        "partial": sum(1 for r in results if r["status"] == "partial"),
        "mismatched": sum(1 for r in results if r["status"] == "mismatch"),
        "missing_in_left": sum(1 for r in results if r["status"] == "missing_in_left"),
        "missing_in_right": sum(1 for r in results if r["status"] == "missing_in_right"),
        "unkeyed_left": sum(1 for i in left if not normalize_key(i.invoice_number)),
        "unkeyed_right": sum(1 for i in right if not normalize_key(i.invoice_number)),
    }
    return summary, results
