"""Text embeddings for semantic search.

Default: a local ONNX model through fastembed (BAAI/bge-small-en-v1.5, 384 dimensions), so document text
never leaves the server for embedding. The `hash` backend is a deterministic, dependency-free fallback used in
tests and when the model cannot be downloaded; it captures word overlap rather than meaning.
"""

import hashlib
import logging
import re
import threading

import numpy as np

from app.config import get_settings

logger = logging.getLogger(__name__)

_model = None
_model_lock = threading.Lock()
_model_failed = False


def _hash_embed(texts: list[str], dim: int) -> list[list[float]]:
    out = []
    for text in texts:
        vec = np.zeros(dim, dtype=np.float32)
        tokens = re.findall(r"[a-z0-9]+", text.casefold())
        grams = tokens + [f"{a} {b}" for a, b in zip(tokens, tokens[1:], strict=False)]
        for tok in grams:
            h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), "little")
            vec[h % dim] += 1.0 if (h >> 63) & 1 else -1.0
        norm = float(np.linalg.norm(vec))
        out.append((vec / norm).tolist() if norm else vec.tolist())
    return out


def _get_model():
    global _model, _model_failed
    if _model is None and not _model_failed:
        with _model_lock:
            if _model is None and not _model_failed:
                try:
                    from fastembed import TextEmbedding

                    _model = TextEmbedding(model_name=get_settings().embedding_model)
                except Exception as exc:  # network or model download failure
                    logger.warning("Embedding model unavailable, using hash embeddings: %s", exc)
                    _model_failed = True
    return _model


def backend_name() -> str:
    settings = get_settings()
    if settings.embedding_backend == "hash":
        return "hash"
    return "fastembed" if _get_model() is not None else "hash"


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    settings = get_settings()
    if settings.embedding_backend != "hash":
        model = _get_model()
        if model is not None:
            return [v.tolist() for v in model.embed(texts, batch_size=32)]
    return _hash_embed(texts, settings.embedding_dim)


def chunk_text(text: str, size: int = 900, overlap: int = 150) -> list[str]:
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    chunks, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind("\n", start + size // 2, end)
            if cut > start:
                end = cut
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if c]
