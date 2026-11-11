"""Helpers shared by the admin routers: pagination and safe commits."""
from collections.abc import Callable
from typing import Any

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.schemas.admin import Page
from app.services.errors import Conflict


class PageParams:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200)):
        self.page = page
        self.page_size = page_size


def paginate(db: Session, stmt: Select, pg: PageParams, serialize: Callable[[Any], Any]) -> Page:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(stmt.limit(pg.page_size).offset((pg.page - 1) * pg.page_size)).unique().all()
    return Page(items=[serialize(r) for r in rows], total=total, page=pg.page, page_size=pg.page_size)


def commit(db: Session) -> None:
    """Commit, turning a database constraint failure into a 409 the UI can show."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        text = str(exc.orig).lower()
        if "duplicate" in text or "unique" in text:
            raise Conflict("That value is already used by another record.") from exc
        if "foreign key" in text:
            raise Conflict("This record is still used elsewhere, or refers to something that doesn't exist.") from exc
        raise Conflict("The change conflicts with existing data.") from exc


def parse_bool(raw: str | None) -> bool | None:
    if raw is None or raw == "":
        return None
    return raw.lower() in ("1", "true", "yes", "on")
