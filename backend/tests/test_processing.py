"""Document processing: type detection, PDF text, OCR, spreadsheets, corrupted inputs."""

import io

import pandas as pd
import pymupdf
import pytest
from conftest import INVOICE_TEXT, make_invoice_image, make_pdf

from app.processing.detect import detect_file_type
from app.processing.router import parse_document
from app.processing.types import CorruptedFileError, UnsupportedFileError

# ---------- detection ----------


@pytest.mark.parametrize(
    "head,name,expected",
    [
        (b"%PDF-1.7\n", "a.pdf", "pdf"),
        (b"\x89PNG\r\n\x1a\n....", "a.png", "png"),
        (b"\xff\xd8\xff\xe0", "photo.JPG", "jpeg"),
        (b"II*\x00", "scan.tif", "tiff"),
        (b"PK\x03\x04", "book.xlsx", "xlsx"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "old.xls", "xls"),
        (b"a,b,c\n1,2,3\n", "data.csv", "csv"),
    ],
)
def test_detect_supported(head, name, expected):
    assert detect_file_type(head, name) == expected


@pytest.mark.parametrize(
    "head,name",
    [
        (b"MZ\x90\x00", "invoice.pdf"),  # executable disguised as a PDF
        (b"%PDF-1.7", "invoice.exe"),  # extension not allowed
        (b"<html><script>", "page.png"),  # HTML disguised as an image
        (b"\x89PNG\r\n\x1a\n", "x.pdf"),  # content/extension mismatch
        (b"\x00\x01\x02binary", "data.csv"),
    ],
)
def test_detect_rejects(head, name):
    with pytest.raises(UnsupportedFileError):
        detect_file_type(head, name)


# ---------- PDF ----------


def test_digital_pdf_multi_page():
    parsed = parse_document(make_pdf([INVOICE_TEXT, ["Page two", "Terms and conditions apply to this order"]]), "pdf")
    assert parsed.page_count == 2
    assert all(p.method == "digital" for p in parsed.pages)
    assert "INV-1001" in parsed.pages[0].text


def test_scanned_pdf_uses_ocr():
    img = make_invoice_image()
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=img)
    parsed = parse_document(doc.tobytes(), "pdf")
    assert parsed.pages[0].method == "ocr"
    assert "INV-1001" in parsed.pages[0].text.replace(" ", "")
    assert parsed.pages[0].confidence and parsed.pages[0].confidence > 0.5


def test_progress_callback_reports_every_page():
    calls = []
    parse_document(make_pdf([INVOICE_TEXT] * 3), "pdf", lambda d, t: calls.append((d, t)))
    assert calls[-1] == (3, 3)


def test_corrupted_pdf_fails_cleanly():
    with pytest.raises(CorruptedFileError):
        parse_document(b"%PDF-1.7\n" + bytes(range(256)) * 8, "pdf")


def test_encrypted_pdf_rejected():
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 50), "secret")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
    with pytest.raises(CorruptedFileError, match="password"):
        parse_document(data, "pdf")


def test_empty_file_rejected():
    with pytest.raises(CorruptedFileError):
        parse_document(b"", "pdf")


# ---------- images ----------


def test_image_ocr_png_and_jpeg():
    for fmt, ftype in (("PNG", "png"), ("JPEG", "jpeg")):
        parsed = parse_document(make_invoice_image(fmt=fmt), ftype)
        text = parsed.pages[0].text
        assert "Total" in text and "187.00" in text


def test_multi_frame_tiff_reads_every_frame():
    from PIL import Image

    frames = [
        Image.open(io.BytesIO(make_invoice_image(lines=[f"INVOICE INV-70{i}", "Total: 187.00"]))).convert("L")
        for i in (1, 2)
    ]
    buf = io.BytesIO()
    frames[0].save(buf, "TIFF", save_all=True, append_images=frames[1:])
    parsed = parse_document(buf.getvalue(), "tiff")
    assert len(parsed.pages) == 2
    assert "INV-701" in parsed.pages[0].text and "INV-702" in parsed.pages[1].text


def test_low_resolution_image_is_upscaled_with_warning():
    parsed = parse_document(make_invoice_image(dpi=60), "png")
    assert any("upscaled" in w for w in parsed.warnings)


def test_corrupted_image_fails_cleanly():
    data = make_invoice_image()[:200]
    with pytest.raises(CorruptedFileError):
        parse_document(data, "png")


# ---------- spreadsheets ----------


def _xlsx(sheets: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
    return buf.getvalue()


def test_xlsx_multiple_sheets():
    data = _xlsx(
        {
            "Jan": pd.DataFrame({"Invoice No": ["A1"], "Total": [10.5]}),
            "Feb": pd.DataFrame({"Invoice No": ["B1", "B2"], "Total": [3, 4]}),
            "Empty": pd.DataFrame(),
        }
    )
    parsed = parse_document(data, "xlsx")
    assert [t.sheet_name for t in parsed.tables] == ["Jan", "Feb"]
    assert len(parsed.tables[1].rows) == 2
    assert any("Empty" in w for w in parsed.warnings)


def test_xlsx_header_row_detection():
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame(
            [
                ["Accounts payable export", None, None],
                [None, None, None],
                ["Invoice Number", "Supplier", "Total"],
                ["X-1", "Acme", 99.5],
            ]
        ).to_excel(xw, sheet_name="S", index=False, header=False)
    parsed = parse_document(buf.getvalue(), "xlsx")
    assert parsed.tables[0].columns == ["Invoice Number", "Supplier", "Total"]
    assert parsed.tables[0].rows[0]["Total"] == 99.5


def test_csv_semicolon_and_latin1():
    data = "Invoice No;Supplier;Total\nF-9;Café Lumière;12,50\n".encode("latin-1")
    parsed = parse_document(data, "csv")
    assert parsed.tables[0].rows[0]["Supplier"] == "Café Lumière"


def test_xls_legacy_format():
    xlwt = pytest.importorskip("xlwt")
    wb = xlwt.Workbook()
    ws = wb.add_sheet("R")
    for c, v in enumerate(["Invoice Number", "Total"]):
        ws.write(0, c, v)
    ws.write(1, 0, "Z-1")
    ws.write(1, 1, 42.0)
    buf = io.BytesIO()
    wb.save(buf)
    parsed = parse_document(buf.getvalue(), "xls")
    assert parsed.tables[0].rows[0]["Invoice Number"] == "Z-1"


def test_corrupted_xlsx_fails_cleanly():
    with pytest.raises(CorruptedFileError):
        parse_document(b"PK\x03\x04" + b"\x00" * 500, "xlsx")
