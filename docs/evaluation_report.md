# Evaluation report

## Method

**Dataset.** [`evaluation/generate_dataset.py`](../evaluation/generate_dataset.py) produces 33 documents
containing 46 labelled invoices, with exact ground truth for every field and line item. It is deterministic
(fixed seed), so results can be reproduced.

| Type | Documents | What it exercises |
|---|---|---|
| Digital PDF | 14 | Different layouts, currencies (USD, EUR, GBP) and date formats. Includes 2 invoices with deliberate arithmetic errors and an exact duplicate pair. |
| Multi-invoice PDF | 1 | 6 invoices in one file; segmentation |
| Scanned PDF | 6 | Image-only pages: rotation, blur, noise and JPEG artefacts |
| Photo (JPG / PNG) | 4 | Camera-style images |
| Poor-quality photo | 1 | Low resolution with heavy blur |
| Multi-page TIFF | 1 | 2 invoices, one per frame |
| XLSX | 1 | Cover sheet plus an invoice sheet with line items; several invoices per sheet |
| XLS | 1 | Legacy Excel format |
| CSV | 1 | 4 invoices, one row per line item |
| Corrupted | 3 | Truncated PDF, PDF with a destroyed header, random bytes named `.xlsx` |

**Procedure.** [`evaluation/run_eval.py`](../evaluation/run_eval.py) uploads every file through the real
REST API, waits for the background job, and reads the result endpoint. The measured numbers therefore
include intake, parsing, OCR, extraction, validation and indexing. Extracted invoices are paired with
the labelled ones by best field agreement. Amounts match within 0.01, and text is compared
case-insensitively after collapsing whitespace.

**Metrics.**

| Metric | Definition |
|---|---|
| Field accuracy | Share of the 8 header fields (number, date, supplier, customer, subtotal, tax, total, currency) that are correct, over all labelled invoices |
| Invoice detection | Share of labelled invoices that were found at all |
| Exact match | Share of invoices with all 8 header fields correct |
| Line-item recall | Share of labelled line items found with the correct amount |
| Validation rule recall | Share of deliberately planted errors that the expected rule flagged |
| False error flags | Correctly extracted, error-free invoices that still received an `error`-severity issue |
| Document success | Valid documents that finished as `completed` or `needs_review` |
| Failure handling | Corrupted documents that were rejected cleanly or flagged for review, with no crash |

## Results

Both extractors were run on the same 33 documents on 2026-12-19 (Windows 11, 12-core laptop CPU, no
GPU; embeddings `bge-small-en-v1.5`):

- **LLM**: Google Gemini `gemini-3.5-flash-lite` on a free API key, structured JSON output, with the
  production prompt (see [ai_prompts.md](ai_prompts.md)). Raw output:
  [`metrics_llm.json`](../evaluation/results/metrics_llm.json),
  [`per_document_llm.json`](../evaluation/results/per_document_llm.json).
- **Rule-based** fallback, no model. Raw output:
  [`metrics_heuristic.json`](../evaluation/results/metrics_heuristic.json),
  [`per_document_heuristic.json`](../evaluation/results/per_document_heuristic.json).

### Comparison

| Metric | LLM (Gemini) | Rule-based |
|---|---|---|
| Field accuracy | **96.7 %** | 92.7 % |
| Invoice detection | 97.8 % (45 / 46) | 97.8 % (45 / 46) |
| Exact match (all 8 fields) | **89.1 %** | 76.1 % |
| Line-item recall | **95.9 %** | 65.1 % |
| Validation rule recall | 100 % | 100 % |
| False error flags on correct invoices | 3 / 37 | 1 / 31 |
| Document success rate | 100 % (30 / 30) | 100 % (30 / 30) |
| Failure handling | 100 % (3 / 3) | 100 % (3 / 3) |
| Valid documents sent to review | **9 / 30** | 24 / 30 |
| Median time per document | 11.8 s | 0.4 s |
| Whole batch | 222 s | 28 s |

| Field accuracy by type | LLM (Gemini) | Rule-based |
|---|---|---|
| Digital PDF | 100 % | 100 % |
| Multi-invoice PDF | 100 % | 100 % |
| Spreadsheets (XLSX, XLS, CSV) | 100 % | 100 % |
| Scanned PDF | **97.9 %** | 85.4 % |
| Multi-page TIFF | **93.8 %** | 87.5 % |
| Photo | **93.8 %** | 68.8 % |
| Poor-quality photo | 0 % (flagged) | 0 % (flagged) |

| Field accuracy by field | Number | Date | Supplier | Customer | Subtotal | Tax | Total | Currency |
|---|---|---|---|---|---|---|---|---|
| LLM (Gemini) | 95.7 % | 97.8 % | 95.7 % | 97.8 % | 97.8 % | 97.8 % | 97.8 % | 93.5 % |
| Rule-based | 93.5 % | 82.6 % | 95.7 % | 95.7 % | 91.3 % | 97.8 % | 97.8 % | 87.0 % |

**What the LLM changes.** It fixes the rule-based extractor's weak spots on OCR'd documents: dates rise
from 82.6 % to 97.8 %, line items from 65.1 % to 95.9 %, and photos from 68.8 % to 93.8 %. Because the
model reports its own per-field confidence, clean documents no longer go to review just because a
supplier name had no label next to it: the review queue drops from 24 to 9 of 30 valid documents. Of those
9, four contain the planted errors (a wrong total, mismatched line items and the duplicate pair) and one is
the unreadable photo; the other four were flagged by validation or low confidence. Three correctly
extracted invoices received an error-level flag, so the safety net errs on the side of review.

