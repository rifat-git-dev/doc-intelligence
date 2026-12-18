from collections.abc import Callable
from dataclasses import dataclass, field

ProgressCallback = Callable[[int, int], None]  # (done, total)


class ProcessingError(Exception):
    """Base error for document processing. `retryable` tells the worker whether a retry can help."""

    retryable = False


class UnsupportedFileError(ProcessingError):
    pass


class CorruptedFileError(ProcessingError):
    pass


class FileTooLargeError(ProcessingError):
    pass


@dataclass
class PageText:
    page_number: int
    text: str
    method: str  # digital | ocr | spreadsheet
    confidence: float | None = None
    sheet_name: str | None = None


@dataclass
class SheetTable:
    sheet_name: str
    columns: list[str]
    rows: list[dict]


@dataclass
class ParsedDocument:
    file_type: str
    pages: list[PageText] = field(default_factory=list)
    tables: list[SheetTable] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    degraded: bool = False  # content may be incomplete (repaired file, unreadable pages): force review

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def ocr_page_count(self) -> int:
        return sum(1 for p in self.pages if p.method == "ocr")
