"""Notice board (everyone reads; admins and teachers post) and course materials."""
from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles, require_teacher
from app.api.v1.admin.common import commit
from app.db.session import get_db
from app.models import Notice, User
from app.models.enums import RoleName
from app.schemas.dashboard import NoticeOut
from app.schemas.engagement import AudienceOption, MaterialOut, NoticeIn, NoticeList, NoticePatch
from app.services import materials
from app.services import notices as svc
from app.services.audit import record

router = APIRouter(tags=["notices"])
require_poster = require_roles(RoleName.ADMIN, RoleName.TEACHER)


@router.get("/notices", response_model=NoticeList)
def list_notices(q: str | None = Query(None, max_length=100), page: int = Query(1, ge=1),
                 page_size: int = Query(20, ge=1, le=100), user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    items, total = svc.notice_page(db, user, q=q, page=page, size=page_size)
    return NoticeList(items=items, total=total, page=page, page_size=page_size)


@router.get("/notices/manage", response_model=list[NoticeOut])
def manage(state: str | None = Query(None, pattern="^(draft|scheduled|live|expired)$"),
           user: User = Depends(require_poster), db: Session = Depends(get_db)):
    return svc.managed(db, user, state=state)


@router.get("/notices/audiences", response_model=list[AudienceOption])
def audiences(user: User = Depends(require_poster), db: Session = Depends(get_db)):
    return svc.audience_options(db, user)


def _one(db: Session, n: Notice, user: User) -> NoticeOut:
    return svc.to_out(db, [n], user)[0]


@router.post("/notices", response_model=NoticeOut, status_code=status.HTTP_201_CREATED)
def create(body: NoticeIn, request: Request, user: User = Depends(require_poster), db: Session = Depends(get_db)):
    n = svc.create(db, user, body)
    out = _one(db, n, user)
    record(db, user, "create", "notice", n.id, request=request,
           after={"title": n.title, "audience": out.target_label, "state": out.state})
    commit(db)
    return out


@router.patch("/notices/{notice_id}", response_model=NoticeOut)
def update(notice_id: int, body: NoticePatch, request: Request, user: User = Depends(require_poster),
           db: Session = Depends(get_db)):
    n = svc.get_for_edit(db, user, notice_id)
    before = {"title": n.title, "state": svc.state_of(n), "pinned": n.is_pinned}
    svc.update(db, user, n, body)
    record(db, user, "update", "notice", n.id, request=request, before=before,
           after={"title": n.title, "state": svc.state_of(n), "pinned": n.is_pinned})
    commit(db)
    return _one(db, n, user)


@router.delete("/notices/{notice_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete(notice_id: int, request: Request, user: User = Depends(require_poster), db: Session = Depends(get_db)):
    n = svc.get_for_edit(db, user, notice_id)
    record(db, user, "delete", "notice", n.id, request=request, before={"title": n.title})
    db.delete(n)
    commit(db)


# --- Course materials --------------------------------------------------------------------------------------------

@router.get("/materials", response_model=list[MaterialOut])
def list_materials(offering_id: int | None = None, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    return materials.list_for(db, user, offering_id)


@router.post("/materials", response_model=MaterialOut, status_code=status.HTTP_201_CREATED)
async def add_material(request: Request, offering_id: int = Form(...), title: str = Form(...),
                       description: str | None = Form(None), link: str | None = Form(None),
                       file: UploadFile | None = File(None), user: User = Depends(require_teacher),
                       db: Session = Depends(get_db)):
    m = await materials.create(db, user, offering_id=offering_id, title=title, description=description, link=link,
                               upload=file)
    record(db, user, "create", "material", m.id, request=request,
           after={"title": m.title, "file": m.file_name, "link": m.link})
    commit(db)
    db.refresh(m)
    return materials.to_out(db, [m], user)[0]


@router.delete("/materials/{material_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_material(material_id: int, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    m = materials.get(db, user, material_id)
    record(db, user, "delete", "material", m.id, request=request, before={"title": m.title, "file": m.file_name})
    materials.delete(db, user, m)
    commit(db)


@router.get("/materials/{material_id}/download", response_class=FileResponse)
def download(material_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = materials.get(db, user, material_id)
    return FileResponse(materials.file_path(m), filename=m.file_name or "material",
                        media_type="application/octet-stream")
