"""Notices: who can see them, who can post them, and announcing them to their audience.

Audiences: everyone, a department (its teachers and students), a batch or a section (students),
or one course section (its enrolled students). Admins post to any audience; teachers post to
their own course sections. A notice is a draft (no publish time), scheduled (publish time in the
future), live, or expired. Its audience is notified once, when it goes live: right away, or by
the background jobs for a scheduled notice.
"""
from collections import defaultdict

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.db.base import utcnow
from app.models import (
    Batch, Course, CourseOffering, Department, Enrollment, Notice, Role, Section, StudentProfile, TeacherProfile, User,
)
from app.models.enums import NoticeTarget, RoleName
from app.schemas.dashboard import NoticeOut
from app.schemas.engagement import AudienceOption, NoticeIn, NoticePatch
from app.services.academic import current_semester
from app.services.errors import NotFound, ServiceError
from app.services.notify import notify

PAGE_LINK = {RoleName.STUDENT.value: "/student/notices", RoleName.TEACHER.value: "/teacher/notices",
             RoleName.ADMIN.value: "/admin/notices"}


# --- Visibility -------------------------------------------------------------------------------------------------

def _audience_clause(db: Session, user: User):
    clauses = [Notice.target_type == NoticeTarget.ALL]
    if user.role_name == RoleName.STUDENT and (sp := user.student_profile):
        batch = sp.section.batch
        offering_ids = select(Enrollment.offering_id).where(Enrollment.student_id == sp.user_id)
        clauses += [
            and_(Notice.target_type == NoticeTarget.DEPARTMENT, Notice.target_id == batch.department_id),
            and_(Notice.target_type == NoticeTarget.BATCH, Notice.target_id == batch.id),
            and_(Notice.target_type == NoticeTarget.SECTION, Notice.target_id == sp.section_id),
            and_(Notice.target_type == NoticeTarget.OFFERING, Notice.target_id.in_(offering_ids)),
        ]
    elif user.role_name == RoleName.TEACHER and (tp := user.teacher_profile):
        mine = select(CourseOffering.id).where(CourseOffering.teacher_id == tp.user_id)
        clauses += [
            and_(Notice.target_type == NoticeTarget.DEPARTMENT, Notice.target_id == tp.department_id),
            and_(Notice.target_type == NoticeTarget.OFFERING, Notice.target_id.in_(mine)),
        ]
    elif user.role_name == RoleName.ADMIN:
        return Notice.id.is_not(None)  # admins see everything
    return or_(*clauses)


def _live():
    now = utcnow()
    return and_(Notice.published_at.is_not(None), Notice.published_at <= now,
                or_(Notice.expires_at.is_(None), Notice.expires_at > now))


def state_of(n: Notice) -> str:
    now = utcnow()
    if n.published_at is None:
        return "draft"
    if n.published_at > now:
        return "scheduled"
    if n.expires_at is not None and n.expires_at <= now:
        return "expired"
    return "live"


def can_edit(user: User, n: Notice) -> bool:
    return user.role_name == RoleName.ADMIN or n.author_id == user.id


class _Labels:
    """Looks up audience labels for a page of notices in a few queries."""

    def __init__(self, db: Session, notices: list[Notice]):
        ids: dict[NoticeTarget, set[int]] = defaultdict(set)
        for n in notices:
            if n.target_id is not None:
                ids[n.target_type].add(n.target_id)
        self.dept = dict(db.execute(select(Department.id, Department.code)
                                    .where(Department.id.in_(ids[NoticeTarget.DEPARTMENT]))).all())
        self.batch = dict(db.execute(select(Batch.id, Batch.code).where(Batch.id.in_(ids[NoticeTarget.BATCH]))).all())
        self.section = {s.id: s.label for s in db.scalars(
            select(Section).where(Section.id.in_(ids[NoticeTarget.SECTION])).options(joinedload(Section.batch))).all()}
        self.offering = {o.id: f"{o.course.code} · {o.section.label}" for o in db.scalars(
            select(CourseOffering).where(CourseOffering.id.in_(ids[NoticeTarget.OFFERING]))
            .options(joinedload(CourseOffering.course),
                     joinedload(CourseOffering.section).joinedload(Section.batch))).all()}
        authors = {n.author_id for n in notices if n.author_id}
        self.author = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(authors))).all())

    def target(self, n: Notice) -> str:
        t = n.target_type
        if t == NoticeTarget.ALL:
            return "Everyone"
        if t == NoticeTarget.DEPARTMENT:
            return f"{self.dept.get(n.target_id, '?')} department"
        if t == NoticeTarget.BATCH:
            return f"Batch {self.batch.get(n.target_id, '?')}"
        if t == NoticeTarget.SECTION:
            return f"Section {self.section.get(n.target_id, '?')}"
        return self.offering.get(n.target_id, "Course section")


