"""Image loading and clean-up for OCR: decompression-bomb guard, multi-frame TIFF, upscaling, contrast."""

import io
from collections.abc import Iterator

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings
from app.processing.types import CorruptedFileError, FileTooLargeError

MIN_WIDTH = 1200
BLUR_THRESHOLD = 60.0


def iter_frames(data: bytes) -> Iterator[Image.Image]:
    """Yield every frame of an image (multi-page TIFFs have several)."""
    Image.MAX_IMAGE_PIXELS = get_settings().max_image_pixels
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()  # detects truncated / corrupted files
        img = Image.open(io.BytesIO(data))
    except Image.DecompressionBombError as exc:
        raise FileTooLargeError("Image dimensions exceed the allowed limit") from exc
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise CorruptedFileError("Image file is corrupted or unreadable") from exc

    frame = 0
    while True:
        try:
            img.seek(frame)
        except EOFError:
            break
        try:
            yield ImageOps.exif_transpose(img.convert("RGB"))
        except OSError as exc:
            raise CorruptedFileError(f"Image frame {frame + 1} is corrupted") from exc
        frame += 1


def blur_score(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def prepare_for_ocr(img: Image.Image) -> tuple[np.ndarray, list[str]]:
    """Return an OCR-ready image and quality warnings."""
    warnings: list[str] = []
    arr = np.array(img)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

    h, w = gray.shape
    if w < MIN_WIDTH:
        scale = min(MIN_WIDTH / w, 3.0)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        warnings.append("Low resolution image was upscaled before OCR")

    if blur_score(gray) < BLUR_THRESHOLD:
        warnings.append("Image appears blurry; OCR results may be less reliable")
        gray = cv2.filter2D(gray, -1, np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]]))

    if float(gray.std()) < 35:
        warnings.append("Low contrast image; contrast was enhanced")
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        gray = clahe.apply(gray)
    if warnings:
        # Denoising is comparatively slow, so it only runs on images already flagged as poor quality.
        gray = cv2.fastNlMeansDenoising(gray, h=7)

    return cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB), warnings
