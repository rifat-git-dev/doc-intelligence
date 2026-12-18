"""Normalisation helpers shared by every extractor: amounts, dates, currencies, keys."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

CURRENCY_SYMBOLS = {
    "$": "USD",
    "US$": "USD",
    "€": "EUR",
    "£": "GBP",
    "¥": "JPY",
    "₹": "INR",
    "৳": "BDT",
    "Tk": "BDT",
    "A$": "AUD",
    "C$": "CAD",
}
ISO_CURRENCIES = {
    "USD",
    "EUR",
    "GBP",
    "JPY",
    "INR",
    "BDT",
    "AUD",
    "CAD",
    "CHF",
    "CNY",
    "SGD",
    "AED",
    "SAR",
    "MYR",
    "NZD",
    "SEK",
    "NOK",
    "DKK",
    "HKD",
    "ZAR",
    "PKR",
    "LKR",
    "QAR",
    "KWD",
}

_AMOUNT_RE = re.compile(r"-?\(?\d[\d,.\s']*\d\)?|-?\d")


def parse_amount(value) -> Decimal | None:
    """Parse '1,234.56', '1.234,56', '$ (99.00)', 1234.5 → Decimal. Returns None when not a number."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            d = Decimal(str(value))
        except InvalidOperation:
            return None
        return d if d.is_finite() else None

    s = str(value).strip()
    if not s:
        return None
    negative = s.startswith("-") or (s.startswith("(") and s.endswith(")")) or s.endswith("-")
    m = _AMOUNT_RE.search(s.replace("\u00a0", " "))
    if not m:
        return None
    num = m.group(0).strip("()- ").replace(" ", "").replace("'", "")
    if "," in num and "." in num:
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")  # 1.234,56
        else:
            num = num.replace(",", "")  # 1,234.56
    elif "," in num:
        head, _, tail = num.rpartition(",")
        num = num.replace(",", "") if len(tail) == 3 else head.replace(",", "") + "." + tail
    elif num.count(".") > 1:
        head, _, tail = num.rpartition(".")
        num = head.replace(".", "") + ("." + tail if len(tail) != 3 else tail)
    try:
        d = Decimal(num)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    return -d if negative else d


def to_money(value) -> Decimal | None:
    d = parse_amount(value)
    return d.quantize(Decimal("0.01")) if d is not None else None


_DATE_FORMATS_UNAMBIGUOUS = [
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b, %Y",
    "%Y%m%d",
]
_DATE_FORMATS_DAY_FIRST = ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y"]
_DATE_FORMATS_MONTH_FIRST = ["%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m-%d-%y"]


def parse_date(value) -> tuple[str | None, bool]:
    """Return (ISO date, ambiguous). Ambiguous means both day-first and month-first parse to different dates."""
    if value is None:
        return None, False
    if isinstance(value, datetime):
        return value.date().isoformat(), False
    if isinstance(value, date):
        return value.isoformat(), False
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", str(value).strip())
    s = re.sub(r"\s+", " ", s).strip(" .")
    if not s:
        return None, False
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]", s):
        s = s[:10]
    for fmt in _DATE_FORMATS_UNAMBIGUOUS:
        try:
            return datetime.strptime(s, fmt).date().isoformat(), False
        except ValueError:
            continue
    day_first = month_first = None
    for fmt in _DATE_FORMATS_DAY_FIRST:
        try:
            day_first = datetime.strptime(s, fmt).date()
            break
        except ValueError:
            continue
    for fmt in _DATE_FORMATS_MONTH_FIRST:
        try:
            month_first = datetime.strptime(s, fmt).date()
            break
        except ValueError:
            continue
    if day_first and month_first:
        return day_first.isoformat(), day_first != month_first
    chosen = day_first or month_first
    return (chosen.isoformat(), False) if chosen else (None, False)


def normalize_currency(value: str | None) -> str | None:
    if not value:
        return None
    s = str(value).strip()
    upper = s.upper()
    if upper in ISO_CURRENCIES:
        return upper
    for sym, code in sorted(CURRENCY_SYMBOLS.items(), key=lambda kv: -len(kv[0])):
        if sym in s:
            return code
    m = re.search(r"\b([A-Z]{3})\b", upper)
    if m and m.group(1) in ISO_CURRENCIES:
        return m.group(1)
    return None


def normalize_key(value: str | None) -> str | None:
    """Normalise identifiers/names for matching: case-folded alphanumerics only."""
    if not value:
        return None
    key = re.sub(r"[^0-9a-z]+", "", str(value).casefold())
    return key or None


def normalize_company(value: str | None) -> str | None:
    if not value:
        return None
    s = str(value).casefold()
    s = re.sub(r"\b(ltd|limited|inc|incorporated|llc|plc|gmbh|co|corp|corporation|company|pvt|private)\b\.?", "", s)
    return normalize_key(s)


def clean_text(value) -> str | None:
    if value is None:
        return None
    s = re.sub(r"\s+", " ", str(value)).strip()
    return s or None
