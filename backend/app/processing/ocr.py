"""OCR with RapidOCR (PaddleOCR models on ONNX Runtime): no system binaries required."""

import logging
import re
import threading

import numpy as np

logger = logging.getLogger(__name__)

_engine = None
_engine_lock = threading.Lock()
_run_lock = threading.Lock()


def _get_engine():
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                from rapidocr_onnxruntime import RapidOCR

                _engine = RapidOCR()
    return _engine


def _group_lines(results: list) -> list[str]:
    """Rebuild reading order: group detected boxes into lines by vertical position, then sort by x."""
    boxes = []
    for box, text, score in results:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        boxes.append(
            {
                "text": text,
                "score": float(score),
                "y": (min(ys) + max(ys)) / 2,
                "h": max(max(ys) - min(ys), 1.0),
                "x": min(xs),
            }
        )
    boxes.sort(key=lambda b: (b["y"], b["x"]))

    lines: list[list[dict]] = []
    for b in boxes:
        if lines:
            current = lines[-1]
            ref_y = sum(x["y"] for x in current) / len(current)
            ref_h = sum(x["h"] for x in current) / len(current)
            if abs(b["y"] - ref_y) <= ref_h * 0.5:
                current.append(b)
                continue
        lines.append([b])

    out = []
    for line in lines:
        line.sort(key=lambda b: b["x"])
        out.append(restore_spaces("  ".join(b["text"] for b in line)))
    return out


_CAMEL_JOIN = re.compile(r"(?<=[a-z])(?=[A-Z][a-z])")
_NUM_WORD_JOIN = re.compile(r"(?<=[A-Za-z]:)(?=\S)")


def restore_spaces(line: str) -> str:
    """The recognition model often drops the space between words ("CrescentPrint House").
    Re-insert spaces at lower→Upper boundaries and after label colons."""
    line = _CAMEL_JOIN.sub(" ", line)
    return _NUM_WORD_JOIN.sub(" ", line)


def ocr_image(image: np.ndarray) -> tuple[str, float | None]:
    """Run OCR on an RGB/grayscale image. Returns (text, mean confidence)."""
    engine = _get_engine()
    # ONNX Runtime sessions are thread-safe, but RapidOCR keeps per-call state; serialise calls.
    with _run_lock:
        result, _ = engine(image)
    if not result:
        return "", None
    text = "\n".join(_group_lines(result))
    confidence = float(np.mean([float(r[2]) for r in result]))
    return text, round(confidence, 4)
