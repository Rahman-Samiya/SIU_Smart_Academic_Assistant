"""Knowledge base management (admin): documents the chatbot answers rules and procedures from.

Saving a document re-splits it into chunks in the same transaction; the vector index is updated
afterwards (best effort: keyword search works even if that fails)."""
from __future__ import annotations

import io
import logging
import re
import threading
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.chatbot import retrieval
from app.models import KnowledgeChunk, KnowledgeDoc, User
from app.schemas.chat import (
    ExtractOut, KBHitOut, KBSearchOut, KnowledgeDetail, KnowledgeIn, KnowledgeOut, KnowledgePatch, ReindexOut,
    VectorStatus,
)
from app.services.audit import record
from app.services.errors import NotFound, ServiceError

log = logging.getLogger("siu.kb")
MAX_UPLOAD = 15 * 1024 * 1024


def _out(db: Session, docs: list[KnowledgeDoc], *, detail: bool = False) -> list:
    if not docs:
        return []
    ids = [d.id for d in docs]
    counts = dict(db.execute(select(KnowledgeChunk.document_id, func.count(KnowledgeChunk.id))
                             .where(KnowledgeChunk.document_id.in_(ids)).group_by(KnowledgeChunk.document_id)).all())
    names = dict(db.execute(select(User.id, User.full_name).where(
        User.id.in_({d.created_by for d in docs if d.created_by}))).all())
    cls = KnowledgeDetail if detail else KnowledgeOut
    return [cls(id=d.id, title=d.title, category=d.category, source_name=d.source_name, is_published=d.is_published,
                chunks=counts.get(d.id, 0), chars=len(d.body), author=names.get(d.created_by),
                created_at=d.created_at, updated_at=d.updated_at, **({"body": d.body} if detail else {}))
            for d in docs]


def list_docs(db: Session) -> list[KnowledgeOut]:
    return _out(db, list(db.scalars(select(KnowledgeDoc).order_by(KnowledgeDoc.category, KnowledgeDoc.title)).all()))


def get_doc(db: Session, doc_id: int) -> KnowledgeDoc:
    doc = db.get(KnowledgeDoc, doc_id)
    if doc is None:
        raise NotFound("Document not found.")
    return doc


def detail(db: Session, doc: KnowledgeDoc) -> KnowledgeDetail:
    return _out(db, [doc], detail=True)[0]


def create(db: Session, data: KnowledgeIn, actor: User, request=None) -> KnowledgeDoc:
    doc = KnowledgeDoc(title=data.title, category=data.category, body=data.body, source_name=data.source_name,
                       is_published=data.is_published, created_by=actor.id)
    db.add(doc)
    db.flush()
    retrieval.rechunk(db, doc)
    record(db, actor, "create", "kb_document", doc.id, after={"label": doc.title, "category": doc.category},
           request=request)
    return doc


def update(db: Session, doc: KnowledgeDoc, data: KnowledgePatch, actor: User, request=None) -> None:
    before = {"label": doc.title, "category": doc.category, "is_published": doc.is_published}
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    for k, v in changes.items():
        setattr(doc, k, v)
    if "body" in changes:
        retrieval.rechunk(db, doc)
    db.flush()
    record(db, actor, "update", "kb_document", doc.id, before=before,
           after={"label": doc.title, "category": doc.category, "is_published": doc.is_published,
                  **({"body_chars": len(doc.body)} if "body" in changes else {})}, request=request)


def delete(db: Session, doc: KnowledgeDoc, actor: User, request=None) -> None:
    record(db, actor, "delete", "kb_document", doc.id, before={"label": doc.title}, request=request)
    db.delete(doc)
    db.flush()


def sync_vectors(db: Session) -> None:
    """After a commit: bring the vector index up to date. Quick when the model is loaded;
    otherwise it runs in the background (the first load can take a while)."""
    idx = retrieval.vector_index()
    if idx is None:
        return
    bind = db.get_bind()

    def run():
        try:
            with Session(bind) as s:
                idx.sync(s)
        except Exception:  # noqa: BLE001 - logged in sync(); keyword search still works
            pass

    if idx.ready and not idx.loading:
        run()
    else:
        threading.Thread(target=run, name="kb-sync", daemon=True).start()


def reindex(db: Session) -> ReindexOut:
    idx = retrieval.vector_index()
    if idx is None:
        raise ServiceError("Vector search is off (RAG_VECTOR=false in .env). Keyword search needs no index.",
                           status_code=409)
    if idx.loading:
        raise ServiceError("The index is already being built. Try again in a minute.", status_code=409)
    try:
        idx.drop()
        result = idx.sync(db)
    except Exception as exc:  # noqa: BLE001
        raise ServiceError(f"Couldn't build the vector index: {idx.error or exc}", status_code=503) from exc
    return ReindexOut(**result, vector=VectorStatus(**retrieval.vector_status()))


def search_preview(db: Session, q: str) -> KBSearchOut:
    hits = retrieval.search(db, q, limit=6)
    return KBSearchOut(terms=retrieval.search_terms(q), vector=VectorStatus(**retrieval.vector_status()),
                       hits=[KBHitOut(**h.__dict__) for h in hits])


def extract(filename: str, data: bytes) -> ExtractOut:
    """Text from an uploaded PDF, TXT or Markdown file, for the admin to review before saving."""
    if not data:
        raise ServiceError("The file is empty.", status_code=422)
    if len(data) > MAX_UPLOAD:
        raise ServiceError("Files up to 15 MB only.", status_code=413)
    name = Path(filename or "document").name
    ext = Path(name).suffix.lower()
    pages = 1
    if ext == ".pdf" or data[:5] == b"%PDF-":
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            pages = len(reader.pages)
            text = "\n\n".join((p.extract_text() or "").strip() for p in reader.pages)
        except Exception as exc:  # noqa: BLE001 - any parsing failure is the file's fault
            raise ServiceError("That PDF couldn't be read. Is it password-protected or damaged?", status_code=422) from exc
        if len(text.strip()) < 40:
            raise ServiceError("No text found in this PDF (it may be a scan). Paste the text instead.", status_code=422)
    elif ext in (".txt", ".md", ".markdown", ".text", ""):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    else:
        raise ServiceError("Upload a PDF, TXT or Markdown file.", status_code=415)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    title = re.sub(r"[_-]+", " ", Path(name).stem).strip().title()[:200] or "Untitled document"
    return ExtractOut(title=title, body=text[:300_000], pages=pages, chars=len(text))
