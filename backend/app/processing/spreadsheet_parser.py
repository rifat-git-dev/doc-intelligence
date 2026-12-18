"""Spreadsheet parsing (XLSX, XLS, CSV) with multi-sheet support and header-row detection."""

import io
import logging
import math
import re
import warnings as py_warnings
import zipfile
from datetime import date, datetime

import pandas as pd

from app.config import get_settings
from app.processing.types import (
    CorruptedFileError,
    FileTooLargeError,
    PageText,
    ParsedDocument,
    ProgressCallback,
    SheetTable,
)

logger = logging.getLogger(__name__)

HEADER_HINTS = {
    "invoice",
    "inv",
    "date",
    "supplier",
    "vendor",
    "customer",
    "client",
    "total",
    "amount",
    "tax",
    "vat",
    "subtotal",
    "currency",
    "qty",
    "quantity",
    "price",
    "description",
    "item",
    "number",
    "no",
}
MAX_XLSX_UNCOMPRESSED = 500 * 1024 * 1024  # zip-bomb guard


def _norm(col) -> str:
    return re.sub(r"[^0-9a-z]+", " ", str(col).casefold()).strip()


def _fix_header(df: pd.DataFrame) -> pd.DataFrame:
    """If the real header is not the first row (title rows above the table), find it."""
    unnamed = sum(1 for c in df.columns if str(c).startswith("Unnamed") or str(c).strip() == "")
    if unnamed < max(1, len(df.columns) // 2):
        return df
    best_row, best_score = None, 0
    for i in range(min(15, len(df))):
        cells = [_norm(v) for v in df.iloc[i].tolist() if isinstance(v, str)]
        score = sum(1 for c in cells if set(c.split()) & HEADER_HINTS)
        if score > best_score:
            best_row, best_score = i, score
    if best_row is None or best_score < 2:
        return df
    new = df.iloc[best_row + 1 :].copy()
    new.columns = [str(v).strip() if pd.notna(v) else f"column_{j}" for j, v in enumerate(df.iloc[best_row])]
    return new


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.dropna(how="all").dropna(axis=1, how="all")
    df = _fix_header(df)
    df = df.dropna(how="all")
    df.columns = _dedupe([str(c).strip() for c in df.columns])
    return df


def _dedupe(cols: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for c in cols:
        if c in seen:
            seen[c] += 1
            out.append(f"{c}_{seen[c]}")
        else:
            seen[c] = 0
            out.append(c)
    return out


def _cell(v):
    """Convert a pandas cell to a JSON-safe Python value (None for blanks)."""
    if v is None:
        return None
    if isinstance(v, str):
        return v.strip() or None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if hasattr(v, "item"):  # numpy scalar
        try:
            v = v.item()
        except (ValueError, AttributeError):
            return str(v)
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, (int, float, bool)):
        return v
    return str(v)


def _to_text(sheet: str, df: pd.DataFrame, limit: int = 2000) -> str:
    """Readable text rendering for search and LLM context."""
    lines = [f"Sheet: {sheet}", " | ".join(df.columns)]
    for row in df.head(limit).itertuples(index=False):
        lines.append(" | ".join("" if _cell(v) is None else str(_cell(v)) for v in row))
    if len(df) > limit:
        lines.append(f"... {len(df) - limit} more rows")
    return "\n".join(lines)


def _read_csv(data: bytes) -> dict[str, pd.DataFrame]:
    last_exc: Exception | None = None
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError as exc:
            last_exc = exc
            continue
        try:
            df = pd.read_csv(io.StringIO(text), sep=None, engine="python", dtype=object, skip_blank_lines=True)
            return {"CSV": df}
        except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as exc:
            last_exc = exc
            continue
    raise CorruptedFileError("CSV file could not be parsed") from last_exc


def _check_zip(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            total = sum(i.file_size for i in zf.infolist())
            if total > MAX_XLSX_UNCOMPRESSED:
                raise FileTooLargeError("Spreadsheet expands beyond the allowed size")
            bad = zf.testzip()
            if bad is not None:
                raise CorruptedFileError(f"Spreadsheet archive is corrupted ({bad})")
    except zipfile.BadZipFile as exc:
        raise CorruptedFileError("XLSX file is corrupted") from exc


def parse_spreadsheet(data: bytes, file_type: str, progress: ProgressCallback | None = None) -> ParsedDocument:
    settings = get_settings()
    if file_type == "csv":
        frames = _read_csv(data)
    else:
        if file_type == "xlsx":
            _check_zip(data)
        engine = "openpyxl" if file_type == "xlsx" else "xlrd"
        try:
            with py_warnings.catch_warnings():
                py_warnings.simplefilter("ignore")
                frames = pd.read_excel(io.BytesIO(data), sheet_name=None, header=0, dtype=object, engine=engine)
        except (FileTooLargeError, CorruptedFileError):
            raise
        except Exception as exc:
            raise CorruptedFileError("Spreadsheet is corrupted or unreadable") from exc

    parsed = ParsedDocument(file_type=file_type)
    total_rows = 0
    names = list(frames.keys())
    for i, name in enumerate(names, start=1):
        df = _clean(frames[name])
        if df.empty:
            parsed.warnings.append(f"Sheet '{name}' is empty and was skipped")
            continue
        total_rows += len(df)
        if total_rows > settings.max_spreadsheet_rows:
            raise FileTooLargeError(f"Spreadsheet exceeds {settings.max_spreadsheet_rows} rows")
        rows = [{col: _cell(v) for col, v in zip(df.columns, r, strict=False)} for r in df.itertuples(index=False)]
        parsed.tables.append(SheetTable(sheet_name=str(name), columns=list(df.columns), rows=rows))
        parsed.pages.append(
            PageText(len(parsed.pages) + 1, _to_text(str(name), df), "spreadsheet", sheet_name=str(name))
        )
        if progress:
            progress(i, len(names))
    if not parsed.tables:
        parsed.warnings.append("Spreadsheet contains no data")
    return parsed
