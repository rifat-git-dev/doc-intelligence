"""Generate a labelled evaluation dataset of synthetic invoices in every supported format.

Each document is rendered from known ground truth, so extraction accuracy can be measured exactly.
Scanned documents and photos are simulated with rotation, blur, noise and JPEG compression.

    python evaluation/generate_dataset.py --out evaluation/dataset --seed 7
"""

import argparse
import io
import json
import random
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pymupdf
from PIL import Image, ImageFilter

SUPPLIERS = [
    "Northwind Traders Ltd",
    "Bluefield Office Supplies",
    "Apex Logistics Inc",
    "Greenleaf Catering Co",
    "Meridian IT Services",
    "Harbor Freight Partners",
    "Sunrise Medical Supplies",
    "Crescent Print House",
    "Delta Facility Management",
    "Orchid Cleaning Services",
    "Summit Software GmbH",
    "Riverbank Hardware",
]
CUSTOMERS = [
    "Cottage Home Care",
    "Acme Health Group",
    "Lakeside Clinic",
    "Hope Nursing Agency",
    "Maple Senior Living",
    "Brightway Home Services",
    "Evergreen Care Center",
    "Silverline Rehab",
]
ITEMS = [
    ("Printer paper A4 (box)", 18, 45),
    ("Nitrile gloves (100 pcs)", 6, 14),
    ("Wheelchair rental (week)", 40, 90),
    ("IT support hours", 35, 120),
    ("Cleaning service visit", 60, 180),
    ("Hand sanitizer 5L", 12, 30),
    ("Delivery charge", 10, 40),
    ("Software licence (seat)", 25, 99),
    ("Bed linen set", 15, 45),
    ("Blood pressure monitor", 30, 85),
    ("Office chair", 80, 240),
    ("Toner cartridge", 40, 110),
    ("Catering lunch (per person)", 8, 22),
    ("Network switch 24-port", 150, 420),
    ("First aid kit", 20, 60),
]
CURRENCIES = [("USD", "$"), ("GBP", "£"), ("EUR", "EUR "), ("USD", "USD ")]
TAX_RATES = [Decimal("0.05"), Decimal("0.075"), Decimal("0.10"), Decimal("0.15"), Decimal("0.20"), Decimal("0")]


