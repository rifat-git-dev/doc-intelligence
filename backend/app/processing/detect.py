"""File-type detection from magic bytes. The client-supplied extension and MIME type are never trusted alone."""

from pathlib import Path

from app.processing.types import UnsupportedFileError

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"}

MIME_BY_TYPE = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpeg": "image/jpeg",
    "tiff": "image/tiff",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xls": "application/vnd.ms-excel",
    "csv": "text/csv",
}

IMAGE_TYPES = {"png", "jpeg", "tiff"}


def _looks_like_text(head: bytes) -> bool:
    if not head:
        return False
    if b"\x00" in head:
        return False
    for enc in ("utf-8", "utf-16", "cp1252"):
        try:
            head.decode(enc)
            return True
        except UnicodeDecodeError:
            continue
    return False


def detect_file_type(head: bytes, filename: str) -> str:
    """Return one of: pdf, png, jpeg, tiff, xlsx, xls, csv. Raises UnsupportedFileError."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise UnsupportedFileError(f"Unsupported file extension '{ext or '(none)'}'")

    if head.startswith(b"%PDF") or (b"%PDF" in head[:1024] and ext == ".pdf"):
        detected = "pdf"
    elif head.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "png"
    elif head.startswith(b"\xff\xd8\xff"):
        detected = "jpeg"
    elif head.startswith((b"II*\x00", b"MM\x00*")):
        detected = "tiff"
    elif head.startswith(b"PK\x03\x04"):
        detected = "xlsx"
    elif head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        detected = "xls"
    elif ext == ".csv" and _looks_like_text(head[:4096]):
        detected = "csv"
    else:
        raise UnsupportedFileError("File content does not match any supported format")

    expected = {
        ".pdf": {"pdf"},
        ".jpg": {"jpeg"},
        ".jpeg": {"jpeg"},
        ".png": {"png"},
        ".tif": {"tiff"},
        ".tiff": {"tiff"},
        ".xlsx": {"xlsx"},
        ".xls": {"xls", "xlsx"},  # some exporters write xlsx content with .xls names
        ".csv": {"csv"},
    }[ext]
    if detected not in expected:
        raise UnsupportedFileError(f"File extension '{ext}' does not match its content ({detected})")
    return detected


def document_category(file_type: str) -> str:
    if file_type in IMAGE_TYPES:
        return "image"
    return file_type
