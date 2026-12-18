"""Invoice extraction with a language model, using schema-constrained JSON output.

The model is Google Gemini through the google-genai SDK. It works with a free API key from Google AI
Studio; requests are paced to stay inside the free tier's per-minute limit.

``LLM_PROVIDER=auto`` uses Gemini when a key is configured and falls back to the rule-based extractor
when there is none. The answer goes through the same normalisation as rule-based results.
"""

import json
import logging
import os
import re
import threading
import time

from app.config import get_settings
from app.extraction.normalize import clean_text, normalize_currency, parse_amount, parse_date, to_money
from app.extraction.prompts import SYSTEM_PROMPT, USER_TEMPLATE
from app.extraction.schema import LLM_OUTPUT_SCHEMA, ExtractedInvoice, ExtractedLineItem

logger = logging.getLogger(__name__)

PROVIDERS = ("gemini",)

_clients: dict[str, object] = {}
_client_lock = threading.Lock()


class ExtractionError(Exception):
    """The model call failed or returned an unusable answer. `fatal` errors affect every call (bad key)."""

    def __init__(self, message: str, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


# --------------------------------------------------------------------------- provider selection


def active_provider() -> str | None:
    """The provider extraction will use, or None for rule-based extraction."""
    settings = get_settings()
    choice = settings.llm_provider
    if choice == "heuristic":
        return None
    if choice in PROVIDERS:
        return choice
    if _gemini_key():
        return "gemini"
    return None


def active_model() -> str | None:
    provider = active_provider()
    settings = get_settings()
    return settings.gemini_model if provider == "gemini" else None


def llm_available() -> bool:
    return active_provider() is not None


def _gemini_key() -> str | None:
    settings = get_settings()
    return settings.gemini_api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


# --------------------------------------------------------------------------- shared output handling


def _to_invoice(raw: dict, pages: list[int]) -> ExtractedInvoice:
    uncertain = [f for f in raw.get("uncertain_fields") or [] if isinstance(f, str)]
    iso_date, ambiguous = parse_date(raw.get("invoice_date"))
    if ambiguous and "invoice_date" not in uncertain:
        uncertain.append("invoice_date")
    if raw.get("invoice_date") and iso_date is None and "invoice_date" not in uncertain:
        uncertain.append("invoice_date")

    items = []
    for li in raw.get("line_items") or []:
        if not isinstance(li, dict):
            continue
        item = ExtractedLineItem(
            description=clean_text(li.get("description")),
            quantity=parse_amount(li.get("quantity")),
            unit_price=parse_amount(li.get("unit_price")),
            amount=to_money(li.get("amount")),
        )
        if any(v is not None for v in (item.description, item.quantity, item.unit_price, item.amount)):
            items.append(item)

    inv = ExtractedInvoice(
        invoice_number=clean_text(raw.get("invoice_number")),
        invoice_date=iso_date,
        supplier_name=clean_text(raw.get("supplier_name")),
        customer_name=clean_text(raw.get("customer_name")),
        subtotal=to_money(raw.get("subtotal")),
        tax=to_money(raw.get("tax")),
        total=to_money(raw.get("total")),
        currency=normalize_currency(raw.get("currency")),
        line_items=items,
        uncertain_fields=sorted(set(uncertain)),
        method="llm",
        notes=clean_text(raw.get("notes")),
        source_pages=pages,
    )
    if raw.get("currency") and inv.currency is None and "currency" not in inv.uncertain_fields:
        inv.uncertain_fields.append("currency")
    inv.compute_confidence(0.95)
    return inv


def _parse_payload(payload: str | None, pages: list[int]) -> list[ExtractedInvoice]:
    if not payload:
        raise ExtractionError("The model returned no structured output")
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ExtractionError("The model returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise ExtractionError("The model returned JSON in an unexpected shape")
    invoices = [_to_invoice(raw, pages) for raw in data.get("invoices") or [] if isinstance(raw, dict)]
    return [inv for inv in invoices if inv.has_content()]


def extract_with_llm(text: str, pages: list[int]) -> list[ExtractedInvoice]:
    provider = active_provider()
    page_label = f"{pages[0]}-{pages[-1]}" if pages else "1"
    prompt = USER_TEMPLATE.format(pages=page_label, text=text)
    if provider == "gemini":
        return _parse_payload(_call_gemini(prompt), pages)
    raise ExtractionError("No LLM provider is configured", fatal=True)


# --------------------------------------------------------------------------- Gemini


class _Pacer:
    """Spaces calls evenly so a free-tier key stays under its requests-per-minute limit."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self, per_minute: int) -> None:
        if per_minute <= 0:
            return
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + 60.0 / per_minute
        if start > now:
            time.sleep(start - now)


_pacer = _Pacer()
_RETRY_DELAY = re.compile(r"retry(?:Delay| in)['\"]?\s*[:=]?\s*['\"]?(\d+(?:\.\d+)?)s", re.IGNORECASE)


def _gemini_client():
    from google import genai
    from google.genai import types

    with _client_lock:
        client = _clients.get("gemini")
        if client is None:
            key = _gemini_key()
            if not key:
                raise ExtractionError("GEMINI_API_KEY is not set", fatal=True)
            timeout_ms = int(get_settings().llm_timeout_seconds * 1000)
            client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=timeout_ms))
            _clients["gemini"] = client
    return client


def _retry_after(exc: Exception, attempt: int) -> float:
    match = _RETRY_DELAY.search(str(exc))
    if match:
        return min(float(match.group(1)) + 1.0, 65.0)
    return min(5.0 * (2**attempt), 60.0)


def _call_gemini(prompt: str) -> str | None:
    import httpx
    from google.genai import errors, types

    settings = get_settings()
    client = _gemini_client()
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        response_json_schema=LLM_OUTPUT_SCHEMA,
        temperature=0,
    )
    attempts = max(1, settings.llm_max_retries + 1)
    for attempt in range(attempts):
        _pacer.wait(settings.gemini_requests_per_minute)
        try:
            response = client.models.generate_content(model=settings.gemini_model, contents=prompt, config=config)
            break
        except errors.ClientError as exc:
            text = str(exc)
            if exc.code == 429:
                if re.search(r"limit:\s*0\b", text):
                    raise ExtractionError(
                        f"Gemini model '{settings.gemini_model}' has no free-tier quota; "
                        "set GEMINI_MODEL to another model",
                        fatal=True,
                    ) from exc
                if "PerDay" in text or "per day" in text.lower():
                    raise ExtractionError("Gemini free-tier daily quota is used up", fatal=True) from exc
                if attempt + 1 < attempts:
                    delay = _retry_after(exc, attempt)
                    logger.info("Gemini rate limit hit; retrying in %.0f s", delay)
                    time.sleep(delay)
                    continue
                raise ExtractionError("Gemini rate limit reached after retries") from exc
            if exc.code in (401, 403) or "API key not valid" in text or "API_KEY_INVALID" in text:
                raise ExtractionError("Gemini authentication failed; check GEMINI_API_KEY", fatal=True) from exc
            if exc.code == 404:
                raise ExtractionError(f"Gemini model '{settings.gemini_model}' not found", fatal=True) from exc
            raise ExtractionError(f"Gemini API error ({exc.code})") from exc
        except errors.ServerError as exc:
            if attempt + 1 < attempts:
                time.sleep(_retry_after(exc, attempt))
                continue
            raise ExtractionError(f"Gemini API error ({exc.code})") from exc
        except errors.APIError as exc:
            raise ExtractionError(f"Gemini API error ({exc.code})") from exc
        except httpx.HTTPError as exc:
            if attempt + 1 < attempts:
                time.sleep(_retry_after(exc, attempt))
                continue
            raise ExtractionError("Could not reach the Gemini API") from exc

    feedback = getattr(response, "prompt_feedback", None)
    if feedback is not None and getattr(feedback, "block_reason", None):
        raise ExtractionError("The model declined to process this document")
    candidates = getattr(response, "candidates", None) or []
    if candidates:
        reason = getattr(candidates[0], "finish_reason", None)
        name = getattr(reason, "name", str(reason or ""))
        if name == "MAX_TOKENS":
            raise ExtractionError("The model response was truncated")
        if name in {"SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"}:
            raise ExtractionError("The model declined to process this document")
    return response.text
