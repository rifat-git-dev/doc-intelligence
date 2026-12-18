"""Extraction orchestrator: spreadsheet mapping → page segmentation → LLM (or heuristic fallback)."""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from app.config import get_settings
from app.extraction.heuristic import extract_heuristic, find_invoice_number
from app.extraction.llm import ExtractionError, extract_with_llm, llm_available
from app.extraction.normalize import normalize_key
from app.extraction.schema import ExtractedInvoice
from app.extraction.spreadsheet_mapper import invoices_from_table
from app.processing.types import PageText, ParsedDocument

logger = logging.getLogger(__name__)


@dataclass
class Segment:
    pages: list[int]
    text: str


@dataclass
class ExtractionResult:
    invoices: list[ExtractedInvoice] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    method: str = "none"


def segment_pages(pages: list[PageText], max_chars: int) -> list[Segment]:
    """Group consecutive pages into invoice-sized segments.

    A page that shows a different invoice number from the current segment starts a new segment, so a
    1000-page PDF containing hundreds of invoices is split into one segment per invoice. Pages with no
    invoice number (continuations, terms) stay with the invoice before them. Segments are also capped
    by size so every model call stays small.
    """
    segments: list[Segment] = []
    cur_pages: list[int] = []
    cur_texts: list[str] = []
    cur_key: str | None = None
    cur_len = 0

    def flush() -> None:
        nonlocal cur_pages, cur_texts, cur_key, cur_len
        if cur_pages:
            segments.append(Segment(cur_pages, "\n\n".join(cur_texts)))
        cur_pages, cur_texts, cur_key, cur_len = [], [], None, 0

    for page in pages:
        text = page.text.strip()
        if not text:
            continue
        key = normalize_key(find_invoice_number(text))
        new_invoice = bool(cur_pages and key and cur_key and key != cur_key)
        too_big = bool(cur_pages and cur_len + len(text) > max_chars)
        if new_invoice or too_big:
            flush()
        if len(text) > max_chars:  # a single huge page (e.g. a big sheet): split it
            for start in range(0, len(text), max_chars):
                segments.append(Segment([page.page_number], text[start : start + max_chars]))
            continue
        cur_pages.append(page.page_number)
        cur_texts.append(f"--- page {page.page_number} ---\n{text}")
        cur_len += len(text)
        if key and cur_key is None:
            cur_key = key
    flush()
    return segments


def extract_invoices(parsed: ParsedDocument, progress: Callable[[int, int], None] | None = None) -> ExtractionResult:
    settings = get_settings()
    result = ExtractionResult()

    # 1. Structured spreadsheets: map columns directly. Exact values, no model involved.
    if parsed.tables:
        for table in parsed.tables:
            result.invoices.extend(invoices_from_table(table))
        if result.invoices:
            result.method = "spreadsheet"
            return result

    # 2. Free text (PDF, OCR, or spreadsheets without invoice columns)
    segments = segment_pages(parsed.pages, settings.llm_max_segment_chars)
    if not segments:
        result.warnings.append("No text could be extracted from the document")
        return result

    use_llm = llm_available()
    result.method = "llm" if use_llm else "heuristic"
    if not use_llm:
        result.warnings.append("No LLM configured; rule-based extraction was used")

    llm_disabled = threading.Event()  # set after a fatal error so remaining segments skip the API

    def run(segment: Segment) -> tuple[list[ExtractedInvoice], str | None]:
        if use_llm and not llm_disabled.is_set():
            try:
                return extract_with_llm(segment.text, segment.pages), None
            except ExtractionError as exc:
                if exc.fatal:
                    llm_disabled.set()
                logger.warning("LLM extraction failed for pages %s: %s", segment.pages, exc)
                inv = extract_heuristic(segment.text, segment.pages)
                inv.notes = f"LLM extraction failed ({exc}); values come from rule-based fallback."
                return ([inv] if inv.has_content() else []), f"Pages {segment.pages[0]}-{segment.pages[-1]}: {exc}"
        inv = extract_heuristic(segment.text, segment.pages)
        return ([inv] if inv.has_content() else []), None

    workers = settings.llm_concurrency if use_llm else 1
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for invoices, warning in pool.map(run, segments):  # map keeps document order
            result.invoices.extend(invoices)
            if warning:
                result.warnings.append(warning)
            done += 1
            if progress:
                progress(done, len(segments))

    if not result.invoices:
        result.warnings.append("No invoice or receipt data was found in the document")
    return result
