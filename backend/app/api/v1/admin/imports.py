"""Bulk import (CSV / Excel) and downloadable templates."""
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models import User
from app.schemas.admin import ImportResult
from app.services.importer import run_import, template_csv
from app.services.tabular import MAX_BYTES, read_table

router = APIRouter(prefix="/import", tags=["admin: import"])

Kind = Literal["students", "teachers", "courses", "rooms"]


@router.get("/{kind}/template", response_class=Response)
def download_template(kind: Kind, _: User = Depends(require_admin)):
    return Response(
        content=template_csv(kind).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="siu-{kind}-template.csv"'},
    )


@router.post("/{kind}", response_model=ImportResult)
async def import_file(kind: Kind, request: Request, file: UploadFile = File(...),
                      dry_run: bool = Query(True, description="Check only; nothing is saved"),
                      admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    content = await file.read(MAX_BYTES + 1)
    rows = read_table(file.filename or "", content)
    return run_import(db, kind, rows, actor=admin, filename=file.filename or kind, dry_run=dry_run, request=request)
