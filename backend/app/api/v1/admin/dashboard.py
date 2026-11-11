"""Admin dashboard summary."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models import (
    Batch, Course, CourseOffering, Department, ExamSchedule, Question, Room, Routine, Section, StudentProfile,
    TeacherProfile, User,
)
from app.models.enums import CourseType, PlanStatus, ReviewStatus
from app.schemas.dashboard import AdminSummary
from app.services import attendance as att
from app.services.academic import current_semester
from app.services.notices import visible_notices

router = APIRouter(tags=["admin: dashboard"])


@router.get("/dashboard", response_model=AdminSummary)
def dashboard(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    sem = current_semester(db)
    offering_filter = (CourseOffering.semester_id == sem.id,) if sem else ()
    # Attendance across the semester's sections: the overall rate and the students below the minimum.
    thr = att.threshold(db)
    tallies = att.tallies(db, list(db.scalars(select(CourseOffering.id).where(*offering_filter)).all())) if sem else {}
    attended = sum(x.attended for t in tallies.values() for x in t.students.values())
    marked = sum(x.marked for t in tallies.values() for x in t.students.values())
    at_risk = {sid for t in tallies.values() for sid, x in t.students.items()
               if x.marked >= att.MIN_MARKED_FOR_ALERT and x.pct is not None and x.pct < thr}
    return AdminSummary(
        semester=sem.name if sem else None,
        students=count(StudentProfile),
        teachers=count(TeacherProfile),
        departments=count(Department),
        batches=count(Batch),
        sections=count(Section),
        courses=count(Course),
        lab_courses=count(Course, Course.course_type == CourseType.LAB),
        rooms=count(Room, Room.is_active.is_(True)),
        offerings=count(CourseOffering, *offering_filter),
        unassigned_offerings=count(CourseOffering, *offering_filter, CourseOffering.teacher_id.is_(None)),
        questions_approved=count(Question, Question.status == ReviewStatus.APPROVED),
        questions_pending=count(Question, Question.status == ReviewStatus.PENDING),
        routines_published=count(Routine, Routine.status == PlanStatus.PUBLISHED),
        exam_schedules_published=count(ExamSchedule, ExamSchedule.status == PlanStatus.PUBLISHED),
        notices=visible_notices(db, user),
        average_attendance=att.percent(attended, marked),
        students_below_minimum=len(at_risk),
        attendance_threshold=thr,
    )