def money(v) -> Decimal:
    return Decimal(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Line:
    description: str
    quantity: int
    unit_price: Decimal
    amount: Decimal


@dataclass
class Truth:
    invoice_number: str
    invoice_date: str
    supplier_name: str
    customer_name: str
    subtotal: Decimal
    tax: Decimal
    total: Decimal
    currency: str
    line_items: list[Line] = field(default_factory=list)
    symbol: str = "$"
    expected_rules: list[str] = field(default_factory=list)

    def label(self) -> dict:
        d = asdict(self)
        d.pop("symbol")
        for k in ("subtotal", "tax", "total"):
            d[k] = float(d[k])
        d["line_items"] = [
            {
                "description": li.description,
                "quantity": li.quantity,
                "unit_price": float(li.unit_price),
                "amount": float(li.amount),
            }
            for li in self.line_items
        ]
        return d


def make_invoice(rng: random.Random, n: int, inconsistent: str | None = None) -> Truth:
    currency, symbol = rng.choice(CURRENCIES)
    lines = []
    for desc, lo, hi in rng.sample(ITEMS, rng.randint(2, 6)):
        qty = rng.randint(1, 12)
        price = money(rng.uniform(lo, hi))
        lines.append(Line(desc, qty, price, money(price * qty)))
    subtotal = money(sum(li.amount for li in lines))
    rate = rng.choice(TAX_RATES)
    tax = money(subtotal * rate)
    total = subtotal + tax
    d = date(2025, 1, 1) + timedelta(days=rng.randint(0, 600))
    prefix = rng.choice(["INV", "INV-", "BL", "SI", ""])
    truth = Truth(
        invoice_number=f"{prefix}{rng.randint(2025, 2026)}{n:04d}" if prefix != "INV-" else f"INV-{n:05d}",
        invoice_date=d.isoformat(),
        supplier_name=rng.choice(SUPPLIERS),
        customer_name=rng.choice(CUSTOMERS),
        subtotal=subtotal,
        tax=tax,
        total=total,
        currency=currency,
        line_items=lines,
        symbol=symbol,
    )
    if inconsistent == "total":
        truth.total = total + money(rng.choice([10, 25, 100]))
        truth.expected_rules.append("total_mismatch")
    elif inconsistent == "lines":
        truth.line_items[0].amount += money(5)
        truth.expected_rules.append("line_items_mismatch")
    return truth


def fmt_date(d: str, style: int) -> str:
    dt = date.fromisoformat(d)
    if style == 0:
        return dt.isoformat()
    if style == 1:
        return dt.strftime("%d %B %Y")
    if style == 2:
        return dt.strftime("%b %d, %Y")
    return dt.strftime("%d-%b-%Y")


def invoice_lines(t: Truth, layout: int) -> list[str]:
    s = t.symbol
    out: list[str] = []
    if layout == 0:
        out += [
            t.supplier_name,
            "12 Market Street, Springfield",
            "",
            "INVOICE",
            f"Invoice No: {t.invoice_number}",
            f"Date: {fmt_date(t.invoice_date, 0)}",
            "",
            f"Bill To: {t.customer_name}",
            "",
            "Description  Qty  Unit Price  Amount",
        ]
    elif layout == 1:
        out += [
            "TAX INVOICE",
            f"From: {t.supplier_name}",
            f"Invoice #: {t.invoice_number}",
            f"Invoice Date: {fmt_date(t.invoice_date, 1)}",
            f"Customer: {t.customer_name}",
            "",
            "Item  Qty  Price  Total",
        ]
    else:
        out += [
            t.supplier_name,
            "RECEIPT",
            f"Receipt No: {t.invoice_number}",
            f"Date: {fmt_date(t.invoice_date, 2)}",
            "Sold To:",
            t.customer_name,
            "",
            "Description  Qty  Rate  Amount",
        ]
    for li in t.line_items:
        out.append(f"{li.description}  {li.quantity}  {s}{li.unit_price:,.2f}  {s}{li.amount:,.2f}")
    out.append("")
    out.append(f"Subtotal: {s}{t.subtotal:,.2f}")
    rate = (t.tax / t.subtotal * 100) if t.subtotal else Decimal(0)
    out.append(f"VAT ({rate:.1f}%): {s}{t.tax:,.2f}" if layout != 2 else f"Tax: {s}{t.tax:,.2f}")
    total_label = ["Total", "Grand Total", "Amount Due"][layout]
    out.append(f"{total_label}: {s}{t.total:,.2f}")
    out.append(f"Currency: {t.currency}" if layout == 1 else "")
    out += ["", "Payment due within 30 days. Thank you for your business."]
    return out


def render_page(doc: pymupdf.Document, lines: list[str]) -> None:
    page = doc.new_page(width=595, height=842)
    y = 60
    for i, line in enumerate(lines):
        size = 16 if line in ("INVOICE", "TAX INVOICE", "RECEIPT") else 10
        page.insert_text((50, y), line, fontsize=size, fontname="helv")
        y += size + 8 if i else size + 10
        if y > 800:
            page = doc.new_page(width=595, height=842)
            y = 60


def degrade(img: Image.Image, rng: random.Random, strength: float) -> Image.Image:
    img = img.convert("L").rotate(rng.uniform(-1.5, 1.5) * strength, expand=True, fillcolor=255)
    img = img.filter(ImageFilter.GaussianBlur(0.4 + 0.6 * strength))
    arr = np.asarray(img).astype(np.int16)
    noise = np.random.default_rng(rng.randint(0, 10**6)).normal(0, 8 * strength, arr.shape)
    img = Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=int(75 - 25 * strength))
    return Image.open(io.BytesIO(buf.getvalue()))


def page_images(lines_list: list[list[str]], dpi: int) -> list[Image.Image]:
    doc = pymupdf.open()
    for lines in lines_list:
        render_page(doc, lines)
    imgs = []
    for page in doc:
        pix = page.get_pixmap(dpi=dpi)
        imgs.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
    return imgs


