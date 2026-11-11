"""Student panel: dashboard (with today's classes) and the weekly routine (+PDF/iCal)."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_student
from app.db.session import get_db
from app.models import CourseOffering, Enrollment, Section, TeacherProfile, User
from app.schemas.dashboard import AttendanceBrief, PlanToday, StudentCourse, StudentDashboard
from app.schemas.routine import MyRoutine
from app.services import attendance as att
from app.services import planner
from app.services import routines as rsvc
from app.services.academic import current_semester
from app.services.errors import NotFound
from app.services.notices import visible_notices
from app.services.routine_exports import ics_response, pages_for, pdf_response, safe_filename
from app.solver.class_routine import load_problem

router = APIRouter(prefix="/student", tags=["student"])


@router.get("/dashboard", response_model=StudentDashboard)
def dashboard(user: User = Depends(require_student), db: Session = Depends(get_db)):
    sem = current_semester(db)
    courses: list[StudentCourse] = []
    if sem:
        rows = db.scalars(
            select(Enrollment)
            .join(Enrollment.offering)
            .where(Enrollment.student_id == user.id, CourseOffering.semester_id == sem.id)
            .options(
                joinedload(Enrollment.offering).joinedload(CourseOffering.course),
                joinedload(Enrollment.offering).joinedload(CourseOffering.section).joinedload(Section.batch),
                joinedload(Enrollment.offering).joinedload(CourseOffering.teacher).joinedload(TeacherProfile.user),
            )
        ).all()
        for e in rows:
            o, c = e.offering, e.offering.course
            courses.append(StudentCourse(
                course_code=c.code, course_title=c.title, course_type=c.course_type.value, credit=float(c.credit),
                section=o.section.label, teacher=o.teacher.user.full_name if o.teacher else None,
                enroll_type=e.enroll_type.value,
            ))
        courses.sort(key=lambda x: x.course_code)
    mine = att.my_attendance(db, user, records=0)
    today = planner.today_summary(db, user)
    return StudentDashboard(
        semester=sem.name if sem else None,
        courses=courses,
        total_credits=sum(c.credit for c in courses),
        notices=visible_notices(db, user),
        attendance=[AttendanceBrief(course_code=c.course_code, percent=c.percent, status=c.status)
                    for c in mine.courses],
        attendance_threshold=mine.threshold,
        plan_today=PlanToday(tasks=today[0], done=today[1], minutes=today[2], next_exam=today[3]) if today else None,
    )


def _my_routine(db: Session, user: User) -> tuple:
    sem = current_semester(db)
    if sem is None:
        raise NotFound("No semester is marked as current.")
    p = load_problem(db, sem.id)
    routine = rsvc.published_routine(db, sem.id)
    entries = rsvc.personal_entries(db, routine, p, rsvc.student_offering_ids(db, user.id, sem.id))
    return sem, p, routine, entries


@router.get("/routine", response_model=MyRoutine)
def my_routine(user: User = Depends(require_student), db: Session = Depends(get_db)):
    sem, p, routine, entries = _my_routine(db, user)
    today = date.today()
    excs = rsvc.exceptions_for(db, {e.id for e in entries}, today - timedelta(days=1), today + timedelta(days=21),
                               p, routine) if routine else []
    return MyRoutine(semester=sem.name, routine_id=routine.id if routine else None,
                     routine_name=routine.name if routine else None,
                     published_at=routine.published_at if routine else None, days=rsvc.days_out(db),
                     slots=rsvc.slots_out(p), entries=entries, exceptions=excs, today=today)


@router.get("/routine.pdf", response_class=Response)
def my_routine_pdf(user: User = Depends(require_student), db: Session = Depends(get_db)):
    sem, p, routine, entries = _my_routine(db, user)
    if routine is None:
        raise NotFound("The class routine isn't published yet.")
    sp = user.student_profile
    pages = pages_for(entries, "section", key=None, semester=sem.name)
    # One page for the student: their section's classes plus any retake classes.
    page = pages[0] if len(pages) == 1 else type(pages[0])(title="", subtitle="", items=[i for pg in pages for i in pg.items])
    page.title = f"{user.full_name} · {sp.section.label}"
    page.subtitle = f"{sem.name} · Student ID {sp.student_no} · Weekly class routine"
    return pdf_response([page], rsvc.days_out(db), rsvc.slots_out(p), sem.name,
                        safe_filename("routine", sem.name, sp.student_no) + ".pdf")


@router.get("/routine.ics", response_class=Response)
def my_routine_ics(user: User = Depends(require_student), db: Session = Depends(get_db)):
    sem, p, routine, entries = _my_routine(db, user)
    if routine is None:
        raise NotFound("The class routine isn't published yet.")
    return ics_response(db, routine, entries, rsvc.slots_out(p), p, calendar_name=f"SIU classes · {sem.name}",
                        filename=safe_filename("siu-classes", sem.name) + ".ics")
