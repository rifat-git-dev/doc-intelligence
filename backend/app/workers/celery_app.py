"""Celery worker entry point: `celery -A app.workers.celery_app worker --loglevel=info`."""

from celery import Celery
from celery.signals import worker_process_init

from app.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()

celery = Celery("docintel", broker=settings.redis_url, backend=settings.redis_url)
celery.conf.update(
    task_acks_late=True,  # a job is only removed from the queue after it finishes
    task_reject_on_worker_lost=True,  # re-queue if a worker dies mid-job
    worker_prefetch_multiplier=1,  # long jobs: do not hoard work on one worker
    task_time_limit=60 * 60,
    task_soft_time_limit=55 * 60,
    result_expires=24 * 3600,
    task_serializer="json",
    accept_content=["json"],
)


@worker_process_init.connect
def _init_worker(**_):
    configure_logging()
    from app.db.session import init_db

    init_db()


@celery.task(name="docintel.process_document", bind=True)
def process_document_task(self, document_id: str) -> None:
    from app.workers.pipeline import process_document

    # A redelivered message means the previous worker died mid-job: it may take over the document.
    redelivered = bool((self.request.delivery_info or {}).get("redelivered"))
    process_document(document_id, allow_resume=redelivered)
