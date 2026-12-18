"""Keyword filtering and semantic search."""

from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Chunk, Document, DocumentPage, Invoice
from app.search.embeddings import embed


@dataclass
class InvoiceFilters:
    q: str | None = None
    supplier: str | None = None
    customer: str | None = None
    invoice_number: str | None = None
    currency: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    min_total: Decimal | None = None
    max_total: Decimal | None = None
    needs_review: bool | None = None
    document_id: str | None = None
    file_type: str | None = None


def _like(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def build_invoice_query(session: Session, f: InvoiceFilters) -> Select:
    stmt = select(Invoice).join(Document, Invoice.document_id == Document.id)
    conds = []
    if f.supplier:
        conds.append(Invoice.supplier_name.ilike(_like(f.supplier), escape="\\"))
    if f.customer:
        conds.append(Invoice.customer_name.ilike(_like(f.customer), escape="\\"))
    if f.invoice_number:
        conds.append(Invoice.invoice_number.ilike(_like(f.invoice_number), escape="\\"))
    if f.currency:
        conds.append(Invoice.currency == f.currency.upper())
    if f.date_from:
        conds.append(Invoice.invoice_date >= f.date_from)
    if f.date_to:
        conds.append(Invoice.invoice_date <= f.date_to)
    if f.min_total is not None:
        conds.append(Invoice.total >= f.min_total)
    if f.max_total is not None:
        conds.append(Invoice.total <= f.max_total)
    if f.needs_review is not None:
        conds.append(Invoice.needs_review.is_(f.needs_review))
    if f.document_id:
        conds.append(Invoice.document_id == f.document_id)
    if f.file_type:
        conds.append(Document.file_type == f.file_type)
    if f.q:
        pattern = _like(f.q)
        dialect = session.get_bind().dialect.name
        if dialect == "postgresql":
            text_match = (
                select(DocumentPage.id)
                .where(
                    DocumentPage.document_id == Invoice.document_id,
                    func.to_tsvector("simple", DocumentPage.text).op("@@")(func.plainto_tsquery("simple", f.q)),
                )
                .exists()
            )
        else:
            text_match = (
                select(DocumentPage.id)
                .where(DocumentPage.document_id == Invoice.document_id, DocumentPage.text.ilike(pattern, escape="\\"))
                .exists()
            )
        conds.append(
            or_(
                Invoice.invoice_number.ilike(pattern, escape="\\"),
                Invoice.supplier_name.ilike(pattern, escape="\\"),
                Invoice.customer_name.ilike(pattern, escape="\\"),
                Document.original_filename.ilike(pattern, escape="\\"),
                text_match,
            )
        )
    if conds:
        stmt = stmt.where(and_(*conds))
    return stmt


def search_invoices(session: Session, f: InvoiceFilters, limit: int, offset: int) -> tuple[list[Invoice], int]:
    base = build_invoice_query(session, f)
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = session.scalars(
        base.options(selectinload(Invoice.document), selectinload(Invoice.issues))
        .order_by(Invoice.invoice_date.desc().nullslast(), Invoice.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


@dataclass
class SemanticHit:
    chunk: Chunk
    score: float


def semantic_search(session: Session, query: str, limit: int = 10) -> list[SemanticHit]:
    [qvec] = embed([query])
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        distance = Chunk.embedding.cosine_distance(qvec)  # type: ignore[attr-defined]
        rows = session.execute(
            select(Chunk, distance.label("d")).where(Chunk.embedding.is_not(None)).order_by(distance).limit(limit)
        ).all()
        return [SemanticHit(c, round(1.0 - float(d), 4)) for c, d in rows]

    # Portable path (SQLite): brute-force cosine similarity in NumPy, streamed in batches.
    q = np.asarray(qvec, dtype=np.float32)
    q /= np.linalg.norm(q) or 1.0
    best: list[tuple[float, int]] = []
    stmt = select(Chunk.id, Chunk.embedding).where(Chunk.embedding.is_not(None)).execution_options(yield_per=2000)
    for cid, emb in session.execute(stmt):
        v = np.asarray(emb, dtype=np.float32)
        n = float(np.linalg.norm(v))
        if n:
            best.append((float(v @ q) / n, cid))
    best.sort(reverse=True)
    top = best[:limit]
    chunks = {c.id: c for c in session.scalars(select(Chunk).where(Chunk.id.in_([cid for _, cid in top])))}
    return [SemanticHit(chunks[cid], round(score, 4)) for score, cid in top if cid in chunks]