def to_out(db: Session, rows: list[Notice], viewer: User | None = None) -> list[NoticeOut]:
    labels = _Labels(db, rows)
    return [NoticeOut(id=n.id, title=n.title, body=n.body, target_type=n.target_type.value, target_id=n.target_id,
                      target_label=labels.target(n), is_pinned=n.is_pinned, published_at=n.published_at,
                      expires_at=n.expires_at, author=labels.author.get(n.author_id), state=state_of(n),
                      can_edit=bool(viewer and can_edit(viewer, n)))
            for n in rows]


def visible_notices(db: Session, user: User, limit: int = 5) -> list[NoticeOut]:
    rows = db.scalars(select(Notice).where(_audience_clause(db, user), _live())
                      .order_by(Notice.is_pinned.desc(), Notice.published_at.desc()).limit(limit)).all()
    return to_out(db, list(rows))


def notice_page(db: Session, user: User, *, q: str | None, page: int, size: int) -> tuple[list[NoticeOut], int]:
    stmt = select(Notice).where(_audience_clause(db, user), _live())
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Notice.title.ilike(like), Notice.body.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Notice.is_pinned.desc(), Notice.published_at.desc(), Notice.id.desc())
                      .limit(size).offset((page - 1) * size)).all()
    return to_out(db, list(rows), user), total


def managed(db: Session, user: User, *, state: str | None = None) -> list[NoticeOut]:
    """Notices the user can manage: every notice for admins, their own for teachers."""
    stmt = select(Notice)
    if user.role_name != RoleName.ADMIN:
        stmt = stmt.where(Notice.author_id == user.id)
    rows = db.scalars(stmt.order_by(Notice.created_at.desc(), Notice.id.desc()).limit(300)).all()
    out = to_out(db, list(rows), user)
    return [n for n in out if state in (None, "", n.state)]


# --- Audiences --------------------------------------------------------------------------------------------------

def _students_where(*conds) -> select:
    return (select(User.id).join(StudentProfile, StudentProfile.user_id == User.id)
            .join(Section, Section.id == StudentProfile.section_id).join(Batch, Batch.id == Section.batch_id)
            .where(User.is_active.is_(True), *conds))


def audience(db: Session, target_type: NoticeTarget, target_id: int | None) -> dict[str, list[int]]:
    """Active users a notice reaches, grouped by role."""
    out: dict[str, list[int]] = {}
    if target_type == NoticeTarget.ALL:
        for role in (RoleName.STUDENT, RoleName.TEACHER):
            out[role.value] = list(db.scalars(select(User.id).join(Role).where(Role.name == role.value,
                                                                               User.is_active.is_(True))).all())
    elif target_type == NoticeTarget.DEPARTMENT:
        out[RoleName.STUDENT.value] = list(db.scalars(_students_where(Batch.department_id == target_id)).all())
        out[RoleName.TEACHER.value] = list(db.scalars(
            select(User.id).join(TeacherProfile, TeacherProfile.user_id == User.id)
            .where(User.is_active.is_(True), TeacherProfile.department_id == target_id)).all())
    elif target_type == NoticeTarget.BATCH:
        out[RoleName.STUDENT.value] = list(db.scalars(_students_where(Batch.id == target_id)).all())
    elif target_type == NoticeTarget.SECTION:
        out[RoleName.STUDENT.value] = list(db.scalars(_students_where(Section.id == target_id)).all())
    else:
        out[RoleName.STUDENT.value] = list(db.scalars(
            select(User.id).join(Enrollment, Enrollment.student_id == User.id)
            .where(User.is_active.is_(True), Enrollment.offering_id == target_id)).all())
    return out


