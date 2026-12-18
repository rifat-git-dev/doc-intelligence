import logging

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.core import storage
from app.core.security import require_api_key
from app.db.models import Document, DocumentPage, DocumentStatus, Invoice, ProcessingEvent
from app.db.session import get_db
from app.processing.detect import MIME_BY_TYPE, detect_file_type
from app.processing.types import FileTooLargeError, UnsupportedFileError
from app.schemas.api import (
    DocumentDetail,
    DocumentList,
    DocumentSummary,
    EventOut,
    InvoiceOut,
    PageOut,
    ReprocessResponse,
    StatusOut,
    UploadedDocument,
    UploadRejected,
    UploadResponse,
)
from app.workers.queue import enqueue

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["documents"], dependencies=[Depends(require_api_key)])


def _safe_name(name: str | None) -> str:
    name = (name or "upload").replace("\\", "/").split("/")[-1]
    cleaned = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*').strip(" .")
    return (cleaned or "upload")[:255]


def _summary(doc: Document, counts: dict[str, tuple[int, int]]) -> DocumentSummary:
    out = DocumentSummary.model_validate(doc)
    out.invoice_count, out.review_count = counts.get(doc.id, (0, 0))
    return out


def _counts(db: Session, ids: list[str]) -> dict[str, tuple[int, int]]:
    if not ids:
        return {}
    rows = db.execute(
        select(
            Invoice.document_id,
            func.count(Invoice.id),
            func.sum(case((Invoice.needs_review.is_(True), 1), else_=0)),
        )
        .where(Invoice.document_id.in_(ids))
        .group_by(Invoice.document_id)
    ).all()
    return {r[0]: (r[1], int(r[2] or 0)) for r in rows}


def _get_doc(db: Session, document_id: str) -> Document:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


@router.post("", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_documents(files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """Upload one or more files. Each accepted file is queued for background processing."""
    settings = get_settings()
    if len(files) > settings.max_files_per_request:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"At most {settings.max_files_per_request} files per request")
    accepted: list[UploadedDocument] = []
    rejected: list[UploadRejected] = []
    to_queue: list[str] = []
    for upload in files:
        filename = _safe_name(upload.filename)
        stored = None
        try:
            stored, size, sha, head = await storage.save_upload(upload)
            if size == 0:
                raise UnsupportedFileError("File is empty")
            file_type = detect_file_type(head, filename)
        except (UnsupportedFileError, FileTooLargeError) as exc:
            if stored:
                storage.delete_file(stored)
            rejected.append(UploadRejected(filename=filename, reason=str(exc)))
            continue
        finally:
            await upload.close()

        duplicate = db.scalar(select(Document.id).where(Document.sha256 == sha).limit(1))
        doc = Document(
            original_filename=filename,
            stored_filename=stored,
            file_type=file_type,
            mime_type=MIME_BY_TYPE[file_type],
            size_bytes=size,
            sha256=sha,
            duplicate_of=duplicate,
            status=DocumentStatus.QUEUED,
            warnings=["An identical file was uploaded before"] if duplicate else [],
        )
        db.add(doc)
        db.flush()
        accepted.append(UploadedDocument(id=doc.id, filename=filename, status=doc.status, duplicate_of=duplicate))
        to_queue.append(doc.id)
    db.commit()
    for doc_id in to_queue:
        enqueue(doc_id)
    if not accepted and rejected:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": "No file was accepted", "rejected": [r.model_dump() for r in rejected]},
        )
    return UploadResponse(accepted=accepted, rejected=rejected)


@router.get("", response_model=DocumentList)
def list_documents(
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Document)
    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Document.original_filename.ilike(f"%{escaped}%", escape="\\"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    docs = db.scalars(stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset)).all()
    counts = _counts(db, [d.id for d in docs])
    return DocumentList(items=[_summary(d, counts) for d in docs], total=total)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str, db: Session = Depends(get_db)):
    doc = db.scalar(
        select(Document)
        .where(Document.id == document_id)
        .options(
            selectinload(Document.invoices).selectinload(Invoice.line_items),
            selectinload(Document.invoices).selectinload(Invoice.issues),
        )
    )
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    summary = _summary(doc, _counts(db, [doc.id]))
    return DocumentDetail(**summary.model_dump(), invoices=[InvoiceOut.model_validate(i) for i in doc.invoices])


