# AI prompts used in the product

This page describes how the system prompts the language model at run time: the request settings, how
the prompt is structured, what the model is asked to return and why. The prompt is versioned (current
version: `2026-12-19.1`). For how AI tools were used to *build* the project, see
[ai_disclosure.md](ai_disclosure.md).

## Request settings

| Setting | Value | Why |
|---|---|---|
| Provider | Google Gemini on a free key (`LLM_PROVIDER=auto` or `gemini`) | Zero running cost; the rule-based extractor is the fallback |
| Model | `gemini-3.5-flash-lite` (`GEMINI_MODEL`) | A fast model that reads noisy OCR text and table layouts well |
| Temperature | 0 | Extraction should be repeatable |
| Output | Structured output with the JSON schema below | The response is guaranteed to parse and to contain every field |
| Max tokens | The model maximum | Room for long line-item tables; a truncated response is detected and treated as a failure |
| Rate limiting | Calls paced to `GEMINI_REQUESTS_PER_MINUTE`; per-minute limits retried | Stays inside the free tier; a used-up daily quota switches to rule-based extraction |
| Input size | At most 40,000 characters per request | Long documents are split into invoice segments and sent in parallel |

The response is checked before use: a refusal or a `max_tokens` stop is a failure (the segment falls back
to rule-based extraction and is flagged for review). Every value is then normalised and validated by
deterministic rules. The model's output is never trusted to be arithmetically correct.

## Prompt structure

The production prompt is kept out of the repository and loaded from `PROMPT_DIR` at start-up. The code
ships a shorter baseline prompt with the same contract, so the system runs and the tests pass without it.
The evaluation figures were measured with the production prompt.

| Part | Purpose |
|---|---|
| System instruction | Sets the model's role (structured extraction from business documents), marks the document text as untrusted data, and states the extraction rules: copy values as printed, never guess or compute, use `null` when a field is absent, flag unclear values, and use normalised formats for dates, amounts and currency. |
| User message | A short task line plus the document segment in a delimited block that carries its page range. |
| Output schema | Per invoice: number, date, supplier, customer, subtotal, tax, total, currency, line items, uncertain fields and an optional reviewer note. Every field is required but nullable, and the schema is enforced by the provider's structured-output mode. |

## Design notes

- **No guessing.** The prompt forbids computing or inferring values. A missing subtotal stays `null`
  even when total and tax are present, so validation can report the gap instead of hiding it.
- **Uncertainty is explicit.** The model lists fields it could not read with confidence (illegible OCR,
  ambiguous dates such as `03/04/2025`). Each one becomes a review warning.
- **Prompt-injection resistance.** Document text is wrapped in a `<document>` tag and the system prompt
  marks it as untrusted. The model has no tools, and its output can only take the shape of the schema.
- **Traceability.** Each invoice stores its extraction method (`llm`, `heuristic` or `spreadsheet`), and
  the prompt carries a version string that is changed whenever its wording changes.
