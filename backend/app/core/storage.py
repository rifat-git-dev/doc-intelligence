"""Uploaded file storage. Files are saved under random names; original names are only kept in the database."""

import hashlib
import secrets
from pathlib import Path

from fastapi import UploadFile

from app.config import get_settings
from app.processing.types import FileTooLargeError

CHUNK = 1024 * 1024


def storage_root() -> Path:
    root = get_settings().storage_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def path_for(stored_filename: str) -> Path:
    root = storage_root()
    path = (root / stored_filename).resolve()
    if root not in path.parents:  # defence in depth against path traversal
        raise ValueError("Invalid storage path")
    return path


async def save_upload(upload: UploadFile) -> tuple[str, int, str, bytes]:
    """Stream an upload to disk with a size limit. Returns (stored name, size, sha256, first bytes)."""
    limit = get_settings().max_upload_bytes
    stored = secrets.token_hex(16)
    path = path_for(stored)
    digest = hashlib.sha256()
    size = 0
    head = b""
    try:
        with path.open("wb") as out:
            while chunk := await upload.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise FileTooLargeError(f"File exceeds the {get_settings().max_upload_mb} MB limit")
                if len(head) < 8192:
                    head += chunk[: 8192 - len(head)]
                digest.update(chunk)
                out.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return stored, size, digest.hexdigest(), head


def read_file(stored_filename: str) -> bytes:
    return path_for(stored_filename).read_bytes()


def delete_file(stored_filename: str) -> None:
    path_for(stored_filename).unlink(missing_ok=True)