@router.get("/{document_id}/status", response_model=StatusOut)
def get_status(document_id: str, db: Session = Depends(get_db)):
    return StatusOut.model_validate(_get_doc(db, document_id))


@router.get("/{document_id}/result", response_model=list[InvoiceOut])
def get_result(document_id: str, db: Session = Depends(get_db)):
    doc = _get_doc(db, document_id)
    if doc.status in DocumentStatus.ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is still being processed")
    return [InvoiceOut.model_validate(i) for i in doc.invoices]


@router.get("/{document_id}/pages", response_model=list[PageOut])
def get_pages(
    document_id: str,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    _get_doc(db, document_id)
    pages = db.scalars(
        select(DocumentPage)
        .where(DocumentPage.document_id == document_id)
        .order_by(DocumentPage.page_number)
        .limit(limit)
        .offset(offset)
    ).all()
    return [PageOut.model_validate(p) for p in pages]


@router.get("/{document_id}/history", response_model=list[EventOut])
def get_history(document_id: str, db: Session = Depends(get_db)):
    _get_doc(db, document_id)
    events = db.scalars(
        select(ProcessingEvent).where(ProcessingEvent.document_id == document_id).order_by(ProcessingEvent.id)
    ).all()
    return [EventOut.model_validate(e) for e in events]


@router.get("/{document_id}/file")
def download_file(document_id: str, db: Session = Depends(get_db)):
    doc = _get_doc(db, document_id)
    try:
        data = storage.read_file(doc.stored_filename)
    except FileNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stored file is missing") from exc
    ascii_name = doc.original_filename.encode("ascii", "ignore").decode().replace('"', "") or "document"
    previewable = doc.file_type in {"pdf", "png", "jpeg"}
    headers = {
        "Content-Disposition": f'{"inline" if previewable else "attachment"}; filename="{ascii_name}"',
        "X-Frame-Options": "SAMEORIGIN",
    }
    if doc.file_type == "pdf":
        # Browsers' PDF viewers do not run under a CSP sandbox; still forbid every other resource type.
        headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'self'"
    else:
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'; frame-ancestors 'self'"
    return Response(content=data, media_type=doc.mime_type, headers=headers)


@router.post("/{document_id}/reprocess", response_model=ReprocessResponse, status_code=status.HTTP_202_ACCEPTED)
def reprocess_document(document_id: str, db: Session = Depends(get_db)):
    doc = _get_doc(db, document_id)
    # Conditional update: of two concurrent requests, only one can re-queue the document.
    result = db.execute(
        update(Document)
        .where(Document.id == doc.id, Document.status.not_in(DocumentStatus.ACTIVE))
        .values(status=DocumentStatus.QUEUED, progress=0, stage=None)
    )
    db.commit()
    if result.rowcount != 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is already queued or processing")
    enqueue(doc.id)
    return ReprocessResponse(queued=[doc.id])


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: str, db: Session = Depends(get_db)):
    doc = _get_doc(db, document_id)
    if doc.status == DocumentStatus.PROCESSING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Document is being processed")
    stored = doc.stored_filename
    db.delete(doc)
    db.commit()
    storage.delete_file(stored)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


jobs_router = APIRouter(prefix="/jobs", tags=["jobs"], dependencies=[Depends(require_api_key)])


@jobs_router.post("/reprocess-failed", response_model=ReprocessResponse, status_code=status.HTTP_202_ACCEPTED)
def reprocess_failed(limit: int = Query(default=100, ge=1, le=1000), db: Session = Depends(get_db)):
    """Re-queue every failed document (oldest first)."""
    ids = db.scalars(
        select(Document.id).where(Document.status == DocumentStatus.FAILED).order_by(Document.created_at).limit(limit)
    ).all()
    queued = []
    for doc_id in ids:
        result = db.execute(
            update(Document)
            .where(Document.id == doc_id, Document.status == DocumentStatus.FAILED)
            .values(status=DocumentStatus.QUEUED, progress=0, stage=None)
        )
        if result.rowcount == 1:
            queued.append(doc_id)
    db.commit()
    for doc_id in queued:
        enqueue(doc_id)
    return ReprocessResponse(queued=queued)
