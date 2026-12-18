# Test results

Backend test suite ([`backend/tests/`](../backend/tests/)), run with `python -m pytest -v` from `backend/`.

| | |
|---|---|
| Date | 2026-12-19 |
| Environment | Windows 11, Python 3.13.14 |
| Result | **92 passed, 0 failed** (about 25 s) |
| Static analysis | `ruff check`: no issues; `ruff format`: clean |
| Frontend | `tsc --noEmit`, `eslint` and `next build`: no errors |

The tests use real files generated at test time (PDFs with and without a text layer, rendered invoice images, multi-frame TIFFs, XLSX/XLS/CSV, truncated, encrypted and malformed files) and run the real pipeline through the HTTP API. Only the LLM is mocked, so the suite runs offline and is deterministic.

## Summary by module

| Module | Tests | Covers |
|---|---|---|
| `test_api.py` | 17 | End-to-end through HTTP: auth, security headers, multi-file upload and rejection, background processing, results, reprocessing failed jobs, corrections and re-validation, duplicates across documents, keyword and semantic search, cross-verification, safe file download, rate-limit bucketing, request body size limit, duplicate-job protection |
| `test_extraction.py` | 38 | Normalisation (amounts, dates, currency), LLM response handling (mocked Gemini client: schema, retries, quotas, bad keys, truncation, blocked prompts), provider selection, rule-based and spreadsheet extraction, segmentation |
| `test_processing.py` | 27 | Content-based type detection (and spoofed extensions), digital and scanned PDFs, encrypted and corrupted files, image OCR, multi-frame TIFF, low-resolution upscaling, XLSX/XLS/CSV parsing |
| `test_validation.py` | 10 | Missing fields, arithmetic consistency with tolerances, line items, invalid amounts and dates, uncertainty warnings, cross-verification field comparison |

## Full list

### `test_api.py`

- `test_health_is_public` ✔
- `test_requires_api_key` ✔
- `test_security_headers` ✔
- `test_upload_process_and_result` ✔
- `test_multi_file_upload_with_rejections` ✔
- `test_all_rejected_returns_422` ✔
- `test_spreadsheet_upload` ✔
- `test_corrupted_file_fails_and_can_be_reprocessed` ✔
- `test_inconsistent_invoice_is_flagged_then_corrected` ✔
- `test_correction_validation` ✔
- `test_duplicate_invoices_flagged_on_both_sides` ✔
- `test_keyword_and_semantic_search` ✔
- `test_cross_verification` ✔
- `test_not_found_and_stats` ✔
- `test_file_download_has_safe_headers` ✔
- `test_rate_limit_bucket_ignores_invalid_keys` ✔
- `test_request_body_limit` ✔

### `test_extraction.py`

- `test_parse_amount[1,234.56-expected0]` ✔
- `test_parse_amount[1.234,56-expected1]` ✔
- `test_parse_amount[$ 99-expected2]` ✔
- `test_parse_amount[(45.10)-expected3]` ✔
- `test_parse_amount[EUR 12,50-expected4]` ✔
- `test_parse_amount[1500-expected5]` ✔
- `test_parse_amount[1 234.00-expected6]` ✔
- `test_parse_amount[abc-None]` ✔
- `test_parse_amount[-None]` ✔
- `test_parse_amount[None-None]` ✔
- `test_parse_amount[nan-None]` ✔
- `test_parse_date[2025-03-14-2025-03-14-False]` ✔
- `test_parse_date[14 March 2025-2025-03-14-False]` ✔
- `test_parse_date[Mar 14, 2025-2025-03-14-False]` ✔
- `test_parse_date[14/03/2025-2025-03-14-False]` ✔
- `test_parse_date[03/04/2025-2025-04-03-True]` ✔
- `test_parse_date[31st January 2025-2025-01-31-False]` ✔
- `test_parse_date[not a date-None-False]` ✔
- `test_currency_normalisation` ✔
- `test_heuristic_extracts_labelled_fields` ✔
- `test_heuristic_never_invents_missing_values` ✔
- `test_llm_extraction_parses_and_keeps_nulls` ✔
- `test_llm_ambiguous_date_is_marked_uncertain` ✔
- `test_llm_refusal_raises` ✔
- `test_llm_failure_falls_back_to_rules` ✔
- `test_llm_fatal_error_stops_further_calls` ✔
- `test_gemini_extraction_uses_schema_and_system_prompt` ✔
- `test_gemini_retries_per_minute_limit_then_succeeds` ✔
- `test_gemini_daily_quota_is_fatal` ✔
- `test_gemini_model_without_free_quota_is_fatal` ✔
- `test_gemini_bad_key_is_fatal` ✔
- `test_gemini_truncated_answer_raises` ✔
- `test_auto_provider_prefers_configured_key` ✔
- `test_segmentation_splits_on_new_invoice_number` ✔
- `test_segmentation_caps_size` ✔
- `test_column_mapping_prefers_exact_aliases` ✔
- `test_spreadsheet_groups_line_items_by_invoice` ✔
- `test_spreadsheet_without_invoice_columns_is_not_mapped` ✔

### `test_processing.py`

- `test_detect_supported[%PDF-1.7\n-a.pdf-pdf]` ✔
- `test_detect_supported[\x89PNG\r\n\x1a\n....-a.png-png]` ✔
- `test_detect_supported[\xff\xd8\xff\xe0-photo.JPG-jpeg]` ✔
- `test_detect_supported[II*\x00-scan.tif-tiff]` ✔
- `test_detect_supported[PK\x03\x04-book.xlsx-xlsx]` ✔
- `test_detect_supported[\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1-old.xls-xls]` ✔
- `test_detect_supported[a,b,c\n1,2,3\n-data.csv-csv]` ✔
- `test_detect_rejects[MZ\x90\x00-invoice.pdf]` ✔
- `test_detect_rejects[%PDF-1.7-invoice.exe]` ✔
- `test_detect_rejects[<html><script>-page.png]` ✔
- `test_detect_rejects[\x89PNG\r\n\x1a\n-x.pdf]` ✔
- `test_detect_rejects[\x00\x01\x02binary-data.csv]` ✔
- `test_digital_pdf_multi_page` ✔
- `test_scanned_pdf_uses_ocr` ✔
- `test_progress_callback_reports_every_page` ✔
- `test_corrupted_pdf_fails_cleanly` ✔
- `test_encrypted_pdf_rejected` ✔
- `test_empty_file_rejected` ✔
- `test_image_ocr_png_and_jpeg` ✔
- `test_multi_frame_tiff_reads_every_frame` ✔
- `test_low_resolution_image_is_upscaled_with_warning` ✔
- `test_corrupted_image_fails_cleanly` ✔
- `test_xlsx_multiple_sheets` ✔
- `test_xlsx_header_row_detection` ✔
- `test_csv_semicolon_and_latin1` ✔
- `test_xls_legacy_format` ✔
- `test_corrupted_xlsx_fails_cleanly` ✔

### `test_validation.py`

- `test_consistent_invoice_has_no_issues` ✔
- `test_missing_required_fields` ✔
- `test_total_mismatch_detected` ✔
- `test_rounding_within_tolerance_is_accepted` ✔
- `test_line_items_mismatch_detected` ✔
- `test_line_amount_mismatch_warning` ✔
- `test_negative_tax_and_zero_total` ✔
- `test_future_and_invalid_dates` ✔
- `test_uncertain_fields_produce_review_warnings` ✔
- `test_cross_verify_field_comparison` ✔
