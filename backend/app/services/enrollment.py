"""Enrollment rules shared by the admin API and the bulk importer."""
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import CourseOffering, Enrollment, StudentProfile
from app.models.enums import CourseType, EnrollType
from app.services.academic import current_semester


def weekly_slots(course) -> int:
    """Class slots per week: theory = classes; lab = sessions x continuous span."""
    return course.weekly_classes * (course.lab_slot_span if course.course_type == CourseType.LAB else 1)


def refresh_expected(db: Session, offering_ids: set[int] | list[int]) -> None:
    """Keep course_offerings.expected_students equal to the real enrollment count (used by the solvers)."""
    for oid in set(offering_ids):
        n = db.scalar(select(func.count()).select_from(Enrollment).where(Enrollment.offering_id == oid)) or 0
        offering = db.get(CourseOffering, oid)
        if offering is not None:
            offering.expected_students = n


def enroll_section_students(db: Session, offering: CourseOffering) -> int:
    """Enroll every student of the offering's section (regular). Returns how many were added."""
    student_ids = db.scalars(select(StudentProfile.user_id).where(StudentProfile.section_id == offering.section_id)).all()
    existing = set(db.scalars(select(Enrollment.student_id).where(Enrollment.offering_id == offering.id)).all())
    added = 0
    for sid in student_ids:
        if sid not in existing:
            db.add(Enrollment(student_id=sid, offering_id=offering.id, enroll_type=EnrollType.REGULAR))
            added += 1
    db.flush()
    refresh_expected(db, [offering.id])
    return added


def enroll_student_in_section(db: Session, student: StudentProfile) -> int:
    """Enroll one student in all current-semester offerings of their section."""
    sem = current_semester(db)
    if sem is None:
        return 0
    offerings = db.scalars(select(CourseOffering).where(
        CourseOffering.semester_id == sem.id, CourseOffering.section_id == student.section_id)).all()
    have = set(db.scalars(select(Enrollment.offering_id).where(Enrollment.student_id == student.user_id)).all())
    added = [o.id for o in offerings if o.id not in have]
    for oid in added:
        db.add(Enrollment(student_id=student.user_id, offering_id=oid, enroll_type=EnrollType.REGULAR))
    db.flush()
    refresh_expected(db, added)
    return len(added)


def move_student_section(db: Session, student: StudentProfile, new_section_id: int) -> None:
    """Section change: drop the old section's regular current-semester enrollments, enroll in the new one.
    Retake/improvement enrollments are kept."""
    sem = current_semester(db)
    old_section_id = student.section_id
    student.section_id = new_section_id
    if sem is None or old_section_id == new_section_id:
        return
    old_ids = db.scalars(select(CourseOffering.id).where(
        CourseOffering.semester_id == sem.id, CourseOffering.section_id == old_section_id)).all()
    if old_ids:
        db.execute(delete(Enrollment).where(
            Enrollment.student_id == student.user_id, Enrollment.offering_id.in_(old_ids),
            Enrollment.enroll_type == EnrollType.REGULAR))
    db.flush()
    refresh_expected(db, old_ids)
    enroll_student_in_section(db, student)