def audience_options(db: Session, user: User) -> list[AudienceOption]:
    """Audiences the user may post to, with how many people each reaches."""
    opts: list[AudienceOption] = []
    sem = current_semester(db)
    if user.role_name == RoleName.ADMIN:
        students = dict(db.execute(select(Batch.department_id, func.count()).select_from(StudentProfile)
                                   .join(Section, Section.id == StudentProfile.section_id)
                                   .join(Batch, Batch.id == Section.batch_id).group_by(Batch.department_id)).all())
        teachers = dict(db.execute(select(TeacherProfile.department_id, func.count())
                                   .group_by(TeacherProfile.department_id)).all())
        everyone = sum(len(v) for v in audience(db, NoticeTarget.ALL, None).values())
        opts.append(AudienceOption(target_type=NoticeTarget.ALL, target_id=None, label="Everyone", people=everyone))
        for d in db.scalars(select(Department).order_by(Department.code)).all():
            opts.append(AudienceOption(target_type=NoticeTarget.DEPARTMENT, target_id=d.id,
                                       label=f"{d.code} department", people=students.get(d.id, 0) + teachers.get(d.id, 0)))
        per_batch = dict(db.execute(select(Section.batch_id, func.count()).select_from(StudentProfile)
                                    .join(Section, Section.id == StudentProfile.section_id)
                                    .group_by(Section.batch_id)).all())
        per_section = dict(db.execute(select(StudentProfile.section_id, func.count())
                                      .group_by(StudentProfile.section_id)).all())
        for b in db.scalars(select(Batch).options(joinedload(Batch.sections)).order_by(Batch.code)).unique().all():
            opts.append(AudienceOption(target_type=NoticeTarget.BATCH, target_id=b.id, label=f"Batch {b.code}",
                                       people=per_batch.get(b.id, 0)))
            for s in b.sections:
                opts.append(AudienceOption(target_type=NoticeTarget.SECTION, target_id=s.id,
                                           label=f"Section {b.code} {s.name}", people=per_section.get(s.id, 0)))
    if sem is not None:
        stmt = (select(CourseOffering).where(CourseOffering.semester_id == sem.id)
                .options(joinedload(CourseOffering.course),
                         joinedload(CourseOffering.section).joinedload(Section.batch)))
        if user.role_name != RoleName.ADMIN:
            stmt = stmt.where(CourseOffering.teacher_id == user.id)
        offerings = db.scalars(stmt).all()
        enrolled = dict(db.execute(select(Enrollment.offering_id, func.count())
                                   .where(Enrollment.offering_id.in_([o.id for o in offerings]))
                                   .group_by(Enrollment.offering_id)).all())
        for o in sorted(offerings, key=lambda o: (o.course.code, o.section.label)):
            opts.append(AudienceOption(target_type=NoticeTarget.OFFERING, target_id=o.id,
                                       label=f"{o.course.code} · {o.section.label}", people=enrolled.get(o.id, 0)))
    return opts


def _check_target(db: Session, user: User, target_type: NoticeTarget, target_id: int | None) -> None:
    if user.role_name != RoleName.ADMIN:
        sem = current_semester(db)
        o = db.get(CourseOffering, target_id) if target_type == NoticeTarget.OFFERING and target_id else None
        if o is None or o.teacher_id != user.id or sem is None or o.semester_id != sem.id:
            raise ServiceError("Teachers can post notices to their own course sections only.", 403)
        return
    model = {NoticeTarget.DEPARTMENT: Department, NoticeTarget.BATCH: Batch, NoticeTarget.SECTION: Section,
             NoticeTarget.OFFERING: CourseOffering}.get(target_type)
    if model is not None and db.get(model, target_id) is None:
        raise ServiceError("That audience doesn't exist any more.")


# --- Create, edit, announce -------------------------------------------------------------------------------------

def announce(db: Session, n: Notice) -> int:
    """Notify the notice's audience once it is live. Returns how many people were notified."""
    if n.notified_at is not None or state_of(n) != "live":
        return 0
    n.notified_at = utcnow()
    sent = 0
    preview = n.body if len(n.body) <= 160 else n.body[:157].rstrip() + "…"
    for role, ids in audience(db, n.target_type, n.target_id).items():
        ids = [i for i in ids if i != n.author_id]
        sent += notify(db, ids, "notice", n.title, preview, PAGE_LINK.get(role))
    return sent


def announce_due(db: Session) -> int:
    rows = db.scalars(select(Notice).where(Notice.notified_at.is_(None), _live())).all()
    return sum(announce(db, n) for n in rows)


def create(db: Session, user: User, data: NoticeIn) -> Notice:
    _check_target(db, user, data.target_type, data.target_id)
    now = utcnow()
    published = now if data.publish_now else data.published_at
    if data.expires_at and data.expires_at <= (published or now):
        raise ServiceError("The notice must expire after it is published.")
    pinned = data.is_pinned if user.role_name == RoleName.ADMIN else False
    n = Notice(author_id=user.id, title=data.title, body=data.body, target_type=data.target_type,
               target_id=data.target_id, is_pinned=pinned, published_at=published, expires_at=data.expires_at)
    db.add(n)
    db.flush()
    announce(db, n)
    return n


def get_for_edit(db: Session, user: User, notice_id: int) -> Notice:
    n = db.get(Notice, notice_id)
    if n is None or not can_edit(user, n):
        raise NotFound("Notice not found.")
    return n


def update(db: Session, user: User, n: Notice, data: NoticePatch) -> None:
    if data.title is not None:
        n.title = data.title
    if data.body is not None:
        n.body = data.body
    if data.is_pinned is not None and user.role_name == RoleName.ADMIN:
        n.is_pinned = data.is_pinned
    if data.clear_expiry:
        n.expires_at = None
    elif data.expires_at is not None:
        n.expires_at = data.expires_at
    if data.publish_now and state_of(n) in ("draft", "scheduled"):
        n.published_at = utcnow()
    if n.expires_at and n.published_at and n.expires_at <= n.published_at:
        raise ServiceError("The notice must expire after it is published.")
    db.flush()
    announce(db, n)


def course_code_of(db: Session, offering_id: int) -> str | None:
    return db.scalar(select(Course.code).join(CourseOffering, CourseOffering.course_id == Course.id)
                     .where(CourseOffering.id == offering_id))
