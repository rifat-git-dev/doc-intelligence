from app.processing.image_parser import parse_image
from app.processing.pdf_parser import parse_pdf
from app.processing.spreadsheet_parser import parse_spreadsheet
from app.processing.types import ParsedDocument, ProgressCallback, UnsupportedFileError


def parse_document(data: bytes, file_type: str, progress: ProgressCallback | None = None) -> ParsedDocument:
    if not data:
        from app.processing.types import CorruptedFileError

        raise CorruptedFileError("File is empty")
    if file_type == "pdf":
        return parse_pdf(data, progress)
    if file_type in {"png", "jpeg", "tiff"}:
        return parse_image(data, file_type, progress)
    if file_type in {"xlsx", "xls", "csv"}:
        return parse_spreadsheet(data, file_type, progress)
    raise UnsupportedFileError(f"No parser for file type '{file_type}'")
