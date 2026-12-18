from app.processing.image_preprocess import iter_frames, prepare_for_ocr
from app.processing.ocr import ocr_image
from app.processing.types import CorruptedFileError, PageText, ParsedDocument, ProgressCallback


def parse_image(data: bytes, file_type: str, progress: ProgressCallback | None = None) -> ParsedDocument:
    parsed = ParsedDocument(file_type=file_type)
    frames = list(iter_frames(data))
    if not frames:
        raise CorruptedFileError("Image contains no readable frames")
    seen_warnings: set[str] = set()
    for i, frame in enumerate(frames, start=1):
        prepared, warnings = prepare_for_ocr(frame)
        for w in warnings:
            if w not in seen_warnings:
                seen_warnings.add(w)
                parsed.warnings.append(w)
        text, conf = ocr_image(prepared)
        parsed.pages.append(PageText(i, text.strip(), "ocr", conf))
        if progress:
            progress(i, len(frames))
    if not any(p.text for p in parsed.pages):
        parsed.warnings.append("OCR found no text in the image")
    return parsed
