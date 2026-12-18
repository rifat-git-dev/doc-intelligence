"""Job queue abstraction.

- `celery` (production): jobs go to Redis and are processed by separate Celery worker processes, so OCR and
  model calls never block the API and workers scale horizontally.
- `thread` (local development, tests): an in-process thread pool. No external services needed.
"""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from app.config import get_settings
from app.db.models import Document, DocumentStatus
from app.db.session import session_scope

logger = logging.getLogger(__name__)

_executor: ThreadPoolExecutor | None = None
_lock = threading.Lock()
_inflight: set[str] = set()


def _run_local(document_id: str) -> None:
    from app.workers.pipeline import process_document

    try:
        process_document(document_id)
    except Exception:  # pipeline records failures itself; this guards the pool
        logger.exception("Unhandled error processing %s", document_id)
    finally:
        with _lock:
            _inflight.discard(document_id)


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        with _lock:
            if _executor is None:
                _executor = ThreadPoolExecutor(
                    max_workers=get_settings().worker_threads, thread_name_prefix="docintel-worker"
                )
    return _executor


def enqueue(document_id: str) -> None:
    if get_settings().queue_backend == "celery":
        from app.workers.celery_app import process_document_task

        process_document_task.delay(document_id)
        return
    with _lock:
        if document_id in _inflight:
            return
        _inflight.add(document_id)
    _get_executor().submit(_run_local, document_id)


def recover_unfinished() -> int:
    """Re-queue documents left queued/processing by a crash or restart (thread backend only)."""
    if get_settings().queue_backend != "thread":
        return 0
    with session_scope() as s:
        ids = list(s.scalars(select(Document.id).where(Document.status.in_(DocumentStatus.ACTIVE))))
        for doc in s.scalars(select(Document).where(Document.id.in_(ids))):
            doc.status = DocumentStatus.QUEUED
    for doc_id in ids:
        enqueue(doc_id)
    return len(ids)


def shutdown() -> None:
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None
