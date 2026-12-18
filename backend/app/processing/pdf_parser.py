"""PDF text extraction: embedded text for digital pages, OCR fallback for scanned pages."""

import logging

import numpy as np
import pymupdf

from app.config import get_settings
from app.processing.image_preprocess import blur_score
from app.processing.ocr import ocr_image
from app.processing.types import (
    CorruptedFileError,
    FileTooLargeError,
    PageText,
    ParsedDocument,
    ProgressCallback,
)

logger = logging.getLogger(__name__)
pymupdf.TOOLS.mupdf_display_errors(False)  # MuPDF repair chatter goes to stderr otherwise


def _render_page(page: "pymupdf.Page", dpi: int) -> np.ndarray:
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)


def parse_pdf(data: bytes, progress: ProgressCallback | None = None) -> ParsedDocument:
    settings = get_settings()
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # pymupdf raises several internal error types
        raise CorruptedFileError("PDF is corrupted or unreadable") from exc

    parsed = ParsedDocument(file_type="pdf")
    with doc:
        if doc.needs_pass:
            raise CorruptedFileError("PDF is password-protected")
        if doc.is_repaired:
            parsed.degraded = True
            parsed.warnings.append("PDF structure was damaged and has been repaired; some content may be missing")
        total = doc.page_count
        if total == 0:
            raise CorruptedFileError("PDF contains no pages")
        if total > settings.max_pdf_pages:
            raise FileTooLargeError(f"PDF has {total} pages; the limit is {settings.max_pdf_pages}")

        failed_pages = 0
        blurry_pages = 0
        for index in range(total):
            number = index + 1
            try:
                page = doc.load_page(index)
                text = page.get_text("text", sort=True) or ""
                if len(text.strip()) >= settings.ocr_min_text_chars:
                    parsed.pages.append(PageText(number, text.strip(), "digital"))
                else:
                    image = _render_page(page, settings.ocr_render_dpi)
                    gray = image.mean(axis=2).astype(np.uint8)
                    if blur_score(gray) < 40:
                        blurry_pages += 1
                    ocr_text, conf = ocr_image(image)
                    merged = ocr_text.strip() or text.strip()
                    parsed.pages.append(PageText(number, merged, "ocr", conf))
            except Exception as exc:
                failed_pages += 1
                logger.warning("PDF page %s could not be read: %s", number, exc)
                parsed.pages.append(PageText(number, "", "failed"))
            if progress:
                progress(number, total)

        if failed_pages == total:
            raise CorruptedFileError("No page of the PDF could be read")
        if failed_pages:
            parsed.degraded = True
            parsed.warnings.append(f"{failed_pages} page(s) could not be read and were skipped")
        if blurry_pages:
            parsed.warnings.append(f"{blurry_pages} scanned page(s) look blurry; OCR may be less reliable")
    return parsed
