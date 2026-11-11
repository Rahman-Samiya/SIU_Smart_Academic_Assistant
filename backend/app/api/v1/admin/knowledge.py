"""Admin: the chatbot's knowledge base (documents, upload, search preview, vector index) and
chat insights."""
from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.api.v1.admin.common import commit
from app.db.session import get_db
from app.models import User
from app.schemas.chat import (
    ChatInsights, ExtractOut, KBSearchOut, KnowledgeDetail, KnowledgeIn, KnowledgeOut, KnowledgePatch, ReindexOut,
)
from app.services import chat as chat_svc
from app.services import knowledge as svc

router = APIRouter(tags=["admin: chatbot"])


@router.get("/knowledge", response_model=list[KnowledgeOut])
def list_docs(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return svc.list_docs(db)


@router.post("/knowledge", response_model=KnowledgeDetail, status_code=status.HTTP_201_CREATED)
def create_doc(body: KnowledgeIn, request: Request, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    doc = svc.create(db, body, user, request=request)
    commit(db)
    svc.sync_vectors(db)
    return svc.detail(db, doc)


@router.post("/knowledge/extract", response_model=ExtractOut)
async def extract(file: UploadFile = File(...), _: User = Depends(require_admin)):
    """Read the text out of a PDF / TXT / Markdown file so the admin can review it before saving."""
    data = await file.read(svc.MAX_UPLOAD + 1)
    return svc.extract(file.filename or "document", data)


@router.get("/knowledge/search", response_model=KBSearchOut)
def search(q: str = Query(min_length=2, max_length=300), _: User = Depends(require_admin),
           db: Session = Depends(get_db)):
    """What the chatbot would find for a question (to check the documents cover it)."""
    return svc.search_preview(db, q)


@router.post("/knowledge/reindex", response_model=ReindexOut)
def reindex(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return svc.reindex(db)


@router.get("/knowledge/{doc_id}", response_model=KnowledgeDetail)
def get_doc(doc_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return svc.detail(db, svc.get_doc(db, doc_id))


@router.patch("/knowledge/{doc_id}", response_model=KnowledgeDetail)
def update_doc(doc_id: int, body: KnowledgePatch, request: Request, user: User = Depends(require_admin),
               db: Session = Depends(get_db)):
    doc = svc.get_doc(db, doc_id)
    svc.update(db, doc, body, user, request=request)
    commit(db)
    svc.sync_vectors(db)
    return svc.detail(db, doc)


@router.delete("/knowledge/{doc_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_doc(doc_id: int, request: Request, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    svc.delete(db, svc.get_doc(db, doc_id), user, request=request)
    commit(db)
    svc.sync_vectors(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/chat-insights", response_model=ChatInsights)
def insights(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return chat_svc.insights(db)
