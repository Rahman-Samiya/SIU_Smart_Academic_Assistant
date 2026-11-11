"""Teacher and student accounts. Accounts are deactivated rather than deleted, so
their history (attendance, duties, quiz results) stays intact."""
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_admin
from app.api.v1.admin.common import PageParams, commit, paginate
from app.db.session import get_db
from app.models import Batch, CourseOffering, Enrollment, Section, StudentProfile, TeacherProfile, User
from app.schemas import admin as s
from app.services import users as svc
from app.services.academic import current_semester
from app.services.audit import changed, record
from app.services.enrollment import weekly_slots
from app.services.errors import NotFound

router = APIRouter(tags=["admin: users"])


# --- Serialisers ------------------------------------------------------------------------

def teacher_out(db: Session, u: User, semester_id: int | None) -> s.TeacherOut:
    tp = u.teacher_profile
    offerings = []
    if semester_id:
        offerings = db.scalars(select(CourseOffering).options(joinedload(CourseOffering.course)).where(
            CourseOffering.teacher_id == u.id, CourseOffering.semester_id == semester_id)).all()
    return s.TeacherOut(
        id=u.id, email=u.email, full_name=u.full_name, full_name_bn=u.full_name_bn, phone=u.phone,
        is_active=u.is_active, last_login_at=u.last_login_at, department_id=tp.department_id,
        department_code=tp.department.code, employee_code=tp.employee_code, designation=tp.designation,
        aliases=list(tp.aliases or []), max_weekly_slots=tp.max_weekly_slots,
        weekly_slots=sum(weekly_slots(o.course) for o in offerings), sections=len(offerings),
    )


def student_out(db: Session, u: User, semester_id: int | None) -> s.StudentOut:
    sp = u.student_profile
    courses = 0
    if semester_id:
        courses = db.scalar(select(func.count()).select_from(Enrollment).join(CourseOffering).where(
            Enrollment.student_id == u.id, CourseOffering.semester_id == semester_id)) or 0
    return s.StudentOut(
        id=u.id, email=u.email, full_name=u.full_name, full_name_bn=u.full_name_bn, phone=u.phone,
        is_active=u.is_active, last_login_at=u.last_login_at, student_no=sp.student_no, roll_no=sp.roll_no,
        section_id=sp.section_id, section_label=sp.section.label, batch_id=sp.section.batch_id,
        department_code=sp.section.batch.department.code, is_irregular=sp.is_irregular, courses=courses,
    )


def _teacher_or_404(db: Session, user_id: int) -> User:
    u = db.get(User, user_id)
    if u is None or u.teacher_profile is None:
        raise NotFound("Teacher not found.")
    return u


def _student_or_404(db: Session, user_id: int) -> User:
    u = db.get(User, user_id)
    if u is None or u.student_profile is None:
        raise NotFound("Student not found.")
    return u


def _sem_id(db: Session) -> int | None:
    sem = current_semester(db)
    return sem.id if sem else None


def _like(q: str | None) -> str | None:
    return f"%{q.strip()}%" if q and q.strip() else None


# --- Teachers ---------------------------------------------------------------------------

