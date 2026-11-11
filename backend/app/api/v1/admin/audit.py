"""Audit log viewer."""
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.api.v1.admin.common import PageParams
from app.db.session import get_db
from app.models import AuditLog, User
from app.schemas.admin import AuditOut, Page
from app.services.audit import describe

router = APIRouter(prefix="/audit-logs", tags=["admin: audit"])


@router.get("", response_model=Page[AuditOut])
def list_audit(pg: PageParams = Depends(), entity_type: str | None = Query(None, max_length=60),
               action: str | None = Query(None, max_length=60), actor_id: int | None = None,
               date_from: date | None = None, date_to: date | None = None,
               _: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_id)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= datetime.combine(date_from, time.min))
    if date_to:
        stmt = stmt.where(AuditLog.created_at < datetime.combine(date_to + timedelta(days=1), time.min))
    stmt = stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())

    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.execute(stmt.limit(pg.page_size).offset((pg.page - 1) * pg.page_size)).all()
    items = [
        AuditOut(id=a.id, created_at=a.created_at, actor_id=a.actor_id, actor_name=name, action=a.action,
                 entity_type=a.entity_type, entity_id=a.entity_id, summary=describe(a.before_data, a.after_data),
                 before=a.before_data, after=a.after_data, ip=a.ip)
        for a, name in rows
    ]
    return Page(items=items, total=total, page=pg.page, page_size=pg.page_size)


@router.get("/facets")
def facets(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    """Distinct entity types and actions, for the filter dropdowns."""
    return {
        "entity_types": sorted(db.scalars(select(AuditLog.entity_type).distinct()).all()),
        "actions": sorted(db.scalars(select(AuditLog.action).distinct()).all()),
    }