**What it costs.** Time per document rises from 0.4 s to about 12 s. Most of that is not the model: the
free tier allows a limited number of requests per minute, so the client spaces its calls
(`GEMINI_REQUESTS_PER_MINUTE=10`). On a paid tier this setting can be raised and the time is dominated by
OCR and one model call. Spreadsheets do not call the model at all (XLS 0.3 s, XLSX 1.4 s). The 6-invoice
PDF took 55 s because it needs six model calls.

**What it does not change.** The poor-quality photo is unreadable at the character level, so no
extractor can recover it. It is flagged and sent to review in both runs, which is the intended behaviour.
Failure handling and validation are independent of the extractor and stay at 100 %.

The rest of this section gives the detail of the rule-based run, which is the fallback when no API key
is configured.

### Rule-based run: overall

| Metric | Result |
|---|---|
| Field accuracy | **92.7 %** |
| Invoice detection | **97.8 %** (45 / 46) |
| Exact match (all 8 fields) | 76.1 % |
| Line-item recall | 65.1 % |
| Validation rule recall | **100 %** |
| False error flags on correct invoices | 1 / 31 |
| Document success rate | **100 %** (30 / 30 valid documents) |
| Failure handling | **100 %** (3 / 3 corrupted documents) |
| Unexpected failures | 0 % |
| Documents sent to review | 24 / 30 valid documents (see below) |

### Rule-based run: field accuracy by field

| Invoice number | Date | Supplier | Customer | Subtotal | Tax | Total | Currency |
|---|---|---|---|---|---|---|---|
| 93.5 % | 82.6 % | 95.7 % | 95.7 % | 91.3 % | 97.8 % | 97.8 % | 87.0 % |

### Rule-based run: by document type

| Type | Field accuracy | Median processing time |
|---|---|---|
| Digital PDF | 100 % | 129 ms |
| Multi-invoice PDF | 100 % | 614 ms |
| XLSX | 100 % | 1.9 s |
| XLS | 100 % | 399 ms |
| CSV | 100 % | 309 ms |
| Multi-page TIFF | 87.5 % | 5.5 s |
| Scanned PDF | 85.4 % | 3.7 s |
| Photo | 68.8 % | 3.4 s |
| Poor-quality photo | 0 % (detected and flagged) | 2.8 s |
| Corrupted | n/a (all handled) | 66 ms |

### Rule-based run: performance

| | |
|---|---|
| Mean / median / p95 / max per document | 1.6 s / 0.4 s / 4.1 s / 5.5 s |
| Whole batch (33 documents, 2 worker threads) | 28.2 s |

Times exclude the one-time download of the OCR and embedding models (about 30 s on first start).

## Analysis (rule-based run)

**Structured inputs are solved.** Digital PDFs and all spreadsheet formats reach 100 % field accuracy.
Spreadsheets are mapped by column, so they are exact and need no LLM call. The multi-invoice PDF was
segmented correctly into its 6 invoices.

**Validation catches what extraction misses.** Every planted error (totals that do not add up, line items
that do not match the subtotal, the duplicate invoice) was flagged. Only one correctly extracted,
error-free invoice received an error-level flag. Every OCR document with a misread field was routed to
the review queue, so **no incorrect invoice finished as "verified"** in this run: the 6 documents that
completed without review were all extracted with 100 % accuracy.

**OCR quality is the main source of error.** The errors are concentrated in images and scans:

- *Dates (82.6 %)*, *currency (87.0 %)* and *invoice numbers (93.5 %)*: OCR sometimes drops or
  misreads symbols and separators, which breaks the patterns the rule-based extractor relies on. In the
  TIFF, for example, the currency of one invoice and the date of the other were not recovered. In both
  cases the field was left empty and flagged as missing, rather than filled with a wrong value.
- *Line items (65.1 %)*: the rule-based line parser requires a clean "description, quantity, price,
  amount" row. OCR'd tables often merge or split columns.
- *The poor-quality photo* is unreadable at the character level (heavy blur at low resolution). The
  system detects this (blur warning, near-empty OCR text) and sends the document to review instead of
  inventing values. This is the intended behaviour.

**The review rate is high in rule-based mode, by design.** 24 of 30 valid documents went to review,
including 7 digital PDFs whose values were all correct (the other 2 contain planted errors). In each case the reason is a `low_confidence`
warning: when the supplier name is not next to a label such as "From:", the rule-based extractor takes it
from the document header and marks it as uncertain. This trades reviewer time for safety. With the LLM
extractor, uncertainty is reported per field by the model, and the measured review rate drops to 9 of 30
(see the comparison above).

**Failure handling.** The PDF with a destroyed header and the random-bytes `.xlsx` were rejected with a
clear reason ("PDF is corrupted or unreadable", "XLSX file is corrupted"). The
truncated PDF was repaired by the PDF engine; the system records a "file was damaged and repaired"
warning and forces review, because a repaired file may be missing content.

## Reproducing the runs

```bash
cd backend
LLM_PROVIDER=heuristic python ../evaluation/run_eval.py --tag heuristic
python ../evaluation/run_eval.py --tag llm    # needs GEMINI_API_KEY in backend/.env
```

## Threats to validity

- The documents are synthetic. They cover the required formats and failure modes, but real supplier
  invoices have more layout variety, logos, stamps and handwriting. A sample of real (anonymised)
  documents should be labelled before relying on these figures.
- 46 invoices is a small sample: one invoice is about 2 percentage points of detection rate.
- The generator and the rule-based extractor were written by the same team, which favours the
  rule-based numbers on digital documents.
- The LLM figures are from one run of `gemini-3.5-flash-lite` at temperature 0. Hosted models change
  over time, so the run should be repeated before relying on the numbers, and on any model change.
- On the free tier Google may use submitted content to improve its products, which is why only synthetic
  documents were sent. Production use needs a paid tier or a self-hosted model.