@router.get("/teachers", response_model=s.Page[s.TeacherOut])
def list_teachers(pg: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                  department_id: int | None = None, is_active: bool | None = None,
                  _: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = (select(User).join(TeacherProfile, TeacherProfile.user_id == User.id)
            .options(joinedload(User.teacher_profile).joinedload(TeacherProfile.department)))
    if like := _like(q):
        stmt = stmt.where(or_(User.full_name.ilike(like), User.email.ilike(like),
                              TeacherProfile.employee_code.ilike(like)))
    if department_id:
        stmt = stmt.where(TeacherProfile.department_id == department_id)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    sem = _sem_id(db)
    return paginate(db, stmt.order_by(User.full_name), pg, lambda u: teacher_out(db, u, sem))


@router.get("/teachers/{user_id}", response_model=s.TeacherOut)
def get_teacher(user_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return teacher_out(db, _teacher_or_404(db, user_id), _sem_id(db))


@router.post("/teachers", response_model=s.TeacherOut, status_code=status.HTTP_201_CREATED)
def create_teacher(body: s.TeacherIn, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    user = svc.create_teacher(db, body)
    record(db, admin, "create", "teacher", user.id, after=svc.teacher_snapshot(user), request=request)
    commit(db)
    return teacher_out(db, user, _sem_id(db))


@router.patch("/teachers/{user_id}", response_model=s.TeacherOut)
def update_teacher(user_id: int, body: s.TeacherPatch, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    user = _teacher_or_404(db, user_id)
    before = svc.teacher_snapshot(user)
    svc.update_teacher(db, user, body)
    db.refresh(user)
    old, new = changed(before, svc.teacher_snapshot(user))
    if new:
        record(db, admin, "update", "teacher", user.id, before=old, after=new, request=request)
    commit(db)
    return teacher_out(db, user, _sem_id(db))


# --- Students ---------------------------------------------------------------------------

@router.get("/students", response_model=s.Page[s.StudentOut])
def list_students(pg: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                  department_id: int | None = None, batch_id: int | None = None, section_id: int | None = None,
                  is_active: bool | None = None, irregular: bool | None = None,
                  _: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = (select(User).join(StudentProfile, StudentProfile.user_id == User.id)
            .join(Section, Section.id == StudentProfile.section_id).join(Batch, Batch.id == Section.batch_id)
            .options(joinedload(User.student_profile).joinedload(StudentProfile.section)
                     .joinedload(Section.batch).joinedload(Batch.department)))
    if like := _like(q):
        stmt = stmt.where(or_(User.full_name.ilike(like), User.email.ilike(like),
                              StudentProfile.student_no.ilike(like)))
    if department_id:
        stmt = stmt.where(Batch.department_id == department_id)
    if batch_id:
        stmt = stmt.where(Section.batch_id == batch_id)
    if section_id:
        stmt = stmt.where(StudentProfile.section_id == section_id)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if irregular is not None:
        stmt = stmt.where(StudentProfile.is_irregular.is_(irregular))
    sem = _sem_id(db)
    stmt = stmt.order_by(Batch.code, Section.name, StudentProfile.roll_no)
    return paginate(db, stmt, pg, lambda u: student_out(db, u, sem))


@router.get("/students/{user_id}", response_model=s.StudentOut)
def get_student(user_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    return student_out(db, _student_or_404(db, user_id), _sem_id(db))


@router.post("/students", response_model=s.StudentOut, status_code=status.HTTP_201_CREATED)
def create_student(body: s.StudentIn, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    user = svc.create_student(db, body)
    record(db, admin, "create", "student", user.id, after=svc.student_snapshot(user), request=request)
    commit(db)
    return student_out(db, user, _sem_id(db))


@router.patch("/students/{user_id}", response_model=s.StudentOut)
def update_student(user_id: int, body: s.StudentPatch, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    user = _student_or_404(db, user_id)
    before = svc.student_snapshot(user)
    svc.update_student(db, user, body)
    db.refresh(user)
    old, new = changed(before, svc.student_snapshot(user))
    if new:
        record(db, admin, "update", "student", user.id, before=old, after=new, request=request)
    commit(db)
    return student_out(db, user, _sem_id(db))


# --- Password reset -----------------------------------------------------------------------

@router.post("/users/{user_id}/reset-password", response_model=s.MessageOut)
def reset_password(user_id: int, body: s.ResetPasswordIn, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found.")
    described = svc.reset_password(db, user, body.password)
    record(db, admin, "reset_password", user.role_name, user.id, after={"email": user.email}, request=request)
    commit(db)
    return s.MessageOut(message=f"Password reset to {described}. The user has been signed out everywhere.")
