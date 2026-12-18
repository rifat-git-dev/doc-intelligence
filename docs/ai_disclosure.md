# AI-assisted development disclosure

The assessment asks candidates to disclose how AI tools were used. This page describes that use.

## Tools

| Tool | Used for |
|---|---|
| AI coding assistant | Pair programming: architecture, writing code, tests, the evaluation harness and the documentation; running tests and the app; debugging and code review |
| Google Gemini API (free key) | Inside the product, as the invoice extraction model (see [ai_prompts.md](ai_prompts.md)) |

## How the work was split

**Candidate.** Chose to take on the assessment and set the goals and constraints: cover all seven tasks,
build a distinctive and easy-to-use interface, keep it fast and responsive, treat security as a
first-class requirement, and have the result audited and debugged to a senior-engineer standard. Directed
the work and decided what was submitted.

**AI assistant.** Proposed the architecture and technology choices, then wrote most of the code, the
tests, the synthetic dataset generator, the evaluation script and the documentation. It ran the test
suite, the linters, the evaluation and the application in a browser, and fixed the defects it found.
Examples of issues found and fixed this way:

- OCR output lost the spaces between words; a post-processing step now restores them.
- A truncated PDF was silently repaired by the PDF library; repaired files now carry a warning and are
  always sent to review.
- A duplicate found in another document could change that document's status while it was still being
  processed.
- Timestamps read back from SQLite lost their time zone, so the UI showed upload times six hours off.
- The rate limiter could be bypassed by sending random API keys; only valid keys now get their own bucket.

## Development requests

The project was driven by a small number of high-level requests. They are summarised here by intent
(paraphrased, not verbatim):

1. Explain what the assessment is asking for.
2. Design a project structure for the system.
3. Build the complete system end to end with a distinctive, attractive and user-friendly interface that
   is fast, responsive and secure. Take the time needed, audit everything as a senior software engineer
   would, and fix every bug found.
4. Redesign the interface with light and dark modes.
5. Keep the whole project free of cost: use a free LLM API key, keep the repository private.
6. Check that the API key cannot leak and assess the security of the system.
7. Try to host a live demo for free (a Hugging Face Space was prepared; it needs a paid plan, so the
   demo is shown in the recorded walkthrough instead).
8. Simplify the interface so it reads like a plain product: one typeface, plain page titles, no
   decorative labels or badges, and the candidate's own logo.
9. Restyle the interface as a warm, soft tactile design system (raised cards, recessed inputs, obsidian
   navigation), keeping all behaviour unchanged.

Most of the detailed design and implementation decisions were made by the AI assistant within those
requests.

## Verification

Everything reported in this repository was produced by running the code, not estimated:

- the test results in [test_results.md](test_results.md) come from running `pytest`;
- the accuracy and timing figures in [evaluation_report.md](evaluation_report.md) come from running the
  evaluation script;
- the web interface was checked in a browser at desktop and mobile sizes.

The LLM extraction path is covered by tests with a mocked model client, and was evaluated against the
full dataset with a real Gemini key (free tier, synthetic documents only); see the evaluation report.

## Responsibility

<!-- DRAFT written with the AI assistant. Read it, change anything that is not accurate, and remove this
     comment before submitting. -->

I take responsibility for this submission. AI did most of the typing; the decisions about what to
build, what to keep and what to submit were mine.

- **Direction and constraints.** I set the goals: cover all seven tasks, make security and speed
  first-class requirements, keep the project free of cost, use synthetic data only, and keep the
  repository private.
- **Review.** I used the application end to end in the browser (upload, review queue, invoice editor,
  search, cross-verification, light and dark mode, mobile) and asked for changes wherever something
  looked wrong or did not feel like a real product. I read the architecture, schema, evaluation and
  test documents before submitting.
- **Choices I made.** Gemini on a free key as the extraction model; a
  rule-based extractor as the fallback; a private repository; showing the demo as a recording rather
  than paying for hosting; the visual direction and the logo.
- **Verification.** Every number in this repository comes from running the code. I can rerun the
  tests and the evaluation in front of the reviewers.
- **Limits.** I did not write most of the code by hand. I can explain how the pipeline works
  (intake, parsing and OCR, extraction, validation, search, cross-verification), why each design
  choice was made, and where the system's known limitations are, and I am ready to walk through any
  part of the code in the interview.
