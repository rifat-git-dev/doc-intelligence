from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import require_api_key
from app.db.models import CrossVerification, Document, DocumentStatus, Invoice
from app.db.session import get_db
from app.extraction.llm import active_model, active_provider, llm_available
from app.schemas.api import CrossVerifyOut, CrossVerifyRequest, SearchHit, SemanticResults, Stats
from app.search.embeddings import backend_name
from app.search.service import semantic_search
from app.validation.cross_verify import cross_verify

router = APIRouter(tags=["search"], dependencies=[Depends(require_api_key)])


@router.get("/search/semantic", response_model=SemanticResults)
def search_semantic(
    q: str = Query(min_length=2, max_length=500),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Meaning-based search across page text and invoice summaries."""
    hits = semantic_search(db, q, limit)
    doc_ids = {h.chunk.document_id for h in hits}
    names = dict(db.execute(select(Document.id, Document.original_filename).where(Document.id.in_(doc_ids))).all())
    return SemanticResults(
        query=q,
        embedding_backend=backend_name(),
        hits=[
            SearchHit(
                document_id=h.chunk.document_id,
                document_filename=names.get(h.chunk.document_id, ""),
                invoice_id=h.chunk.invoice_id,
                page_number=h.chunk.page_number,
                kind=h.chunk.kind,
                score=h.score,
                snippet=h.chunk.text[:400],
            )
            for h in hits
        ],
    )


@router.post("/cross-verifications", response_model=CrossVerifyOut, status_code=status.HTTP_201_CREATED)
def create_cross_verification(body: CrossVerifyRequest, db: Session = Depends(get_db)):
    """Compare the invoices of two processed documents (PDF↔PDF or PDF↔spreadsheet)."""
    if body.left_document_id == body.right_document_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose two different documents")
    docs = {}
    for side in ("left_document_id", "right_document_id"):
        doc = db.get(Document, getattr(body, side))
        if doc is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{side} not found")
        if doc.status in DocumentStatus.ACTIVE or doc.status == DocumentStatus.FAILED:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Document {doc.original_filename} is not processed")
        docs[side] = doc
    summary, results = cross_verify(docs["left_document_id"].invoices, docs["right_document_id"].invoices)
    cv = CrossVerification(
        left_document_id=body.left_document_id,
        right_document_id=body.right_document_id,
        summary=summary,
        results=results,
    )
    db.add(cv)
    db.commit()
    return CrossVerifyOut.model_validate(cv)


@router.get("/cross-verifications/{cv_id}", response_model=CrossVerifyOut)
def get_cross_verification(cv_id: str, db: Session = Depends(get_db)):
    cv = db.get(CrossVerification, cv_id)
    if cv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cross-verification not found")
    return CrossVerifyOut.model_validate(cv)


@router.get("/stats", response_model=Stats)
def stats(db: Session = Depends(get_db)):
    by_status = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    documents = sum(by_status.values())
    invoices = db.scalar(select(func.count(Invoice.id))) or 0
    review = db.scalar(select(func.count(Invoice.id)).where(Invoice.needs_review.is_(True))) or 0
    totals = db.execute(
        select(Invoice.currency, func.sum(Invoice.total)).where(Invoice.total.is_not(None)).group_by(Invoice.currency)
    ).all()
    avg_ms = db.scalar(select(func.avg(Document.processing_ms)).where(Document.processing_ms.is_not(None)))
    finished = sum(by_status.get(s, 0) for s in (DocumentStatus.COMPLETED, DocumentStatus.NEEDS_REVIEW))
    failed = by_status.get(DocumentStatus.FAILED, 0)
    return Stats(
        documents=documents,
        by_status=by_status,
        invoices=invoices,
        invoices_needing_review=review,
        total_amount_by_currency={(c or "UNKNOWN"): float(t or 0) for c, t in totals},
        avg_processing_ms=float(avg_ms) if avg_ms is not None else None,
        success_rate=round(finished / (finished + failed), 4) if finished + failed else None,
        llm_enabled=llm_available(),
        llm_provider=active_provider(),
        llm_model=active_model(),
        embedding_backend=backend_name(),
    )
