"""API end to end: upload → background processing → results, corrections, search, reprocessing, security."""

import io

import pandas as pd
from conftest import AUTH, INVOICE_TEXT, make_invoice_image, make_pdf, upload, wait_for


def test_health_is_public(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_requires_api_key(client):
    assert client.get("/api/v1/documents").status_code == 401
    assert client.get("/api/v1/documents", headers={"X-API-Key": "wrong"}).status_code == 401


def test_security_headers(client):
    r = client.get("/api/v1/stats", headers=AUTH)
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-ID" in r.headers


def test_upload_process_and_result(client):
    r = upload(client, "invoice.pdf", make_pdf([INVOICE_TEXT]))
    assert r.status_code == 202
    doc_id = r.json()["accepted"][0]["id"]
    doc = wait_for(client, doc_id)
    assert doc["status"] in ("completed", "needs_review")
    assert doc["progress"] == 100
    [inv] = doc["invoices"]
    assert inv["invoice_number"] == "INV-1001" and inv["total"] == 187.0
    result = client.get(f"/api/v1/documents/{doc_id}/result", headers=AUTH).json()
    assert result[0]["id"] == inv["id"]
    history = client.get(f"/api/v1/documents/{doc_id}/history", headers=AUTH).json()
    assert [e["step"] for e in history if e["status"] == "succeeded"] == ["parse", "extract", "validate", "index"]
    pages = client.get(f"/api/v1/documents/{doc_id}/pages", headers=AUTH).json()
    assert "INV-1001" in pages[0]["text"]

    # A stray duplicate job for a finished document is ignored instead of running again.
    from app.workers.pipeline import process_document

    process_document(doc_id)
    assert client.get(f"/api/v1/documents/{doc_id}", headers=AUTH).json()["attempts"] == 1


def test_multi_file_upload_with_rejections(client):
    files = [
        ("files", ("a.png", make_invoice_image())),
        ("files", ("evil.pdf", b"MZ\x90\x00 not a pdf")),
        ("files", ("notes.txt", b"hello")),
    ]
    r = client.post("/api/v1/documents", headers=AUTH, files=files)
    assert r.status_code == 202
    body = r.json()
    assert len(body["accepted"]) == 1 and len(body["rejected"]) == 2
    doc = wait_for(client, body["accepted"][0]["id"])
    assert doc["ocr_pages"] == 1 and doc["invoices"]


def test_all_rejected_returns_422(client):
    r = client.post("/api/v1/documents", headers=AUTH, files=[("files", ("x.exe", b"MZ"))])
    assert r.status_code == 422


def test_spreadsheet_upload(client):
    buf = io.BytesIO()
    pd.DataFrame(
        {
            "Invoice Number": ["S-1", "S-2"],
            "Supplier": ["Acme", "Acme"],
            "Date": ["2025-01-05", "2025-01-06"],
            "Subtotal": [10, 20],
            "Tax": [1, 2],
            "Total": [11, 22],
            "Currency": ["USD", "USD"],
        }
    ).to_excel(buf, index=False)
    doc = wait_for(client, upload(client, "ledger.xlsx", buf.getvalue()).json()["accepted"][0]["id"])
    assert [i["invoice_number"] for i in doc["invoices"]] == ["S-1", "S-2"]
    assert doc["invoices"][0]["extraction_method"] == "spreadsheet"


def test_corrupted_file_fails_and_can_be_reprocessed(client):
    doc_id = upload(client, "broken.pdf", b"%PDF-1.7\n" + bytes(range(256)) * 8).json()["accepted"][0]["id"]
    doc = wait_for(client, doc_id)
    assert doc["status"] == "failed" and doc["error_message"]
    r = client.post(f"/api/v1/documents/{doc_id}/reprocess", headers=AUTH)
    assert r.status_code == 202
    doc = wait_for(client, doc_id)
    assert doc["attempts"] == 2 and doc["status"] == "failed"
    bulk = client.post("/api/v1/jobs/reprocess-failed", headers=AUTH).json()
    assert doc_id in bulk["queued"]
    wait_for(client, doc_id)


def test_inconsistent_invoice_is_flagged_then_corrected(client):
    lines = [ln if not ln.startswith("Total") else "Total: $199.00" for ln in INVOICE_TEXT]
    lines = [ln.replace("INV-1001", "INV-2002") for ln in lines]
    doc = wait_for(client, upload(client, "bad.pdf", make_pdf([lines])).json()["accepted"][0]["id"])
    inv = doc["invoices"][0]
    assert doc["status"] == "needs_review" and inv["needs_review"]
    assert any(i["rule"] == "total_mismatch" for i in inv["issues"])

    # Approving while errors remain is refused
    r = client.patch(f"/api/v1/invoices/{inv['id']}", headers=AUTH, json={"mark_reviewed": True})
    assert r.status_code == 409

    r = client.patch(
        f"/api/v1/invoices/{inv['id']}", headers=AUTH, json={"total": 187.00, "supplier_name": "Northwind Traders Ltd"}
    )
    assert r.status_code == 200
    fixed = r.json()
    assert not any(i["rule"] == "total_mismatch" for i in fixed["issues"])
    assert {c["field"] for c in fixed["corrections"]} >= {"total"}
    assert fixed["is_corrected"] and fixed["field_confidence"]["total"] == 1.0

    r = client.patch(f"/api/v1/invoices/{inv['id']}", headers=AUTH, json={"mark_reviewed": True})
    assert r.status_code == 200 and r.json()["needs_review"] is False


def test_correction_validation(client):
    doc = wait_for(client, upload(client, "c.pdf", make_pdf([INVOICE_TEXT])).json()["accepted"][0]["id"])
    inv_id = doc["invoices"][0]["id"]
    for bad in ({"invoice_date": "14/03/2025"}, {"currency": "DOLLAR"}, {"unknown_field": 1}, {"total": "abc"}):
        assert client.patch(f"/api/v1/invoices/{inv_id}", headers=AUTH, json=bad).status_code == 422


def test_duplicate_invoices_flagged_on_both_sides(client):
    lines = [ln.replace("INV-1001", "DUP-555") for ln in INVOICE_TEXT]
    first = wait_for(client, upload(client, "d1.pdf", make_pdf([lines])).json()["accepted"][0]["id"])
    second = wait_for(client, upload(client, "d2.pdf", make_pdf([lines + ["copy"]])).json()["accepted"][0]["id"])
    assert any(i["rule"] == "duplicate_invoice" for i in second["invoices"][0]["issues"])
    first = client.get(f"/api/v1/documents/{first['id']}", headers=AUTH).json()
    assert any(i["rule"] == "duplicate_invoice" for i in first["invoices"][0]["issues"])


def test_keyword_and_semantic_search(client):
    lines = [ln.replace("Nitrile gloves", "Oxygen concentrator").replace("INV-1001", "SRCH-1") for ln in INVOICE_TEXT]
    wait_for(client, upload(client, "search.pdf", make_pdf([lines])).json()["accepted"][0]["id"])
    r = client.get("/api/v1/invoices", headers=AUTH, params={"q": "oxygen"}).json()
    assert any(i["invoice_number"] == "SRCH-1" for i in r["items"])
    r = client.get("/api/v1/invoices", headers=AUTH, params={"min_total": 180, "max_total": 190, "currency": "usd"})
    assert r.status_code == 200 and all(170 <= i["total"] <= 190 for i in r.json()["items"])
    # "_" is a LIKE wildcard: unescaped, "1_0" would match "170.00"
    r = client.get("/api/v1/invoices", headers=AUTH, params={"q": "1_0"}).json()
    assert r["total"] == 0
    sem = client.get("/api/v1/search/semantic", headers=AUTH, params={"q": "oxygen concentrator invoice"}).json()
    assert sem["hits"] and sem["hits"][0]["document_filename"] == "search.pdf"


def test_cross_verification(client):
    pdf = wait_for(
        client,
        upload(client, "xv.pdf", make_pdf([[ln.replace("INV-1001", "XV-1") for ln in INVOICE_TEXT]])).json()[
            "accepted"
        ][0]["id"],
    )
    csv = "invoice_number,supplier_name,invoice_date,total,currency\nXV-1,Northwind Traders Ltd,2025-03-14,190.00,USD\n"
    sheet = wait_for(client, upload(client, "xv.csv", csv.encode()).json()["accepted"][0]["id"])
    r = client.post(
        "/api/v1/cross-verifications",
        headers=AUTH,
        json={"left_document_id": pdf["id"], "right_document_id": sheet["id"]},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["summary"]["mismatched"] == 1
    mismatch = body["results"][0]["mismatches"]
    assert any(m["field"] == "total" for m in mismatch)


def test_not_found_and_stats(client):
    assert client.get("/api/v1/documents/does-not-exist", headers=AUTH).status_code == 404
    stats = client.get("/api/v1/stats", headers=AUTH).json()
    assert stats["documents"] > 0 and "completed" in stats["by_status"]


def test_file_download_has_safe_headers(client):
    doc_id = upload(client, 'we"ird.pdf', make_pdf([INVOICE_TEXT])).json()["accepted"][0]["id"]
    wait_for(client, doc_id)
    r = client.get(f"/api/v1/documents/{doc_id}/file", headers=AUTH)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert '"' not in r.headers["content-disposition"].split("filename=")[1].strip('"')


def test_rate_limit_bucket_ignores_invalid_keys():
    from types import SimpleNamespace

    from app.core.security import _rate_limit_bucket

    def req(key=None, fwd=None):
        headers = {k: v for k, v in {"x-api-key": key, "x-forwarded-for": fwd}.items() if v}
        return SimpleNamespace(headers=headers, client=SimpleNamespace(host="10.0.0.9"))

    # Random keys all share the caller's IP bucket, so they cannot be used to dodge the limit.
    assert _rate_limit_bucket(req("random-1")) == _rate_limit_bucket(req("random-2")) == "ip:10.0.0.9"
    valid = _rate_limit_bucket(req(AUTH["X-API-Key"], "203.0.113.5"))
    assert valid.startswith("k:") and valid.endswith(":203.0.113.5")


def test_request_body_limit():
    import asyncio

    from app.core.security import BodySizeLimitMiddleware

    async def app(scope, receive, send):
        while True:  # read the whole body, like a multipart parser
            message = await receive()
            if message["type"] == "http.disconnect" or not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    def run(headers, chunks):
        sent, queue = (
            [],
            [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1} for i, c in enumerate(chunks)],
        )

        async def receive():
            return queue.pop(0)

        async def send(message):
            sent.append(message)

        mw = BodySizeLimitMiddleware(app, max_bytes=10)
        asyncio.run(mw({"type": "http", "headers": headers}, receive, send))
        return [m["status"] for m in sent if m["type"] == "http.response.start"]

    assert run([], [b"12345"]) == [200]
    assert run([(b"content-length", b"999")], [b"x"]) == [413]  # declared too large
    assert run([], [b"123456", b"789012"]) == [413]  # streamed (chunked) too large
