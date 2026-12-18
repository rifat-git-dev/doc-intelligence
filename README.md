# DocIntel — AI-Powered Document Intelligence

DocIntel turns a mixed pile of financial paperwork (digital and scanned PDFs, phone photos, TIFF scans,
Excel workbooks and CSV exports) into validated, searchable invoice data.

Each upload is read (text layer or OCR), its invoices extracted into a strict JSON schema by a language
model, checked by deterministic validation rules, and indexed for keyword and semantic search. Anything
the system is not sure about goes to a review queue, where a person can correct it. Every correction
is audited and re-validated.

| | |
|---|---|
| **Backend** | Python 3.12+, FastAPI, SQLAlchemy 2, PostgreSQL + pgvector (SQLite for local runs), Celery + Redis (or an in-process worker pool) |
| **Extraction** | PyMuPDF, RapidOCR (ONNX) + OpenCV preprocessing, pandas/openpyxl/xlrd, an LLM with JSON-schema structured output (Google Gemini on a free key), rule-based fallback |
| **Search** | PostgreSQL full-text search + `bge-small-en-v1.5` embeddings (fastembed) in pgvector |
| **Frontend** | Next.js 16 (App Router), React 19, Tailwind CSS 4 |
| **Quality** | 92 automated tests, ruff, ESLint, end-to-end evaluation on a labelled dataset |

## Documentation

| Document | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | System diagram, processing pipeline, design decisions, security model |
| [docs/database_schema.md](docs/database_schema.md) | Entity-relationship diagram and table reference |
| [docs/evaluation_report.md](docs/evaluation_report.md) | Accuracy, failure handling and performance measurements |
| [docs/test_results.md](docs/test_results.md) | Automated test suite and latest results |
| [docs/ai_prompts.md](docs/ai_prompts.md) | The extraction prompts and output schema used in the product |
| [docs/ai_disclosure.md](docs/ai_disclosure.md) | How AI tools were used to build this project |

## Measured results

On a labelled set of 33 documents (46 invoices across digital and scanned PDFs, photos, TIFF, XLSX,
XLS, CSV and corrupted files), with Gemini `gemini-3.5-flash-lite` on a free key:

| Field accuracy | Exact match | Line-item recall | Validation rule recall | Failure handling |
|---|---|---|---|---|
| 96.7 % | 89.1 % | 95.9 % | 100 % | 100 % |

The rule-based fallback (no API key) reaches 92.7 % field accuracy. Method, per-type results and
limitations: [docs/evaluation_report.md](docs/evaluation_report.md).

## Features

- **Any input format:** PDF (digital, scanned, mixed, password-protected detection, thousands of pages),
  JPG/PNG, multi-page TIFF, XLSX (all sheets), XLS and CSV (encoding detection). Files are identified by
  their content (magic bytes), not by their extension.
- **Robust OCR:** pages without a usable text layer are rendered and OCR'd. Blurry, dark or low-contrast
  images are detected and enhanced, and a warning is recorded on the document.
- **Corrupted files:** truncated or damaged files are either repaired (and flagged for review) or rejected
  with a clear reason. They never crash a worker.
- **LLM extraction without guessing:** the model fills a JSON schema in which every field is nullable.
  The prompt forbids inference, and the model must list the fields it is unsure about. A multi-invoice
  PDF is split into segments and extracted in parallel. Spreadsheets with recognisable columns are mapped
  directly without an LLM call.
- **Validation:** missing required fields, invalid or implausible amounts, invalid or future dates,
  subtotal + tax = total, line items vs subtotal, quantity × unit price = amount, duplicate invoices
  across documents, and low-confidence readings. Errors and warnings route the invoice to manual review.
- **Human in the loop:** an inline editor with a live arithmetic check, per-field confidence, a full
  correction history, and an approval step that is refused while errors remain.
- **Cross-verification:** compare a PDF against another PDF or a spreadsheet export, invoice by invoice
  and field by field (amount tolerance, legal-suffix-aware name matching).