def write_scanned_pdf(path: Path, imgs: list[Image.Image]) -> None:
    out = pymupdf.open()
    for img in imgs:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=70)
        page = out.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=buf.getvalue())
    out.save(path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evaluation/dataset")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    out = Path(args.out)
    docs_dir = out / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    for old in docs_dir.iterdir():
        old.unlink()
    labels: dict[str, dict] = {}
    n = 0

    def nxt(inconsistent=None) -> Truth:
        nonlocal n
        n += 1
        return make_invoice(rng, n, inconsistent)

    # Digital PDFs (one invoice each), a few with deliberate inconsistencies
    for i in range(12):
        bad = "total" if i == 3 else "lines" if i == 7 else None
        t = nxt(bad)
        doc = pymupdf.open()
        render_page(doc, invoice_lines(t, i % 3))
        name = f"digital_{i + 1:02d}.pdf"
        doc.save(docs_dir / name)
        labels[name] = {"type": "pdf-digital", "expect": "success", "invoices": [t.label()]}

    # Multi-invoice PDF: 6 invoices, the last spans two pages
    many = [nxt() for _ in range(6)]
    doc = pymupdf.open()
    for i, t in enumerate(many):
        lines = invoice_lines(t, i % 3)
        if i == len(many) - 1:
            render_page(doc, lines[:12])
            render_page(doc, [f"Invoice No: {t.invoice_number} (continued)"] + lines[12:])
        else:
            render_page(doc, lines)
    doc.save(docs_dir / "batch_multi_invoice.pdf")
    labels["batch_multi_invoice.pdf"] = {
        "type": "pdf-multi",
        "expect": "success",
        "invoices": [t.label() for t in many],
    }

    # Scanned PDFs (image-only pages)
    for i in range(6):
        t = nxt()
        imgs = [degrade(im, rng, 0.6 if i < 4 else 1.0) for im in page_images([invoice_lines(t, i % 3)], 150)]
        name = f"scanned_{i + 1:02d}.pdf"
        write_scanned_pdf(docs_dir / name, imgs)
        labels[name] = {"type": "pdf-scanned", "expect": "success", "invoices": [t.label()]}

    # Photos / images
    for i, (ext, fmt) in enumerate([("png", "PNG"), ("jpg", "JPEG"), ("png", "PNG"), ("jpg", "JPEG")]):
        t = nxt()
        [img] = page_images([invoice_lines(t, i % 3)], 130)
        img = degrade(img, rng, 0.5)
        name = f"image_{i + 1:02d}.{ext}"
        img.convert("RGB").save(docs_dir / name, fmt)
        labels[name] = {"type": "image", "expect": "success", "invoices": [t.label()]}

    # Poor quality: low resolution + heavy blur
    t = nxt()
    [img] = page_images([invoice_lines(t, 0)], 90)
    img = degrade(img, rng, 1.0).resize((img.width * 3 // 4, img.height * 3 // 4))
    img.convert("RGB").save(docs_dir / "image_poor_quality.jpg", "JPEG", quality=45)
    labels["image_poor_quality.jpg"] = {"type": "image-poor", "expect": "success", "invoices": [t.label()]}

    # Multi-page TIFF (2 invoices)
    pair = [nxt(), nxt()]
    imgs = [degrade(im, rng, 0.4) for im in page_images([invoice_lines(pair[0], 0), invoice_lines(pair[1], 1)], 150)]
    imgs[0].save(docs_dir / "multipage.tiff", save_all=True, append_images=imgs[1:], compression="tiff_lzw")
    labels["multipage.tiff"] = {"type": "tiff", "expect": "success", "invoices": [p.label() for p in pair]}

    # Spreadsheets: XLSX (multi-sheet, line-item rows), XLS (one row per invoice), CSV
    sheet_invoices = [nxt() for _ in range(5)]
    rows = []
    for t in sheet_invoices:
        for li in t.line_items:
            rows.append(
                {
                    "Invoice No": t.invoice_number,
                    "Invoice Date": t.invoice_date,
                    "Supplier": t.supplier_name,
                    "Customer": t.customer_name,
                    "Description": li.description,
                    "Qty": li.quantity,
                    "Unit Price": float(li.unit_price),
                    "Line Total": float(li.amount),
                    "Subtotal": float(t.subtotal),
                    "Tax": float(t.tax),
                    "Total": float(t.total),
                    "Currency": t.currency,
                }
            )
    with pd.ExcelWriter(docs_dir / "ledger.xlsx", engine="openpyxl") as xw:
        pd.DataFrame([{"Report": "Accounts payable export", "Generated": "2026-12-01"}]).to_excel(
            xw, sheet_name="Cover", index=False
        )
        pd.DataFrame(rows).to_excel(xw, sheet_name="Invoices", index=False)
    labels["ledger.xlsx"] = {"type": "xlsx", "expect": "success", "invoices": [t.label() for t in sheet_invoices]}

    import xlwt

    xls_invoices = [nxt() for _ in range(4)]
    wb = xlwt.Workbook()
    ws = wb.add_sheet("Register")
    headers = ["Invoice Number", "Date", "Vendor", "Client", "Net Amount", "VAT", "Grand Total", "Currency"]
    for c, h in enumerate(headers):
        ws.write(0, c, h)
    for r, t in enumerate(xls_invoices, start=1):
        vals = [
            t.invoice_number,
            t.invoice_date,
            t.supplier_name,
            t.customer_name,
            float(t.subtotal),
            float(t.tax),
            float(t.total),
            t.currency,
        ]
        for c, v in enumerate(vals):
            ws.write(r, c, v)
    wb.save(str(docs_dir / "register.xls"))
    labels["register.xls"] = {
        "type": "xls",
        "expect": "success",
        "invoices": [{**t.label(), "line_items": []} for t in xls_invoices],
    }

    csv_invoices = [nxt() for _ in range(4)]
    pd.DataFrame(
        [
            {
                "invoice_number": t.invoice_number,
                "invoice_date": t.invoice_date,
                "supplier_name": t.supplier_name,
                "customer_name": t.customer_name,
                "subtotal": f"{t.subtotal:.2f}",
                "tax": f"{t.tax:.2f}",
                "total": f"{t.total:.2f}",
                "currency": t.currency,
            }
            for t in csv_invoices
        ]
    ).to_csv(docs_dir / "export.csv", index=False)
    labels["export.csv"] = {
        "type": "csv",
        "expect": "success",
        "invoices": [{**t.label(), "line_items": []} for t in csv_invoices],
    }

    # Duplicate: the same invoice delivered twice (PDF + photo)
    dup = nxt()
    doc = pymupdf.open()
    render_page(doc, invoice_lines(dup, 0))
    doc.save(docs_dir / "duplicate_a.pdf")
    doc = pymupdf.open()
    render_page(doc, invoice_lines(dup, 0))
    doc.save(docs_dir / "duplicate_b.pdf")
    dup_label = {**dup.label(), "expected_rules": ["duplicate_invoice"]}
    labels["duplicate_a.pdf"] = {"type": "pdf-digital", "expect": "success", "invoices": [dup_label]}
    labels["duplicate_b.pdf"] = {"type": "pdf-digital", "expect": "success", "invoices": [dup_label]}

    # Failure scenarios: corrupted / disguised files must fail cleanly, never crash
    good = (docs_dir / "digital_01.pdf").read_bytes()
    (docs_dir / "corrupted_truncated.pdf").write_bytes(good[: len(good) // 3])
    (docs_dir / "corrupted_garbage.xlsx").write_bytes(b"PK\x03\x04" + bytes(rng.getrandbits(8) for _ in range(2048)))
    (docs_dir / "corrupted_header.pdf").write_bytes(b"%PDF-1.7\n" + bytes(rng.getrandbits(8) for _ in range(4096)))
    # A truncated PDF can often be repaired: either a clean failure or a recovered result flagged for review
    # is correct. Anything else (crash, silent success) is not.
    labels["corrupted_truncated.pdf"] = {"type": "corrupted", "expect": "failure_or_review", "invoices": []}
    labels["corrupted_header.pdf"] = {"type": "corrupted", "expect": "failure", "invoices": []}
    labels["corrupted_garbage.xlsx"] = {"type": "corrupted", "expect": "failure", "invoices": []}

    (out / "labels.json").write_text(json.dumps(labels, indent=2), encoding="utf-8")
    total_inv = sum(len(v["invoices"]) for v in labels.values())
    print(f"Wrote {len(labels)} documents with {total_inv} labelled invoices to {out}")


if __name__ == "__main__":
    main()
