"""A small CRUD router factory for the admin's academic resources.

Each resource gets: list (search, filters, pagination), get, create, update and
delete, with duplicate checks, "still in use" checks, audit logging and a single
transaction per request.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.api.v1.admin.common import PageParams, commit, paginate, parse_bool
from app.db.session import get_db
from app.models import User
from app.schemas.admin import Page
from app.services.audit import changed, record, snapshot
from app.services.errors import Conflict, NotFound

Validator = Callable[[Session, dict[str, Any], Any | None], None]


@dataclass
class Resource:
    model: Any
    path: str  # URL segment, e.g. "courses"
    entity: str  # audit entity_type, e.g. "course"
    label: str  # "Course", used in messages
    create: type
    update: type
    out: type
    serialize: Callable[[Session, Any], Any]
    fields: list[str]  # model fields set from the request (and logged in the audit)
    unique: list[tuple[tuple[str, ...], str]] = field(default_factory=list)  # (fields, message with {field})
    search: list[Any] = field(default_factory=list)  # columns for ?q=
    filters: dict[str, tuple[Any, type]] = field(default_factory=dict)  # ?param= -> (column, int|bool|str)
    order_by: list[Any] = field(default_factory=list)
    in_use: list[tuple[Callable[[Session, Any], int], str]] = field(default_factory=list)
    nullable: set[str] = field(default_factory=set)  # fields a PATCH may set to null
    extra_fields: set[str] = field(default_factory=set)  # request fields handled by after_save
    validate: Validator | None = None
    after_save: Callable[[Session, Any, dict[str, Any], bool], None] | None = None


def count_where(column) -> Callable[[Session, Any], int]:
    """in_use helper: number of rows whose `column` points at the object."""
    return lambda db, obj: db.scalar(select(func.count()).where(column == obj.id)) or 0


def build_router(spec: Resource) -> APIRouter:
    router = APIRouter(prefix=f"/{spec.path}", tags=[f"admin: {spec.path}"])
    Create, Patch, Out = spec.create, spec.update, spec.out

    def get_or_404(db: Session, item_id: int):
        obj = db.get(spec.model, item_id)
        if obj is None:
            raise NotFound(f"{spec.label} not found.")
        return obj

    def check_unique(db: Session, data: dict[str, Any], obj) -> None:
        for fields, message in spec.unique:
            if not all(data.get(f) is not None for f in fields):
                continue
            stmt = select(spec.model.id).where(*[getattr(spec.model, f) == data[f] for f in fields])
            if obj is not None:
                stmt = stmt.where(spec.model.id != obj.id)
            if db.scalar(stmt.limit(1)) is not None:
                raise Conflict(message.format(**data))

    @router.get("", response_model=Page[Out])
    def list_items(request: Request, pg: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                   _: User = Depends(require_admin), db: Session = Depends(get_db)):
        stmt = select(spec.model)
        if q and q.strip() and spec.search:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(*[col.ilike(like) for col in spec.search]))
        for param, (col, kind) in spec.filters.items():
            raw = request.query_params.get(param)
            if raw in (None, ""):
                continue
            if kind is bool:
                stmt = stmt.where(col.is_(parse_bool(raw)))
            elif kind is int:
                if not raw.isdigit():
                    raise Conflict(f"Filter {param} must be a number.", status_code=422)
                stmt = stmt.where(col == int(raw))
            else:
                stmt = stmt.where(col == raw)
        stmt = stmt.order_by(*spec.order_by)
        return paginate(db, stmt, pg, lambda o: spec.serialize(db, o))

    @router.get("/{item_id}", response_model=Out)
    def get_item(item_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
        return spec.serialize(db, get_or_404(db, item_id))

    @router.post("", response_model=Out, status_code=status.HTTP_201_CREATED)
    def create_item(body: Create, request: Request, admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
        data = body.model_dump()
        extra = {k: data.pop(k) for k in list(data) if k in spec.extra_fields}
        if spec.validate:
            spec.validate(db, data, None)
        check_unique(db, data, None)
        obj = spec.model(**data)
        db.add(obj)
        db.flush()
        if spec.after_save:
            spec.after_save(db, obj, extra, True)
        record(db, admin, "create", spec.entity, obj.id, after=snapshot(obj, spec.fields), request=request)
        commit(db)
        db.refresh(obj)
        return spec.serialize(db, obj)

    @router.patch("/{item_id}", response_model=Out)
    def update_item(item_id: int, body: Patch, request: Request, admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
        obj = get_or_404(db, item_id)
        incoming = body.model_dump(exclude_unset=True)
        updates = {k: v for k, v in incoming.items()
                   if k in spec.fields and (v is not None or k in spec.nullable)}
        before = snapshot(obj, spec.fields)  # JSON-safe copy for the audit log
        current = {f: getattr(obj, f) for f in spec.fields}  # real values (dates, enums, ...)
        merged = {**current, **updates}
        if spec.validate:
            spec.validate(db, merged, obj)  # may normalise values in `merged`
        check_unique(db, merged, obj)
        for key in spec.fields:
            if key in updates or merged.get(key) != current.get(key):
                setattr(obj, key, merged[key])
        db.flush()
        if spec.after_save:
            spec.after_save(db, obj, {}, False)
        old, new = changed(before, snapshot(obj, spec.fields))
        if new:
            record(db, admin, "update", spec.entity, obj.id, before=old, after=new, request=request)
        commit(db)
        db.refresh(obj)
        return spec.serialize(db, obj)

    @router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
    def delete_item(item_id: int, request: Request, admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
        obj = get_or_404(db, item_id)
        for counter, what in spec.in_use:
            n = counter(db, obj)
            if n:
                raise Conflict(f"Can't delete this {spec.label.lower()}: {n} {what} still use it.")
        before = snapshot(obj, spec.fields)
        db.delete(obj)
        record(db, admin, "delete", spec.entity, item_id, before=before, request=request)
        commit(db)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
