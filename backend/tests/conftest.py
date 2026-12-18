import io
import os
import tempfile
import time
from pathlib import Path

import pytest

# Configure an isolated environment before the app is imported.
_TMP = Path(tempfile.mkdtemp(prefix="docintel-test-"))
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "API_KEYS": "test-key",
        "DATABASE_URL": f"sqlite:///{(_TMP / 'test.db').as_posix()}",
        "STORAGE_DIR": str(_TMP / "uploads"),
        "QUEUE_BACKEND": "thread",
        "LLM_PROVIDER": "heuristic",
        "EMBEDDING_BACKEND": "hash",
        "RATE_LIMIT_PER_MINUTE": "0",
        # Empty values also override any real keys in a local .env file, so tests never call an API.
        "GEMINI_API_KEY": "",
        # Tests use the baseline prompt shipped with the code, not a private prompt folder.
        "PROMPT_DIR": str(_TMP / "no-prompts"),
    }
)
os.environ.pop("GOOGLE_API_KEY", None)

import pymupdf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

AUTH = {"X-API-Key": "test-key"}

INVOICE_TEXT = [
    "Northwind Traders Ltd",
    "INVOICE",
    "Invoice No: INV-1001",
    "Date: 2025-03-14",
    "Bill To: Cottage Home Care",
    "Description  Qty  Unit Price  Amount",
    "Nitrile gloves  10  $12.50  $125.00",
    "Printer paper  5  $9.00  $45.00",
    "Subtotal: $170.00",
    "VAT (10%): $17.00",
    "Total: $187.00",
]


def make_pdf(pages: list[list[str]]) -> bytes:
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page()
        y = 60
        for line in lines:
            page.insert_text((50, y), line, fontsize=11)
            y += 20
    return doc.tobytes()


def make_invoice_image(lines: list[str] | None = None, fmt: str = "PNG", dpi: int = 150) -> bytes:
    pdf = pymupdf.open(stream=make_pdf([lines or INVOICE_TEXT]), filetype="pdf")
    pix = pdf[0].get_pixmap(dpi=dpi)
    from PIL import Image

    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def wait_for(client, doc_id: str, timeout: float = 120) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = client.get(f"/api/v1/documents/{doc_id}/status", headers=AUTH).json()
        if s["status"] not in ("queued", "processing"):
            return client.get(f"/api/v1/documents/{doc_id}", headers=AUTH).json()
        time.sleep(0.2)
    raise AssertionError(f"Document {doc_id} did not finish in {timeout}s")


def upload(client, name: str, data: bytes):
    return client.post("/api/v1/documents", headers=AUTH, files=[("files", (name, data))])
