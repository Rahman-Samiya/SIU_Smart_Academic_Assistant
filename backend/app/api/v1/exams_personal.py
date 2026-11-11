"""Exams for teachers (invigilation duties, leave dates) and students (exam routine, seat,
admit card), plus the public admit-card check behind the QR code."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_student, require_teacher
from app.api.v1.admin.common import commit
from app.core.rate_limit import RateLimiter
from app.db.session import get_db
from app.models import (
    AdmitCard, Batch, Course, ExamEntry, ExamRoom, ExamSchedule, ExamSlot, Room, SeatPlan, Section, Semester,
    StudentProfile, TeacherUnavailableDate, User,
)
from app.models.enums import PlanStatus, ReviewStatus
from app.schemas.exam import (
    AdmitVerifyOut, MyDutyOut, MyExamOut, MyExamSchedule, SeatMapOut, StudentExams, TeacherExamDuties,
    UnavailableIn, UnavailableOut,
)
from app.services import exam_exports as docs
from app.services import exams as svc
from app.services.academic import current_semester
from app.services.audit import record
from app.services.errors import Conflict, NotFound, ServiceError
from app.services.notify import admin_ids, notify

teacher_router = APIRouter(prefix="/teacher", tags=["teacher"])
student_router = APIRouter(prefix="/student", tags=["student"])
public_router = APIRouter(prefix="/verify", tags=["public"])

verify_limit = RateLimiter(limit=30, window_seconds=60)


def _live_schedules(db: Session) -> list[ExamSchedule]:
    """Published schedules of the current semester (what teachers and students see)."""
    sem = current_semester(db)
    return svc.published_schedules(db, sem.id if sem else None)


# --- Teacher ----------------------------------------------------------------------------------------------

@teacher_router.get("/exam-duties", response_model=TeacherExamDuties)
def my_duties(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    out = []
    for schedule, slot, room, d, courses, others in docs.teacher_duty_rows(db, user.id, _live_schedules(db)):
        out.append(MyDutyOut(
            id=d.id, schedule_id=schedule.id, schedule_title=schedule.title, schedule_status=schedule.status,
            day=slot.exam_date, start=slot.start_time, end=slot.end_time, room_code=room.code,
            building=room.building, floor=room.floor, role=d.duty_role,
            courses=[f"{c} ({n})" for c, n in courses], students=sum(n for _, n in courses), co_invigilators=others))
    rows = db.scalars(select(TeacherUnavailableDate).where(TeacherUnavailableDate.teacher_id == user.id)
                      .order_by(TeacherUnavailableDate.day.desc())).all()
    return TeacherExamDuties(duties=out, unavailable=[svc.unavailable_out(db, r) for r in rows], today=date.today())


@teacher_router.get("/exam-duties.pdf", response_class=Response)
def my_duties_pdf(user: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return docs.teacher_duties_pdf(db, user, _live_schedules(db))


@teacher_router.post("/unavailable-dates", response_model=UnavailableOut, status_code=status.HTTP_201_CREATED)
def request_leave(body: UnavailableIn, request: Request, user: User = Depends(require_teacher),
                  db: Session = Depends(get_db)):
    if body.day < date.today():
        raise ServiceError("That date has already passed.", status_code=422)
    if db.scalar(select(TeacherUnavailableDate.id).where(TeacherUnavailableDate.teacher_id == user.id,
                                                         TeacherUnavailableDate.day == body.day)):
        raise Conflict(f"You already asked for {body.day:%d %b}.")
    row = TeacherUnavailableDate(teacher_id=user.id, day=body.day, reason=body.reason)
    db.add(row)
    db.flush()
    out = svc.unavailable_out(db, row)
    duties = f" It affects {out.affected_duties} invigilation duty(ies)." if out.affected_duties else ""
    notify(db, admin_ids(db), "unavailable_date", f"{user.full_name} can't invigilate on {body.day:%a %d %b}",
           f"{body.reason}.{duties}", "/admin/seat-plan?tab=leave")
    record(db, user, "create", "unavailable_date", row.id, after={"label": f"{body.day}", "reason": body.reason},
           request=request)
    commit(db)
    return out


@teacher_router.delete("/unavailable-dates/{request_id}", status_code=status.HTTP_204_NO_CONTENT,
                       response_class=Response)
def withdraw_leave(request_id: int, request: Request, user: User = Depends(require_teacher),
                   db: Session = Depends(get_db)):
    row = db.get(TeacherUnavailableDate, request_id)
    if row is None or row.teacher_id != user.id:
        raise NotFound("Request not found.")
    if row.status != ReviewStatus.PENDING:
        raise Conflict("Only pending requests can be withdrawn.")
    record(db, user, "delete", "unavailable_date", row.id, before={"label": f"{row.day}"}, request=request)
    db.delete(row)
    commit(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Student ----------------------------------------------------------------------------------------------

def _my_schedule(db: Session, user: User, schedule_id: int) -> ExamSchedule:
    s = db.get(ExamSchedule, schedule_id)
    if s is None or s.status != PlanStatus.PUBLISHED:
        raise NotFound("Exam schedule not found.")
    if not db.scalar(select(SeatPlan.id).join(ExamEntry, ExamEntry.id == SeatPlan.exam_entry_id)
                     .where(ExamEntry.schedule_id == s.id, SeatPlan.student_id == user.id).limit(1)):
        raise NotFound("You have no exams in this schedule.")
    return svc.get_schedule(db, s.id)


@student_router.get("/exams", response_model=StudentExams)
def my_exams(user: User = Depends(require_student), db: Session = Depends(get_db)):
    out = []
    for s in _live_schedules(db):
        rows = db.execute(
            select(ExamEntry.id, ExamSlot.id, ExamSlot.exam_date, ExamSlot.start_time, ExamSlot.end_time, Course.code,
                   Course.title, Room.id, Room.code, Room.building, Room.floor, SeatPlan.seat_no)
            .join(ExamEntry, ExamEntry.id == SeatPlan.exam_entry_id)
            .join(ExamSlot, ExamSlot.id == ExamEntry.exam_slot_id)
            .join(Course, Course.id == ExamEntry.course_id)
            .join(ExamRoom, ExamRoom.id == SeatPlan.exam_room_id)
            .join(Room, Room.id == ExamRoom.room_id)
            .where(ExamEntry.schedule_id == s.id, SeatPlan.student_id == user.id)
            .order_by(ExamSlot.exam_date, ExamSlot.start_time)).all()
        if not rows:
            continue
        card = db.scalar(select(AdmitCard.serial_no).where(AdmitCard.schedule_id == s.id,
                                                           AdmitCard.student_id == user.id))
        out.append(MyExamSchedule(
            id=s.id, title=s.title, exam_type=s.exam_type, start_date=s.start_date, end_date=s.end_date,
            published_at=s.published_at, admit_card_serial=card,
            exams=[MyExamOut(entry_id=e, slot_id=sl, day=d, start=a, end=b, course_code=code, course_title=title,
                             room_id=rid, room_code=rc, building=bd, floor=fl, seat_no=seat)
                   for e, sl, d, a, b, code, title, rid, rc, bd, fl, seat in rows]))
    return StudentExams(schedules=out, today=date.today())


@student_router.get("/exams/{schedule_id}/seat-map", response_model=SeatMapOut)
def my_seat_map(schedule_id: int, slot_id: int, room_id: int, user: User = Depends(require_student),
                db: Session = Depends(get_db)):
    s = _my_schedule(db, user, schedule_id)
    m = svc.seat_map(db, s, slot_id, room_id, viewer_student=user.id)
    if not any(x.mine for x in m.seats):
        raise NotFound("You aren't seated in that room for that exam.")
    return m


@student_router.get("/exams/{schedule_id}/admit-card.pdf", response_class=Response)
def my_admit_card(schedule_id: int, user: User = Depends(require_student), db: Session = Depends(get_db)):
    s = _my_schedule(db, user, schedule_id)
    sp = user.student_profile
    return docs.admit_cards_pdf(db, s, [user.id], f"{s.title}-{sp.student_no if sp else user.id}")


# --- Public: admit card check (QR code) ------------------------------------------------------------------

@public_router.get("/admit/{serial}", response_model=AdmitVerifyOut)
def verify_admit(serial: str, request: Request, db: Session = Depends(get_db)):
    ok, wait = verify_limit.hit(request.client.host if request.client else "?")
    if not ok:
        raise HTTPException(status_code=429, detail=f"Too many checks. Try again in {wait} seconds.")
    serial = serial.strip().upper()[:40]
    card = db.scalar(select(AdmitCard).where(AdmitCard.serial_no == serial))
    if card is None:
        return AdmitVerifyOut(valid=False, serial=serial)
    schedule = db.get(ExamSchedule, card.schedule_id)
    row = db.execute(select(User.full_name, StudentProfile.student_no, Batch.code, Section.name)
                     .join(StudentProfile, StudentProfile.user_id == User.id)
                     .join(Section, Section.id == StudentProfile.section_id).join(Batch, Batch.id == Section.batch_id)
                     .where(User.id == card.student_id)).first()
    sem = db.get(Semester, schedule.semester_id) if schedule else None
    live = schedule is not None and schedule.status == PlanStatus.PUBLISHED
    return AdmitVerifyOut(
        valid=live, serial=serial, student_name=row[0] if row else None, student_no=row[1] if row else None,
        section=f"{row[2]} {row[3]}" if row else None, exam_title=schedule.title if schedule else None,
        semester=sem.name if sem else None, issued_at=card.issued_at,
        status="valid" if live else "superseded by a newer exam schedule")
