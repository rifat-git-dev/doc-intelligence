"""End-to-end evaluation against the labelled dataset.

Every document goes through the real API (upload → background processing → result endpoint), so the
numbers include parsing, OCR, extraction, validation and indexing.

    cd backend
    python ../evaluation/run_eval.py                 # uses the extractor configured in the environment
    LLM_PROVIDER=heuristic python ../evaluation/run_eval.py --tag heuristic
"""

import argparse
import json
import os
import shutil
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))

FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"]
MONEY = {"subtotal", "tax", "total"}


def norm_text(v) -> str:
    return " ".join(str(v).casefold().split()) if v is not None else ""


def field_match(field: str, got, expected) -> bool:
    if expected is None:
        return got is None
    if got is None:
        return False
    if field in MONEY:
        return abs(float(got) - float(expected)) <= 0.01
    return norm_text(got) == norm_text(expected)


def match_invoices(got: list[dict], expected: list[dict]) -> list[tuple[dict | None, dict]]:
    """Pair each expected invoice with the extracted invoice that agrees on the most fields."""
    remaining = list(got)
    pairs = []
    for exp in expected:
        best, best_score = None, -1
        for g in remaining:
            score = sum(field_match(f, g.get(f), exp.get(f)) for f in FIELDS)
            if score > best_score:
                best, best_score = g, score
        if best is not None and best_score > 0:
            remaining.remove(best)
            pairs.append((best, exp))
        else:
            pairs.append((None, exp))
    return pairs


