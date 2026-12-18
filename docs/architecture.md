# Architecture

## System overview

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| W[Next.js web app]
    W -->|/api/proxy/*<br/>allow-listed paths<br/>+ server-held API key| A[FastAPI API]
    A -->|metadata, results| DB[(PostgreSQL<br/>+ pgvector)]
    A -->|original files| FS[(File storage)]
    A -->|enqueue job| Q[(Redis queue)]
    Q --> WK[Celery workers]
    WK --> P[Processing pipeline]
    P --> FS
    P -->|structured extraction| LLM[LLM API: Gemini]
    P --> DB
```

| Component | Responsibility |
|---|---|
| **Web app** (Next.js) | UI. All API calls go through a server-side proxy route that adds the API key, so no secret is ever sent to the browser. Optional Basic-auth gate for the whole app. |
| **API** (FastAPI) | Upload intake and validation, read/query endpoints, corrections, search, cross-verification. Never does heavy work in the request. |
| **Workers** (Celery, or an in-process thread pool for local runs) | Run the processing pipeline. Stateless; scale horizontally. |
| **PostgreSQL + pgvector** | Documents, pages, invoices, line items, issues, corrections, processing events, search chunks with embeddings. Full-text (GIN) and vector (HNSW) indexes. |
| **File storage** | Original uploads under random names, outside any web root. A local volume here; swappable for object storage. |
| **LLM API** | Structured extraction (JSON schema output) through Google Gemini (free key). Optional: without a key the rule-based extractor is used. |

## Processing pipeline

```mermaid
flowchart TD
    UP[Upload] --> V{Intake checks}
    V -->|bad type, too large,<br/>empty, too many files| R[Rejected with reason]
    V -->|ok| S[Store file, SHA-256,<br/>flag exact duplicates] --> J[Queue job]
    J --> D[Detect type from magic bytes]
    D --> PDF[PDF: text layer per page<br/>OCR for pages under 25 chars]
    D --> IMG[Image / TIFF: quality checks,<br/>enhance, OCR every frame]
    D --> SS[XLSX / XLS / CSV: every sheet,<br/>header detection]
    PDF --> X
    IMG --> X
    SS --> X
    X{Extraction} -->|recognised columns| M[Spreadsheet column mapping]
    X -->|text| SEG[Split into invoice segments] --> L[LLM, parallel per segment]
    L -->|error or no key| H[Rule-based extractor]
    M --> N[Normalise: dates, amounts,<br/>currency, names]
    L --> N
    H --> N
    N --> VAL[Validation rules + duplicates]
    VAL --> IDX[Chunk + embed for search]
    IDX --> ST{Any errors<br/>or warnings?}
    ST -->|yes| NR[Needs review]
    ST -->|no| OK[Completed]
```

Each step writes a `processing_events` row (step, status, duration, message, attempt), which is shown as
the document timeline in the UI. Progress is written to the `documents` row, throttled so that a large
PDF does not cause a database write per page.

### Why these choices

- **Text layer first, OCR only where needed.** Most business PDFs are digital. Extracting their text is
  about 100x faster and more accurate than OCR, so OCR runs per page only when a page has fewer than
  25 characters of text. Mixed PDFs (a scanned page inside a digital file) are handled correctly.
- **RapidOCR on ONNX Runtime** instead of Tesseract: no system binary to install, the same results on
  every OS, and better accuracy on low-quality photos. OpenCV preprocessing (upscaling, contrast
  enhancement, denoising) only runs on images that fail the blur/contrast checks, so clean scans stay fast.
- **Spreadsheets skip the LLM when possible.** Columns are mapped through an alias table (`Invoice No`,
  `Inv #`, `Bill Number`, …) and rows are grouped by invoice number. This is deterministic, free, and
  exact. The LLM is used only for sheets whose layout cannot be mapped.
- **Structured output with a strict, nullable schema.** The model cannot return free text, every field
  is present, and "not in the document" has one representation: `null`. The model also reports which
  fields it is uncertain about, and those become review warnings.
- **The LLM never decides whether an invoice is correct.** Arithmetic and consistency are checked by
  deterministic code using `Decimal`, with explicit tolerances. This keeps the checks testable and
  explainable to an accountant.
- **Segmenting long documents.** A PDF with many invoices is split at invoice-number boundaries (and
  capped by size), and segments are extracted concurrently. This bounds latency and cost, and keeps one
  bad segment from failing the whole document.
- **Graceful degradation.** If the LLM call fails for a segment, that segment falls back to the
  rule-based extractor and the invoice is flagged. After an authentication or permission error, the LLM is
  not called again for that document. If the embedding model cannot load, search falls back to a
  hashing embedder.
- **Idempotent, exclusive jobs.** A worker claims a document with a conditional update (`queued` →
  `processing`), so a duplicate message cannot run the same job twice in parallel; a message redelivered
  after a worker crash may take the document over. Re-processing deletes earlier derived data inside the
  job, so every run produces exactly one result set.

## Validation rules

| Rule | Severity | Check |
|---|---|---|
| `missing_field` | error | Invoice number, date, supplier or total is missing |
| `missing_field` | warning | Customer or currency is missing |
| `invalid_amount` | error / warning | Implausibly large values, negative tax, zero or negative total, tax above subtotal, unusual tax rate, negative quantities |
| `invalid_date` | error / warning | Unparseable date, date in the future, or a date before 2000 |
| `total_mismatch` | error | subtotal + tax ≠ total (tolerance: max(0.02, 0.1 %)) |
| `line_items_mismatch` | error | Sum of line amounts ≠ subtotal (or ≠ total when there is no subtotal) |
| `line_amount_mismatch` | warning | quantity × unit price ≠ line amount |
| `line_items_incomplete` | warning | Some line items have no amount |
| `duplicate_invoice` | warning | Same normalised invoice number and supplier in another invoice |
| `low_confidence` | warning / info | Field reported as uncertain by the model, or extracted by the rule-based fallback |

An invoice with any error or warning is marked `needs_review`. A reviewer can correct it (each change is
stored in `corrections` and the invoice is re-validated), then approve it. Approval is refused while
errors remain.

## Security model

| Threat | Mitigation |
|---|---|
| Unauthorised API access | API key per client (`X-API-Key`), compared in constant time. In production, a server with no keys configured rejects every request (503) instead of running open. |
| Secret exposure in the browser | The web app calls its own `/api/proxy` route; the key stays on the server. The proxy forwards only allow-listed path roots and segments and a fixed set of headers. |
| Cross-site request forgery | The proxy rejects state-changing requests whose `Origin` / `Sec-Fetch-Site` shows they came from another site. |
| Abuse / brute force | Rate limiting per valid key (and per forwarded client IP) and per IP for unauthenticated requests, so random keys cannot bypass it; limits on request body size (enforced while streaming, before multipart parsing), per-file size, files per request, PDF pages, image pixels and spreadsheet rows. |
| Malicious files | Type detected from magic bytes and checked against the extension; decompression-bomb guards for images and XLSX; PDF parsing errors contained per page; files stored under random names with a path-traversal guard. |
| Stored XSS through uploaded files | Originals are served with `X-Content-Type-Options: nosniff` and a restrictive `Content-Security-Policy`; images are sandboxed; spreadsheets are only offered as downloads. |
| Prompt injection inside documents | The system prompt marks document text as untrusted data, the text is wrapped in a delimiter, the output is forced into a JSON schema, and every value is validated by deterministic rules afterwards. The model has no tools. |
| Spreadsheet formulas | Workbooks are read as data only: formulas are never evaluated, and cell values are treated as plain text or numbers. |
| Clickjacking, sniffing, mixed content | CSP with `frame-ancestors 'self'` (scripts limited to the app's own origin; inline scripts are allowed because Next.js bootstraps with them, and a nonce-based policy is the next hardening step), `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, HSTS in production. |
| Information leakage | Unhandled errors return a generic message with a request id; details go to the server log only. OpenAPI docs are disabled in production. |
| Network exposure | Docker ports are bound to `127.0.0.1`; containers run as non-root users. |

## Scaling

- API and workers are stateless and scale independently (`docker compose up --scale worker=4`).
- Throughput is dominated by OCR (CPU) and LLM latency (I/O). Workers run segment extraction concurrently
  (`LLM_CONCURRENCY`), and OCR runs only on pages that need it.
- For very large volumes: move file storage to S3-compatible object storage, use the Message Batches API
  for non-urgent extraction (lower cost), and partition `chunks` by month.
