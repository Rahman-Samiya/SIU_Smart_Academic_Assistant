"""Course assignment: which teacher teaches which course to which section, per semester,
plus who is enrolled (regular students of the section and retake/irregular students)."""
from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_admin
from app.api.v1.admin.common import commit
from app.db.session import get_db
from app.models import (
    AttendanceSession, Batch, Course, CourseOffering, Enrollment, RoutineEntry, Section, Semester, StudentProfile,
    TeacherProfile, User,
)
from app.models.enums import EnrollType
from app.schemas import admin as s
from app.services.academic import current_semester
from app.services.audit import record
from app.services.enrollment import enroll_section_students, refresh_expected, weekly_slots
from app.services.errors import Conflict, NotFound, ServiceError

router = APIRouter(tags=["admin: course assignment"])


def _semester(db: Session, semester_id: int | None) -> Semester:
    sem = db.get(Semester, semester_id) if semester_id else current_semester(db)
    if sem is None:
        raise NotFound("No semester selected, and no semester is marked as current.")
    return sem


def _teacher(db: Session, teacher_id: int | None) -> TeacherProfile | None:
    if teacher_id is None:
        return None
    tp = db.get(TeacherProfile, teacher_id)
    if tp is None:
        raise NotFound("Teacher not found.")
    if not tp.user.is_active:
        raise ServiceError("This teacher's account is deactivated.", status_code=422)
    return tp


def _offering_or_404(db: Session, offering_id: int) -> CourseOffering:
    o = db.get(CourseOffering, offering_id)
    if o is None:
        raise NotFound("Course section not found.")
    return o


def offering_out(db: Session, o: CourseOffering) -> s.OfferingOut:
    counts = dict(db.execute(
        select(Enrollment.enroll_type, func.count()).where(Enrollment.offering_id == o.id)
        .group_by(Enrollment.enroll_type)).all())
    c = o.course
    return s.OfferingOut(
        id=o.id, semester_id=o.semester_id,
        course=s.OfferingCourse(id=c.id, code=c.code, title=c.title, course_type=c.course_type,
                                credit=float(c.credit), weekly_classes=c.weekly_classes,
                                lab_slot_span=c.lab_slot_span),
        section_id=o.section_id, section_label=o.section.label, batch_id=o.section.batch_id,
        teacher=(s.OfferingTeacher(id=o.teacher.user_id, full_name=o.teacher.user.full_name,
                                   employee_code=o.teacher.employee_code) if o.teacher else None),
        weekly_slots=weekly_slots(c), enrolled=sum(counts.values()),
        retakes=sum(n for t, n in counts.items() if t != EnrollType.REGULAR),
    )


def _snapshot(o: CourseOffering) -> dict:
    return {"label": f"{o.course.code} {o.section.label}", "semester_id": o.semester_id,
            "course_id": o.course_id, "section_id": o.section_id, "teacher_id": o.teacher_id}


@router.get("/offerings", response_model=list[s.OfferingOut])
def list_offerings(semester_id: int | None = None, department_id: int | None = None, batch_id: int | None = None,
                   section_id: int | None = None, teacher_id: int | None = None, unassigned: bool = False,
                   _: User = Depends(require_admin), db: Session = Depends(get_db)):
    sem = _semester(db, semester_id)
    stmt = (select(CourseOffering).join(Section).join(Batch).join(Course)
            .where(CourseOffering.semester_id == sem.id)
            .options(joinedload(CourseOffering.course), joinedload(CourseOffering.section).joinedload(Section.batch),
                     joinedload(CourseOffering.teacher).joinedload(TeacherProfile.user)))
    if department_id:
        stmt = stmt.where(Batch.department_id == department_id)
    if batch_id:
        stmt = stmt.where(Section.batch_id == batch_id)
    if section_id:
        stmt = stmt.where(CourseOffering.section_id == section_id)
    if teacher_id:
        stmt = stmt.where(CourseOffering.teacher_id == teacher_id)
    if unassigned:
        stmt = stmt.where(CourseOffering.teacher_id.is_(None))
    rows = db.scalars(stmt.order_by(Batch.code, Section.name, Course.code)).unique().all()
    return [offering_out(db, o) for o in rows]