def pct(n: int, d: int) -> float | None:
    return round(100.0 * n / d, 1) if d else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(ROOT / "dataset"))
    ap.add_argument("--tag", default=None)
    ap.add_argument("--timeout", type=float, default=900)
    args = ap.parse_args()

    workdir = Path(tempfile.mkdtemp(prefix="docintel-eval-"))
    os.environ.setdefault("API_KEYS", "eval-key")
    os.environ["DATABASE_URL"] = f"sqlite:///{(workdir / 'eval.db').as_posix()}"
    os.environ["STORAGE_DIR"] = str(workdir / "uploads")
    os.environ.setdefault("QUEUE_BACKEND", "thread")
    os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "0")

    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.extraction.llm import active_model, active_provider, llm_available
    from app.main import app
    from app.search.embeddings import backend_name

    settings = get_settings()
    headers = {"X-API-Key": settings.api_key_set and next(iter(settings.api_key_set)) or ""}
    dataset = Path(args.dataset)
    labels = json.loads((dataset / "labels.json").read_text(encoding="utf-8"))
    extractor = "llm" if llm_available() else "heuristic"
    tag = args.tag or extractor

    per_doc = []
    with TestClient(app) as client:
        started = time.perf_counter()
        ids: dict[str, str] = {}
        rejected: dict[str, str] = {}
        for name in labels:
            path = dataset / "documents" / name
            with path.open("rb") as fh:
                r = client.post("/api/v1/documents", headers=headers, files=[("files", (name, fh))])
            body = r.json()
            if r.status_code == 202 and body["accepted"]:
                ids[name] = body["accepted"][0]["id"]
            else:
                detail = body.get("detail")
                rejected[name] = json.dumps(detail)[:200]

        pending = set(ids)
        deadline = time.time() + args.timeout
        while pending and time.time() < deadline:
            for name in list(pending):
                s = client.get(f"/api/v1/documents/{ids[name]}/status", headers=headers).json()
                if s["status"] not in ("queued", "processing"):
                    pending.discard(name)
            time.sleep(0.5)
        wall_seconds = time.perf_counter() - started

        for name, label in labels.items():
            rec = {"file": name, "type": label["type"], "expect": label["expect"]}
            if name in rejected:
                rec.update(status="rejected_at_upload", error=rejected[name], invoices=[], processing_ms=None)
                per_doc.append(rec)
                continue
            doc = client.get(f"/api/v1/documents/{ids[name]}", headers=headers).json()
            rec.update(
                status=doc["status"],
                error=doc["error_message"],
                processing_ms=doc["processing_ms"],
                pages=doc["page_count"],
                ocr_pages=doc["ocr_pages"],
                invoices=doc["invoices"],
            )
            per_doc.append(rec)

    # ---------- metrics ----------
    field_hits = defaultdict(int)
    field_total = defaultdict(int)
    by_type = defaultdict(lambda: {"hits": 0, "total": 0, "docs": 0, "ms": []})
    inv_expected = inv_found = inv_exact = 0
    li_expected = li_found = 0
    rule_expected = rule_hit = 0
    false_flags = clean_invoices = 0
    ok_docs = handled_failures = unexpected = 0
    errors = []

    for rec in per_doc:
        label = labels[rec["file"]]
        t = by_type[rec["type"]]
        t["docs"] += 1
        if rec.get("processing_ms"):
            t["ms"].append(rec["processing_ms"])
        status = rec["status"]
        if label["expect"] == "failure":
            if status in ("failed", "rejected_at_upload"):
                handled_failures += 1
            else:
                unexpected += 1
                errors.append(f"{rec['file']}: expected a clean failure, got {status}")
            continue
        if label["expect"] == "failure_or_review":
            if status in ("failed", "rejected_at_upload", "needs_review"):
                handled_failures += 1
            else:
                unexpected += 1
                errors.append(f"{rec['file']}: damaged file was neither rejected nor flagged ({status})")
            continue
        if status in ("completed", "needs_review"):
            ok_docs += 1
        else:
            unexpected += 1
            errors.append(f"{rec['file']}: {status} - {rec.get('error')}")

        for got, exp in match_invoices(rec["invoices"], label["invoices"]):
            inv_expected += 1
            li_expected += len(exp["line_items"])
            if got is None:
                for f in FIELDS:
                    field_total[f] += 1
                    t["total"] += 1
                continue
            inv_found += 1
            all_ok = True
            for f in FIELDS:
                hit = field_match(f, got.get(f), exp.get(f))
                field_total[f] += 1
                field_hits[f] += hit
                t["total"] += 1
                t["hits"] += hit
                all_ok &= hit
            inv_exact += all_ok
            got_amounts = sorted(round(li["amount"], 2) for li in got["line_items"] if li["amount"] is not None)
            for li in exp["line_items"]:
                if round(li["amount"], 2) in got_amounts:
                    got_amounts.remove(round(li["amount"], 2))
                    li_found += 1
            got_rules = {i["rule"] for i in got["issues"]}
            for rule in exp.get("expected_rules", []):
                rule_expected += 1
                rule_hit += rule in got_rules
            if not exp.get("expected_rules") and all_ok:
                clean_invoices += 1
                if any(i["severity"] == "error" for i in got["issues"]):
                    false_flags += 1

    all_ms = [r["processing_ms"] for r in per_doc if r.get("processing_ms")]
    total_hits = sum(field_hits.values())
    total_fields = sum(field_total.values())
    metrics = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "extractor": extractor,
        "llm_provider": active_provider() if extractor == "llm" else None,
        "llm_model": active_model() if extractor == "llm" else None,
        "embedding_backend": backend_name(),
        "documents": len(per_doc),
        "invoices_labelled": inv_expected,
        "field_accuracy_pct": pct(total_hits, total_fields),
        "field_accuracy_by_field_pct": {f: pct(field_hits[f], field_total[f]) for f in FIELDS},
        "invoice_detection_rate_pct": pct(inv_found, inv_expected),
        "invoice_exact_match_pct": pct(inv_exact, inv_expected),
        "line_item_recall_pct": pct(li_found, li_expected),
        "validation_rule_recall_pct": pct(rule_hit, rule_expected),
        "false_error_flags_on_correct_invoices": f"{false_flags}/{clean_invoices}",
        "document_success_rate_pct": pct(ok_docs, sum(1 for r in per_doc if labels[r["file"]]["expect"] == "success")),
        "failure_handling_pct": pct(
            handled_failures, sum(1 for r in per_doc if labels[r["file"]]["expect"] != "success")
        ),
        "unexpected_failure_rate_pct": pct(unexpected, len(per_doc)),
        "processing_ms": {
            "mean": round(statistics.mean(all_ms)) if all_ms else None,
            "median": round(statistics.median(all_ms)) if all_ms else None,
            "p95": round(sorted(all_ms)[max(0, int(len(all_ms) * 0.95) - 1)]) if all_ms else None,
            "max": max(all_ms) if all_ms else None,
        },
        "batch_wall_clock_seconds": round(wall_seconds, 1),
        "by_document_type": {
            k: {
                "documents": v["docs"],
                "field_accuracy_pct": pct(v["hits"], v["total"]),
                "median_processing_ms": round(statistics.median(v["ms"])) if v["ms"] else None,
            }
            for k, v in sorted(by_type.items())
        },
        "errors": errors,
    }

    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / f"metrics_{tag}.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (out_dir / f"per_document_{tag}.json").write_text(
        json.dumps(
            [{k: v for k, v in r.items() if k != "invoices"} | {"invoices_found": len(r["invoices"])} for r in per_doc],
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps(metrics, indent=2))
    shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
