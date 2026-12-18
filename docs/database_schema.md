# Database schema

PostgreSQL 17 with the `pgvector` extension in production, SQLite for local development and tests. The
models live in [`backend/app/db/models.py`](../backend/app/db/models.py). Primary keys exposed through the
API are UUIDs, and every child table cascades on delete from its parent.

```mermaid
erDiagram
    documents ||--o{ document_pages : "has"
    documents ||--o{ invoices : "contains"
    documents ||--o{ processing_events : "logs"
    documents ||--o{ chunks : "indexed as"
    invoices ||--o{ line_items : "has"
    invoices ||--o{ validation_issues : "flagged by"
    invoices ||--o{ corrections : "edited by"
    invoices |o--o{ chunks : "summarised as"
    documents ||--o{ cross_verifications : "left / right"

    documents {
        uuid id PK
        string original_filename
        string stored_filename UK
        string file_type
        string sha256
        uuid duplicate_of
        string status
        string stage
        int progress
        json warnings
        int attempts
        int page_count
        int ocr_pages
        int processing_ms
        timestamptz created_at
    }
    invoices {
        uuid id PK
        uuid document_id FK
        string invoice_number
        date invoice_date
        string supplier_name
        string customer_name
        numeric subtotal
        numeric tax
        numeric total
        char3 currency
        json field_confidence
        json uncertain_fields
        string extraction_method
        bool needs_review
        bool is_corrected
        timestamptz reviewed_at
    }
    line_items {
        int id PK
        uuid invoice_id FK
        int position
        text description
        numeric quantity
        numeric unit_price
        numeric amount
    }
    validation_issues {
        int id PK
        uuid invoice_id FK
        string rule
        string field
        string severity
        text message
    }
    corrections {
        int id PK
        uuid invoice_id FK
        string field
        text old_value
        text new_value
        string corrected_by
        timestamptz created_at
    }
    chunks {
        int id PK
        uuid document_id FK
        uuid invoice_id FK
        string kind
        text text
        vector384 embedding
    }
```

## Tables

### `documents`
One row per uploaded file.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | Primary key |
| `original_filename` | varchar(255) | As uploaded (sanitised) |
| `stored_filename` | varchar(64), unique | Random name on disk; never derived from user input |
| `file_type`, `mime_type` | varchar | Detected from file content |
| `size_bytes` | int | |
| `sha256` | char(64), indexed | Detects re-uploads of the same file (`duplicate_of`) |
| `status` | varchar, indexed | `queued` → `processing` → `completed` / `needs_review` / `failed` |
| `stage`, `progress` | varchar, int | Live progress for the UI |
| `error_message` | text | User-safe failure reason |
| `warnings` | JSON | Processing notes (OCR used, image enhanced, file repaired, LLM fallback, …) |
| `attempts` | int | Incremented on every processing run |
| `page_count`, `sheet_count`, `ocr_pages` | int | |
| `processing_ms` | int | End-to-end processing time of the last run |
| `created_at`, `updated_at`, `completed_at` | timestamptz | `created_at` indexed |

### `document_pages`
Extracted text per PDF page, image frame or spreadsheet sheet: `page_number`, `sheet_name`, `text`,
`method` (`digital` / `ocr` / `spreadsheet`), `ocr_confidence`.

### `invoices`
One row per invoice found in a document (a PDF may contain many).

| Column | Type | Notes |
|---|---|---|
| `invoice_number`, `invoice_date` (ISO), `supplier_name`, `customer_name` | | Extracted values; `null` when absent |
| `subtotal`, `tax`, `total` | numeric(18,2) | Exact decimal arithmetic; `total` indexed |
| `currency` | char(3) | ISO 4217 |
| `invoice_number_norm`, `supplier_name_norm` | varchar | Normalised keys; composite index used for duplicate detection |
| `source_pages`, `source_sheet` | JSON, varchar | Where in the document the invoice came from |
| `field_confidence` | JSON | Per-field confidence (0–1) |
| `uncertain_fields` | JSON | Fields the extractor marked as uncertain |
| `extraction_method` | varchar | `llm`, `heuristic` or `spreadsheet` |
| `needs_review`, `is_corrected`, `reviewed_at` | | Review workflow state; `needs_review` indexed |

### `line_items`
`position`, `description`, `quantity` numeric(18,4), `unit_price` numeric(18,4), `amount` numeric(18,2).

### `validation_issues`
Result of the latest validation run: `rule`, `field`, `severity` (`error` / `warning` / `info`), `message`.
Replaced on every re-validation.

### `corrections`
Append-only audit trail of manual edits: `field`, `old_value`, `new_value`, `corrected_by` (a key
fingerprint, never the key itself), `created_at`.

### `processing_events`
One row per pipeline step and attempt: `step`, `status` (`started` / `succeeded` / `failed` / `skipped`),
`duration_ms`, `message`. Shown as the document timeline.

### `chunks`
Search index: page text and invoice summaries (`kind`), with a 384-dimension embedding
(`vector(384)` on PostgreSQL, JSON on SQLite).

### `cross_verifications`
Stored comparisons between two documents: `left_document_id`, `right_document_id`, `summary` (counts),
`results` (per-invoice status and field mismatches).

## Indexes created on PostgreSQL

| Index | Purpose |
|---|---|
| B-tree on `documents.status`, `documents.created_at`, `documents.sha256` | List filters and duplicate-file lookup |
| B-tree on `invoices(invoice_number_norm, supplier_name_norm)` | Duplicate detection |
| B-tree on `invoices.invoice_date`, `invoices.total`, `invoices.needs_review` | Search filters and the review queue |
| GIN on `to_tsvector('simple', document_pages.text)` | Keyword full-text search over document text |
| HNSW on `chunks.embedding` (`vector_cosine_ops`) | Semantic nearest-neighbour search |