@router.get("/teacher-load", response_model=list[s.TeacherLoad])
def teacher_load(semester_id: int | None = None, department_id: int | None = None,
                 _: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Weekly slots each active teacher already has, for picking who to assign."""
    sem = _semester(db, semester_id)
    stmt = (select(TeacherProfile).join(User).where(User.is_active.is_(True))
            .options(joinedload(TeacherProfile.user), joinedload(TeacherProfile.department)))
    if department_id:
        stmt = stmt.where(TeacherProfile.department_id == department_id)
    out = []
    for tp in db.scalars(stmt.order_by(User.full_name)).all():
        offerings = db.scalars(select(CourseOffering).options(joinedload(CourseOffering.course)).where(
            CourseOffering.teacher_id == tp.user_id, CourseOffering.semester_id == sem.id)).all()
        out.append(s.TeacherLoad(teacher_id=tp.user_id, full_name=tp.user.full_name,
                                 department_code=tp.department.code,
                                 weekly_slots=sum(weekly_slots(o.course) for o in offerings),
                                 max_weekly_slots=tp.max_weekly_slots, sections=len(offerings)))
    return out


@router.post("/offerings", response_model=s.OfferingOut, status_code=status.HTTP_201_CREATED)
def create_offering(body: s.OfferingIn, request: Request, admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
    sem = _semester(db, body.semester_id)
    course, section = db.get(Course, body.course_id), db.get(Section, body.section_id)
    if course is None or section is None:
        raise NotFound("Course or section not found.")
    _teacher(db, body.teacher_id)
    if db.scalar(select(CourseOffering.id).where(CourseOffering.semester_id == sem.id,
                                                 CourseOffering.course_id == course.id,
                                                 CourseOffering.section_id == section.id)):
        raise Conflict(f"{course.code} is already offered to {section.label} in {sem.name}.")
    o = CourseOffering(semester_id=sem.id, course_id=course.id, section_id=section.id, teacher_id=body.teacher_id)
    db.add(o)
    db.flush()
    if body.enroll_section:
        enroll_section_students(db, o)
    db.refresh(o)
    record(db, admin, "create", "course_offering", o.id, after=_snapshot(o), request=request)
    commit(db)
    return offering_out(db, o)


@router.post("/offerings/generate", response_model=s.GenerateOfferingsOut)
def generate_offerings(body: s.GenerateOfferingsIn, request: Request, admin: User = Depends(require_admin),
                       db: Session = Depends(get_db)):
    """Offer a set of courses to every section of a batch in one go (teachers assigned afterwards)."""
    sem = _semester(db, body.semester_id)
    batch = db.get(Batch, body.batch_id)
    if batch is None:
        raise NotFound("Batch not found.")
    if not batch.sections:
        raise ServiceError(f"{batch.code} has no sections yet. Add a section first.", status_code=422)
    courses = db.scalars(select(Course).where(Course.id.in_(body.course_ids))).all()
    if len(courses) != len(set(body.course_ids)):
        raise NotFound("One or more courses were not found.")
    created = skipped = enrolled = 0
    for course in courses:
        for section in batch.sections:
            exists = db.scalar(select(CourseOffering.id).where(
                CourseOffering.semester_id == sem.id, CourseOffering.course_id == course.id,
                CourseOffering.section_id == section.id))
            if exists:
                skipped += 1
                continue
            o = CourseOffering(semester_id=sem.id, course_id=course.id, section_id=section.id)
            db.add(o)
            db.flush()
            created += 1
            if body.enroll_section:
                enrolled += enroll_section_students(db, o)
    record(db, admin, "generate", "course_offering", None, request=request,
           after={"label": f"{batch.code} · {sem.name}", "courses": [c.code for c in courses],
                  "created": created, "skipped": skipped})
    commit(db)
    return s.GenerateOfferingsOut(created=created, skipped=skipped, enrolled=enrolled)


@router.patch("/offerings/{offering_id}", response_model=s.OfferingOut)
def assign_teacher(offering_id: int, body: s.OfferingPatch, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    o = _offering_or_404(db, offering_id)
    _teacher(db, body.teacher_id)
    before = o.teacher_id
    if before != body.teacher_id:
        old_name = o.teacher.user.full_name if o.teacher else None
        o.teacher_id = body.teacher_id
        db.flush()
        db.refresh(o)
        label = _snapshot(o)["label"]
        record(db, admin, "assign_teacher", "course_offering", o.id, request=request,
               before={"label": label, "teacher": old_name},
               after={"label": label, "teacher": o.teacher.user.full_name if o.teacher else None})
        commit(db)
    return offering_out(db, o)


@router.delete("/offerings/{offering_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_offering(offering_id: int, request: Request, admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
    o = _offering_or_404(db, offering_id)
    if db.scalar(select(func.count()).where(RoutineEntry.offering_id == o.id)):
        raise Conflict("This course section is in a class routine. Remove it from the routine first.")
    if db.scalar(select(func.count()).where(AttendanceSession.offering_id == o.id)):
        raise Conflict("This course section already has attendance records, so it can't be deleted.")
    before = _snapshot(o)
    db.delete(o)  # enrollments are removed by ON DELETE CASCADE
    record(db, admin, "delete", "course_offering", offering_id, before=before, request=request)
    commit(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Enrollments ------------------------------------------------------------------------------

def enrollment_out(e: Enrollment) -> s.EnrollmentOut:
    sp = e.student
    return s.EnrollmentOut(id=e.id, student_id=sp.user_id, student_no=sp.student_no, full_name=sp.user.full_name,
                           section_label=sp.section.label, enroll_type=e.enroll_type)


@router.get("/offerings/{offering_id}/enrollments", response_model=list[s.EnrollmentOut])
def list_enrollments(offering_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    _offering_or_404(db, offering_id)
    rows = db.scalars(
        select(Enrollment).join(StudentProfile, StudentProfile.user_id == Enrollment.student_id)
        .where(Enrollment.offering_id == offering_id)
        .options(joinedload(Enrollment.student).joinedload(StudentProfile.user),
                 joinedload(Enrollment.student).joinedload(StudentProfile.section).joinedload(Section.batch))
        .order_by(Enrollment.enroll_type, StudentProfile.student_no)
    ).unique().all()
    return [enrollment_out(e) for e in rows]


@router.post("/offerings/{offering_id}/enrollments", response_model=s.EnrollmentOut,
             status_code=status.HTTP_201_CREATED)
def add_enrollment(offering_id: int, body: s.EnrollmentIn, request: Request, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    """Enroll a single student, typically a retake student from another batch."""
    o = _offering_or_404(db, offering_id)
    sp = db.scalar(select(StudentProfile).where(StudentProfile.student_no == body.student_no))
    if sp is None:
        raise NotFound(f"No student with ID {body.student_no}.")
    clash = db.scalar(select(CourseOffering).join(Enrollment).where(
        Enrollment.student_id == sp.user_id, CourseOffering.semester_id == o.semester_id,
        CourseOffering.course_id == o.course_id))
    if clash is not None:
        raise Conflict(f"{body.student_no} is already enrolled in {o.course.code} ({clash.section.label}).")
    e = Enrollment(student_id=sp.user_id, offering_id=o.id, enroll_type=body.enroll_type)
    db.add(e)
    if body.enroll_type != EnrollType.REGULAR:
        sp.is_irregular = True
    db.flush()
    refresh_expected(db, [o.id])
    record(db, admin, "enroll", "enrollment", e.id, request=request,
           after={"label": f"{sp.student_no} → {o.course.code} {o.section.label}",
                  "enroll_type": body.enroll_type})
    commit(db)
    db.refresh(e)
    return enrollment_out(e)


@router.delete("/enrollments/{enrollment_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def remove_enrollment(enrollment_id: int, request: Request, admin: User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    e = db.get(Enrollment, enrollment_id)
    if e is None:
        raise NotFound("Enrollment not found.")
    o, sp = e.offering, e.student
    label = f"{sp.student_no} → {o.course.code} {o.section.label}"
    db.delete(e)
    db.flush()
    refresh_expected(db, [o.id])
    # Still irregular only if another non-regular enrollment remains.
    sp.is_irregular = bool(db.scalar(select(func.count()).where(
        Enrollment.student_id == sp.user_id, Enrollment.enroll_type != EnrollType.REGULAR)))
    record(db, admin, "unenroll", "enrollment", enrollment_id, before={"label": label}, request=request)
    commit(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