- **Search:** filter by supplier, customer, number, currency, date range, amount range and review state,
  or search by meaning ("IT support billed to a clinic").
- **Background jobs:** uploads return immediately. Processing runs on a queue (Celery with late
  acknowledgement, so a crashed worker's job is redelivered) with live progress, a per-step timeline,
  re-processing and one-click retry of all failed jobs. Unfinished jobs are re-queued on restart, and
  transient LLM errors are retried by the API client before falling back to rule-based extraction.

## Quick start (Docker)

```bash
cp .env.example .env
# Fill in POSTGRES_PASSWORD, API_KEYS and FRONTEND_API_KEY (one of API_KEYS).
# Optional: GEMINI_API_KEY (free) to enable LLM extraction.
docker compose up --build
```

- Web app: http://localhost:3000
- API: http://localhost:8000 (OpenAPI docs at `/docs` when `ENVIRONMENT` is not `production`)

Both ports are bound to `127.0.0.1` only. Put a TLS-terminating reverse proxy in front for any shared deployment.

## Local development (no Docker)

Requirements: Python 3.12+ and Node.js 20+. No system packages are needed: OCR runs on ONNX Runtime.

```bash
# API
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows; use `source .venv/bin/activate` on macOS/Linux
pip install -e ".[dev]"
cp .env.example .env              # SQLite + in-process worker by default
python -m uvicorn app.main:app --port 8000

# Web app (second terminal)
cd frontend
npm install
cp .env.example .env.local
npm run dev                       # http://localhost:3000
```

### Enabling LLM extraction

The system runs without any paid service. For AI extraction, create a key at
[Google AI Studio](https://aistudio.google.com/apikey) and set `GEMINI_API_KEY` in `backend/.env` (or in the
root `.env` for Docker). Requests are paced to `GEMINI_REQUESTS_PER_MINUTE` (default 10) so the free tier's
limits are respected; a per-minute limit is retried, and a used-up daily quota switches the remaining pages
to rule-based extraction. A project without billing enabled cannot be charged.

With `LLM_PROVIDER=auto` (the default) the system uses Gemini when a key is present and the rule-based
extractor otherwise. The sidebar of the web app shows which mode is active.

## Running the tests and the evaluation

```bash
cd backend
python -m pytest -q                                   # 92 tests
python -m ruff check .

python ../evaluation/generate_dataset.py              # builds evaluation/dataset/ (33 documents, 46 invoices)
python ../evaluation/run_eval.py --tag llm            # uses the configured extractor
LLM_PROVIDER=heuristic python ../evaluation/run_eval.py --tag heuristic
```

Results are written to `evaluation/results/`. See [docs/evaluation_report.md](docs/evaluation_report.md).

## API overview

All endpoints are under `/api/v1` and require an `X-API-Key` header.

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

Example:

```bash
curl -H "X-API-Key: $KEY" -F files=@invoice.pdf -F files=@ledger.xlsx http://localhost:8000/api/v1/documents
curl -H "X-API-Key: $KEY" http://localhost:8000/api/v1/documents/<id>/result
```

## Configuration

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

## Project layout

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
deploy/huggingface/  single-container image for a Hugging Face Space
```

### Single-container deployment

`deploy/huggingface/` packages the API and the web app into one image (the API listens only on
127.0.0.1; the web app is the only public port). It refuses to start unless `APP_USERNAME` and
`APP_PASSWORD` are set, and generates the internal API key at start-up. `push_space.py` uploads a clean
build context (no `.env` files, data or build output) to a Hugging Face Space. Docker Spaces need a
Hugging Face PRO plan; the same image runs on any container host that sets those variables and
`GEMINI_API_KEY`.

## Known limitations

- The evaluation dataset is synthetic (generated, with known ground truth). It covers the required
  formats and failure modes, but real supplier documents are more varied.
- Handwritten documents are out of scope for the bundled OCR model.
- The schema is created with `create_all` at start-up. A production rollout should add Alembic migrations.
- Authentication is API-key based (plus optional Basic auth on the web app). Multi-user accounts and
  roles would be the next step for a shared deployment.
