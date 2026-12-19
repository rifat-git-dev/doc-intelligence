<div align="center">

<img src="frontend/public/logo-mark.png" alt="DocIntel logo" width="96" />

# DocIntel

**Document intelligence for finance teams.**<br/>
Turns invoices, receipts, scans, photos and spreadsheets into validated, searchable data.

![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![Gemini](https://img.shields.io/badge/LLM-Gemini-2d62df?logo=googlegemini&logoColor=white)
![Tests](https://img.shields.io/badge/tests-92%20passing-2e9b78)

[Overview](#overview) · [Results](#measured-results) · [Features](#features) · [Quick start](#quick-start) · [API](#api) · [Docs](#documentation)

<br/>

<img src="docs/images/overview.jpg" alt="DocIntel overview dashboard" width="900" />

</div>

---

## Overview

A company receives thousands of financial documents a day and someone has to type the numbers in, check
the arithmetic and cross-check PDFs against spreadsheets. DocIntel does that work:

```mermaid
flowchart LR
    A[Upload<br/>PDF · image · TIFF<br/>XLSX · XLS · CSV] --> B[Read<br/>text layer or OCR]
    B --> C[Extract<br/>LLM + JSON schema]
    C --> D[Validate<br/>totals · duplicates<br/>missing fields]
    D -->|clean| E[(Verified)]
    D -->|issues| F[Review queue<br/>human correction]
    F --> E
    E --> G[Search<br/>keyword + semantic]
```

- **Reads anything:** digital and scanned PDFs, phone photos, multi-page TIFFs, every sheet of a workbook.
- **Never invents values:** a field that is not printed stays empty; an unclear one is flagged.
- **Checks the maths:** subtotal + tax = total, line items vs subtotal, duplicates across documents.
- **Keeps a person in the loop:** anything uncertain goes to a review queue with an inline editor.

## Measured results

Evaluated on a labelled set of **33 documents / 46 invoices** covering every supported format, plus
corrupted files.

<table>
<tr>
<td align="center"><b>96.7%</b><br/><sub>field accuracy</sub></td>
<td align="center"><b>89.1%</b><br/><sub>exact match<br/>(all 8 fields)</sub></td>
<td align="center"><b>95.9%</b><br/><sub>line-item recall</sub></td>
<td align="center"><b>100%</b><br/><sub>validation rules<br/>caught</sub></td>
<td align="center"><b>100%</b><br/><sub>corrupted files<br/>handled</sub></td>
<td align="center"><b>0%</b><br/><sub>unexpected<br/>failures</sub></td>
</tr>
</table>

With Gemini `gemini-3.5-flash-lite` on a free key. Without any API key the rule-based fallback still
reaches **92.7 %** field accuracy. Per-format results, timing and limitations are in the
[evaluation report](docs/evaluation_report.md).

## Screenshots

<table>
<tr>
<td width="50%"><img src="docs/images/document.jpg" alt="Document detail with extracted invoice" /><br/><sub><b>Document detail</b> · original next to the extracted fields, per-field confidence and a live maths check</sub></td>
<td width="50%"><img src="docs/images/review.jpg" alt="Review queue" /><br/><sub><b>Review queue</b> · duplicates, mismatched totals and low-confidence readings</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/search.jpg" alt="Semantic search" /><br/><sub><b>Semantic search</b> · find documents by meaning, not exact words</sub></td>
<td width="50%"><img src="docs/images/overview-dark.jpg" alt="Dark mode" /><br/><sub><b>Dark mode</b> · light, dark or follow the system</sub></td>
</tr>
</table>

## Features

| | |
|---|---|
| **Input formats** | PDF (digital, scanned, mixed, password-protected detection, thousands of pages), JPG/PNG, multi-page TIFF, XLSX (all sheets), XLS, CSV (encoding detection). Files are identified by their content (magic bytes), not their extension. |
| **OCR** | Pages without a usable text layer are rendered and OCR'd. Blurry, dark or low-contrast images are detected and enhanced, and the document records a warning. |
| **Corrupted files** | Truncated or damaged files are repaired (and flagged for review) or rejected with a clear reason. They never crash a worker. |
| **Extraction** | The model fills a JSON schema in which every field is nullable, and lists the fields it is unsure about. Multi-invoice PDFs are split and extracted in parallel. Spreadsheets with recognisable columns are mapped directly, without a model call. |
| **Validation** | Missing fields, invalid or implausible amounts, invalid or future dates, subtotal + tax = total, line items vs subtotal, quantity × unit price, duplicates across documents, low-confidence readings. |
| **Review** | Inline editor with a live arithmetic check, per-field confidence, full correction history, and an approval step that is refused while errors remain. |
| **Cross-verification** | Compare a PDF with another PDF or a spreadsheet export, invoice by invoice and field by field. |
| **Search** | Filter by supplier, customer, number, currency, date and amount range, review state; or search by meaning. |
| **Background jobs** | Uploads return immediately. Processing runs on a queue with live progress, a per-step timeline, reprocessing and one-click retry of failed jobs. Unfinished jobs are re-queued on restart. |

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12+, FastAPI, SQLAlchemy 2, Celery + Redis (or an in-process worker pool) |
| Database | PostgreSQL + pgvector (SQLite for local runs) |
| Extraction | PyMuPDF, RapidOCR (ONNX) + OpenCV, pandas / openpyxl / xlrd, Google Gemini with structured output, rule-based fallback |
| Search | PostgreSQL full-text search, `bge-small-en-v1.5` embeddings (fastembed) |
| Frontend | Next.js 16 (App Router), React 19, Tailwind CSS 4 |
| Quality | 92 automated tests, ruff, ESLint, end-to-end evaluation on a labelled dataset |

## Quick start

### With Docker

```bash
cp .env.example .env
# Fill in POSTGRES_PASSWORD, API_KEYS and FRONTEND_API_KEY (one of API_KEYS).
# Optional: GEMINI_API_KEY (free) to enable AI extraction.
docker compose up --build
```

Web app: http://localhost:3000 · API: http://localhost:8000 (OpenAPI docs at `/docs` outside production).
Both ports are bound to `127.0.0.1`; put a TLS-terminating reverse proxy in front for a shared deployment.

### Without Docker

Requires Python 3.12+ and Node.js 20+. No system packages are needed: OCR runs on ONNX Runtime.

```bash
# API
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows; `source .venv/bin/activate` on macOS/Linux
pip install -e ".[dev]"
cp .env.example .env              # SQLite + in-process worker by default
python -m uvicorn app.main:app --port 8000

# Web app (second terminal)
cd frontend
npm install
cp .env.example .env.local
npm run dev                       # http://localhost:3000
```

### Enabling AI extraction

The system runs without any paid service. For AI extraction, create a free key at
[Google AI Studio](https://aistudio.google.com/apikey) and set `GEMINI_API_KEY` in `backend/.env` (or the
root `.env` for Docker). Requests are paced to `GEMINI_REQUESTS_PER_MINUTE` (default 10) to stay inside the
free tier; a per-minute limit is retried, and a used-up daily quota switches the remaining pages to
rule-based extraction. The sidebar shows which mode is active.

## Tests and evaluation

```bash
cd backend
python -m pytest -q                                   # 92 tests
python -m ruff check .

python ../evaluation/generate_dataset.py              # builds evaluation/dataset/ (33 documents, 46 invoices)
python ../evaluation/run_eval.py --tag llm            # uses the configured extractor
LLM_PROVIDER=heuristic python ../evaluation/run_eval.py --tag heuristic
```

Results are written to `evaluation/results/`. See [test results](docs/test_results.md) and the
[evaluation report](docs/evaluation_report.md).

## API

All endpoints are under `/api/v1` and require an `X-API-Key` header.

```bash
curl -H "X-API-Key: $KEY" -F files=@invoice.pdf -F files=@ledger.xlsx http://localhost:8000/api/v1/documents
curl -H "X-API-Key: $KEY" http://localhost:8000/api/v1/documents/<id>/result
```

<details>
<summary><b>All endpoints</b></summary>

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/documents` | Upload one or more files (multipart field `files`). Returns accepted and rejected files. |
| `GET` | `/documents` | List documents (`status`, `q`, `limit`, `offset`) |
| `GET` | `/documents/{id}` | Document with its invoices, line items and validation issues |
| `GET` | `/documents/{id}/status` | Lightweight status and progress, for polling |
| `GET` | `/documents/{id}/result` | Final extraction result (409 while still processing) |
| `GET` | `/documents/{id}/pages` | Extracted text per page or sheet |
| `GET` | `/documents/{id}/history` | Processing timeline (every step and attempt) |
| `GET` | `/documents/{id}/file` | Original file (served with a restrictive CSP) |
| `POST` | `/documents/{id}/reprocess` | Run the pipeline again |
| `DELETE` | `/documents/{id}` | Delete the document, its file and all derived data |
| `POST` | `/jobs/reprocess-failed` | Re-queue every failed document |
| `GET` | `/invoices` | Keyword search and filters (`q`, `supplier`, `customer`, `invoice_number`, `currency`, `date_from`, `date_to`, `min_total`, `max_total`, `needs_review`) |
| `GET` | `/invoices/{id}` | Invoice detail with its correction history |
| `PATCH` | `/invoices/{id}` | Manual correction (audited, re-validated); `mark_reviewed: true` approves |
| `GET` | `/search/semantic?q=` | Semantic search over page text and invoice summaries |
| `POST` | `/cross-verifications` | Compare two documents |
| `GET` | `/cross-verifications/{id}` | Stored comparison |
| `GET` | `/stats` | Dashboard figures |

</details>

<details>
<summary><b>Configuration</b></summary>

Backend settings are read from environment variables (or `backend/.env`):

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/docintel.db` | SQLAlchemy URL; use `postgresql+psycopg://…` in production |
| `API_KEYS` | — | Comma-separated accepted keys. Required when `ENVIRONMENT=production`. |
| `QUEUE_BACKEND` | `thread` | `thread` (in-process pool) or `celery` (with `REDIS_URL`) |
| `LLM_PROVIDER` | `auto` | `auto`, `gemini` or `heuristic` |
| `GEMINI_API_KEY` | — | Enables extraction with Google Gemini (free key) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model used for extraction |
| `GEMINI_REQUESTS_PER_MINUTE` | `10` | Pacing for the free tier |
| `PROMPT_DIR` | `backend/prompts` | Folder with the production extraction prompt (kept out of the repository); a baseline prompt is used when it is absent |
| `EMBEDDING_BACKEND` | `fastembed` | `fastembed` or `hash` (offline fallback) |
| `MAX_UPLOAD_MB` | `50` | Per-file size limit |
| `RATE_LIMIT_PER_MINUTE` | `240` | Per API key / client IP |

</details>

<details>
<summary><b>Project layout</b></summary>

```
backend/
  app/
    api/routes/      REST endpoints
    core/            settings, security, storage, logging
    db/              models and session management
    processing/      file detection, PDF / image / spreadsheet parsing, OCR
    extraction/      LLM and rule-based extraction, normalisation, prompts
    validation/      business rules, duplicate detection, cross-verification
    search/          embeddings, keyword and semantic search
    workers/         pipeline, queue, Celery app
  tests/
frontend/            Next.js web app
evaluation/          dataset generator, evaluation runner, results
docs/                architecture, schema, evaluation, tests, prompts, AI disclosure
deploy/huggingface/  single-container image
```

</details>

<details>
<summary><b>Single-container deployment</b></summary>

`deploy/huggingface/` packages the API and the web app into one image (the API listens only on
127.0.0.1; the web app is the only public port). It refuses to start unless `APP_USERNAME` and
`APP_PASSWORD` are set, and generates the internal API key at start-up. `push_space.py` uploads a clean
build context (no `.env` files, data or build output) to a Hugging Face Space. Docker Spaces need a
Hugging Face PRO plan; the same image runs on any container host that sets those variables and
`GEMINI_API_KEY`.

</details>

## Documentation

| Document | Contents |
|---|---|
| [Architecture](docs/architecture.md) | System diagram, processing pipeline, design decisions, security model |
| [Database schema](docs/database_schema.md) | Entity-relationship diagram and table reference |
| [Evaluation report](docs/evaluation_report.md) | Accuracy, failure handling and performance measurements |
| [Test results](docs/test_results.md) | Automated test suite and latest results |
| [AI prompts](docs/ai_prompts.md) | How the extraction prompt and output schema are designed |
| [AI disclosure](docs/ai_disclosure.md) | How AI tools were used to build this project |

## Known limitations

- The evaluation dataset is synthetic (generated, with known ground truth). It covers the required
  formats and failure modes, but real supplier documents are more varied.
- Handwritten documents are out of scope for the bundled OCR model.
- The schema is created with `create_all` at start-up; a production rollout should add Alembic migrations.
- Authentication is API-key based (plus optional Basic auth on the web app). Multi-user accounts and
  roles would be the next step for a shared deployment.
