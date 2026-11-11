"""Endpoints for the signed-in user regardless of role (notifications and their email setting)."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.admin.common import commit
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Notification, User
from app.schemas.engagement import PreferencesIn, PreferencesOut
from app.schemas.routine import MarkReadIn, NotificationList, NotificationOut

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/notifications", response_model=NotificationList)
def notifications(limit: int = 20, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    unread = db.scalar(select(func.count()).where(Notification.user_id == user.id,
                                                  Notification.is_read.is_(False))) or 0
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)
                      .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(min(limit, 100))).all()
    return NotificationList(unread=unread, items=[
        NotificationOut(id=n.id, kind=n.kind, title=n.title, body=n.body, link=n.link, is_read=n.is_read,
                        created_at=n.created_at) for n in rows])


@router.post("/notifications/read", response_model=NotificationList)
def mark_read(body: MarkReadIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = update(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False))
    if body.ids:
        stmt = stmt.where(Notification.id.in_(body.ids))
    db.execute(stmt.values(is_read=True))
    commit(db)
    return notifications(20, user, db)


@router.get("/preferences", response_model=PreferencesOut)
def preferences(user: User = Depends(get_current_user)):
    return PreferencesOut(email=user.email, email_notifications=user.email_notifications,
                          email_available=get_settings().email_enabled)


@router.put("/preferences", response_model=PreferencesOut)
def set_preferences(body: PreferencesIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.email_notifications = body.email_notifications
    db.add(user)
    commit(db)
    return preferences(user)
