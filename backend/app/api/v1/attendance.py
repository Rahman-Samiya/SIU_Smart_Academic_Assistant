"""Attendance (teachers take it, students check in and see their percentages) and the
students' study planner."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_student, require_teacher
from app.api.v1.admin.common import commit
from app.db.session import get_db
from app.models import User
from app.schemas.engagement import (
    CheckInIn, CheckInOut, MarksIn, MyAttendanceOut, OfferingReport, PlannerIn, PlannerOut, QrOut, QrStartIn,
    SessionOpenIn, SessionOut, StudyPlanOut, TaskDoneIn, TeacherCourseAttendance, TeacherDayOut,
)
from app.services import attendance as svc
from app.services import planner
from app.services.audit import record
from app.services.routine_exports import safe_filename

teacher_router = APIRouter(prefix="/teacher/attendance", tags=["attendance"])
student_router = APIRouter(prefix="/student", tags=["attendance", "planner"])


# --- Teacher ----------------------------------------------------------------------------------------------------

@teacher_router.get("/day", response_model=TeacherDayOut)
def my_day(day: date | None = None, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    out = svc.teacher_day(db, user, day or date.today())
    return out


@teacher_router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def open_session(body: SessionOpenIn, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    s = svc.open_session(db, user, body)
    commit(db)
    return svc.session_out(db, s)


def _session(db: Session, user: User, session_id: int):
    s = svc.teacher_session(db, user, session_id)
    if svc.finalize(db, s):
        commit(db)
    return s


@teacher_router.get("/sessions/{session_id}", response_model=SessionOut)
def get_session(session_id: int, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return svc.session_out(db, _session(db, user, session_id))


@teacher_router.put("/sessions/{session_id}/marks", response_model=SessionOut)
def save_marks(session_id: int, body: MarksIn, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    s = _session(db, user, session_id)
    svc.save_marks(db, user, s, body)
    commit(db)
    return svc.session_out(db, s)


@teacher_router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_session(session_id: int, request: Request, user: User = Depends(require_teacher),
                   db: Session = Depends(get_db)):
    s = svc.teacher_session(db, user, session_id)
    record(db, user, "delete", "attendance_session", s.id, request=request,
           before={"label": f"{svc.session_out(db, s).course_code} {s.class_date}", "class_date": s.class_date})
    svc.delete_session(db, s)
    commit(db)


@teacher_router.post("/sessions/{session_id}/qr", response_model=QrOut)
def start_qr(session_id: int, body: QrStartIn, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    s = _session(db, user, session_id)
    svc.start_qr(db, s, body.minutes)
    commit(db)
    return svc.qr_state(db, s)


@teacher_router.get("/sessions/{session_id}/qr", response_model=QrOut)
def qr_state(session_id: int, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return svc.qr_state(db, _session(db, user, session_id))


@teacher_router.delete("/sessions/{session_id}/qr", response_model=SessionOut)
def stop_qr(session_id: int, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    s = svc.teacher_session(db, user, session_id)
    svc.stop_qr(db, s)
    commit(db)
    return svc.session_out(db, s)


@teacher_router.get("/courses", response_model=list[TeacherCourseAttendance])
def my_courses(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return svc.teacher_courses(db, user)


@teacher_router.get("/report", response_model=OfferingReport)
def report(offering_id: int, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return svc.offering_report(db, user, offering_id)


@teacher_router.get("/report.csv", response_class=Response)
def report_csv(offering_id: int, user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    r = svc.offering_report(db, user, offering_id)
    name = safe_filename("attendance", r.course_code, r.section) + ".csv"
    return Response(svc.report_csv(r), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --- Student: attendance ----------------------------------------------------------------------------------------

@student_router.get("/attendance", response_model=MyAttendanceOut)
def my_attendance(user: User = Depends(require_student), db: Session = Depends(get_db)):
    return svc.my_attendance(db, user)


@student_router.post("/attendance/check-in", response_model=CheckInOut)
def check_in(body: CheckInIn, user: User = Depends(require_student), db: Session = Depends(get_db)):
    ok, wait = svc.checkin_limiter.hit(f"user:{user.id}")
    if not ok:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            detail=f"Too many tries. Wait {wait} seconds and scan the code again.")
    out = svc.check_in(db, user, body)
    commit(db)
    return out


# --- Student: study planner -------------------------------------------------------------------------------------

@student_router.get("/planner", response_model=PlannerOut)
def planner_overview(user: User = Depends(require_student), db: Session = Depends(get_db)):
    return planner.overview(db, user)


@student_router.post("/planner", response_model=StudyPlanOut, status_code=status.HTTP_201_CREATED)
def make_plan(body: PlannerIn, user: User = Depends(require_student), db: Session = Depends(get_db)):
    row = planner.generate(db, user, body)
    commit(db)
    return planner.plan_out(db, row)


@student_router.patch("/planner/tasks/{task_id}", response_model=StudyPlanOut)
def tick_task(task_id: str, body: TaskDoneIn, user: User = Depends(require_student), db: Session = Depends(get_db)):
    row = planner.set_done(db, user, task_id, body.done)
    commit(db)
    return planner.plan_out(db, row)


@student_router.delete("/planner", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_plan(user: User = Depends(require_student), db: Session = Depends(get_db)):
    db.delete(planner.mine(db, user))
    commit(db)
