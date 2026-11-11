"""Course materials: teachers share files or links with a course section; its students see them.

Files are stored under UPLOADS_DIR/materials with a random name, never the uploaded one, and are
served only to the course teacher, the section's enrolled students and admins.
"""
import secrets
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models import CourseOffering, Enrollment, Material, Section, User
from app.models.enums import RoleName
from app.schemas.engagement import MaterialOut
from app.services.academic import current_semester
from app.services.errors import NotFound, ServiceError
from app.services.notify import notify

ALLOWED = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".txt", ".md", ".zip", ".png", ".jpg",
           ".jpeg", ".c", ".cpp", ".py", ".java", ".sql"}
BACKEND = Path(__file__).resolve().parents[2]


def storage_dir() -> Path:
    base = Path(get_settings().uploads_dir)
    folder = (base if base.is_absolute() else BACKEND / base) / "materials"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _options():
    return (joinedload(Material.offering).joinedload(CourseOffering.course),
            joinedload(Material.offering).joinedload(CourseOffering.section).joinedload(Section.batch))


def to_out(db: Session, rows: list[Material], viewer: User) -> list[MaterialOut]:
    names = dict(db.execute(select(User.id, User.full_name)
                            .where(User.id.in_({m.uploaded_by for m in rows if m.uploaded_by}))).all())
    return [MaterialOut(id=m.id, offering_id=m.offering_id, course_code=m.offering.course.code,
                        course_title=m.offering.course.title, section=m.offering.section.label, title=m.title,
                        description=m.description, file_name=m.file_name, file_size=m.file_size, link=m.link,
                        uploaded_by=names.get(m.uploaded_by), created_at=m.created_at,
                        can_delete=viewer.role_name == RoleName.ADMIN or m.uploaded_by == viewer.id)
            for m in rows]


def _current_offerings(db: Session, user: User) -> set[int]:
    sem = current_semester(db)
    if sem is None:
        return set()
    if user.role_name == RoleName.TEACHER:
        return set(db.scalars(select(CourseOffering.id).where(CourseOffering.teacher_id == user.id,
                                                              CourseOffering.semester_id == sem.id)).all())
    return set(db.scalars(select(Enrollment.offering_id).join(CourseOffering)
                          .where(Enrollment.student_id == user.id, CourseOffering.semester_id == sem.id)).all())


def list_for(db: Session, user: User, offering_id: int | None = None) -> list[MaterialOut]:
    ids = _current_offerings(db, user)
    if offering_id is not None:
        ids &= {offering_id}
    if not ids:
        return []
    rows = db.scalars(select(Material).where(Material.offering_id.in_(ids)).options(*_options())
                      .order_by(Material.created_at.desc(), Material.id.desc())).all()
    return to_out(db, list(rows), user)


def can_access(db: Session, user: User, m: Material) -> bool:
    if user.role_name == RoleName.ADMIN:
        return True
    o = db.get(CourseOffering, m.offering_id)
    if user.role_name == RoleName.TEACHER:
        return o is not None and o.teacher_id == user.id
    return db.scalar(select(Enrollment.id).where(Enrollment.offering_id == m.offering_id,
                                                 Enrollment.student_id == user.id)) is not None


def get(db: Session, user: User, material_id: int) -> Material:
    m = db.get(Material, material_id)
    if m is None or not can_access(db, user, m):
        raise NotFound("Material not found.")
    return m


def file_path(m: Material) -> Path:
    if not m.file_path:
        raise NotFound("This material is a link, not a file.")
    p = storage_dir() / Path(m.file_path).name
    if not p.is_file():
        raise NotFound("The file is missing on the server. Ask your teacher to upload it again.")
    return p


async def create(db: Session, teacher: User, *, offering_id: int, title: str, description: str | None,
                 link: str | None, upload: UploadFile | None) -> Material:
    if offering_id not in _current_offerings(db, teacher):
        raise NotFound("Course section not found among your classes this semester.")
    title = (title or "").strip()
    if not 3 <= len(title) <= 200:
        raise ServiceError("Give the material a title of 3 to 200 characters.")
    link = (link or "").strip() or None
    if link and not link.lower().startswith(("http://", "https://")):
        raise ServiceError("Links must start with http:// or https://.")
    if link and len(link) > 500:
        raise ServiceError("That link is too long.")
    has_file = upload is not None and bool(upload.filename)
    if not has_file and not link:
        raise ServiceError("Attach a file or add a link.")
    m = Material(offering_id=offering_id, uploaded_by=teacher.id, title=title,
                 description=(description or "").strip()[:2000] or None, link=link)
    if has_file:
        name = Path(upload.filename).name
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED:
            raise ServiceError(f"{ext or 'That file type'} files can't be shared. Use PDF, Office documents, "
                               "images, text, code or a ZIP.")
        limit = get_settings().max_upload_mb * 1024 * 1024
        data = await upload.read(limit + 1)
        if len(data) > limit:
            raise ServiceError(f"The file is larger than {get_settings().max_upload_mb} MB.")
        if not data:
            raise ServiceError("The file is empty.")
        stored = f"{secrets.token_hex(16)}{ext}"
        (storage_dir() / stored).write_bytes(data)
        m.file_path, m.file_name, m.file_size = stored, name[:255], len(data)
    db.add(m)
    db.flush()
    o = db.scalar(select(CourseOffering).where(CourseOffering.id == offering_id).options(
        joinedload(CourseOffering.course)))
    students = db.scalars(select(Enrollment.student_id).where(Enrollment.offering_id == offering_id)).all()
    notify(db, students, "material", f"New material for {o.course.code}: {title}",
           f"{teacher.full_name} shared {'a file' if has_file else 'a link'}.", "/student/notices?tab=materials")
    return m


def delete(db: Session, user: User, m: Material) -> None:
    if not (user.role_name == RoleName.ADMIN or m.uploaded_by == user.id):
        raise ServiceError("Only the teacher who shared it can delete this material.", 403)
    if m.file_path:
        try:
            (storage_dir() / Path(m.file_path).name).unlink(missing_ok=True)
        except OSError:
            pass
    db.delete(m)
