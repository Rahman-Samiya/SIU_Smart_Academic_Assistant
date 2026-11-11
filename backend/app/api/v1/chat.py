"""Chatbot API for every signed-in user: status, conversations, and the streamed answer."""
from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai.chatbot import retrieval
from app.api.deps import get_current_user
from app.api.v1.admin.common import commit
from app.core.config import get_settings
from app.db.session import get_db
from app.models import User
from app.schemas.chat import (
    ChatIn, ChatMessageOut, ChatSessionDetail, ChatSessionOut, ChatStatus, FeedbackIn, SessionPatch, VectorStatus,
)
from app.services import chat as svc

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/status", response_model=ChatStatus)
def chat_status(user: User = Depends(get_current_user)):
    from app.ai.client import ai_enabled
    return ChatStatus(ai=ai_enabled(), model=svc.status_model(), vector=VectorStatus(**retrieval.vector_status()),
                      messages_per_hour=get_settings().chat_messages_per_hour,
                      suggestions=svc.suggestions(user.role_name))


@router.get("/sessions", response_model=list[ChatSessionOut])
def sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.list_sessions(db, user)


@router.get("/sessions/{session_id}", response_model=ChatSessionDetail)
def session_detail(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.session_detail(db, svc.get_session(db, user, session_id))


@router.patch("/sessions/{session_id}", response_model=ChatSessionOut)
def rename(session_id: int, body: SessionPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = svc.get_session(db, user, session_id)
    s.title = body.title
    commit(db)
    return ChatSessionOut(id=s.id, title=s.title, created_at=s.created_at, updated_at=s.updated_at)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(svc.get_session(db, user, session_id))
    commit(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/messages")
def ask(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Ask a question. The answer streams back as server-sent events (see `svc.stream_answer`).
    Validation, access and rate-limit errors are ordinary JSON errors, before the stream starts."""
    turn = svc.prepare(db, user, body.message, body.session_id)
    return StreamingResponse(svc.stream_answer(db, turn), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/messages/{message_id}/feedback", response_model=ChatMessageOut)
def feedback(message_id: int, body: FeedbackIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    out = svc.set_feedback(db, user, message_id, body.value)
    commit(db)
    return out
