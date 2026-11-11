"""Background jobs, run once a minute inside the API process (BACKGROUND_JOBS=true):

- announce scheduled notices when their publish time comes;
- close QR check-ins whose time is up (students who didn't check in are marked absent);
- the day before an exam: remind each student (with their room and seat) and each invigilator;
- from 7 am: remind students of today's part of their study plan;
- email notifications (EMAIL_BACKEND).

Each reminder is recorded in `reminder_log`, so it is sent once even after a restart or
when two API processes run the jobs at the same time. `python -m scripts.run_jobs` runs one
round by hand.
"""
import logging
import threading
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.models import (
    Course, ExamEntry, ExamRoom, ExamSchedule, ExamSlot, InvigilatorDuty, ReminderLog, Room, SeatPlan, StudyPlan,
)
from app.models.enums import PlanStatus
from app.services import attendance, email, notices, planner
from app.services.notify import notify

log = logging.getLogger("siu.jobs")
PLAN_REMINDER_HOUR = 7


def _claim(db: Session, key: str) -> bool:
    """Record a reminder as sent; False if it already was."""
    if db.scalar(select(ReminderLog.id).where(ReminderLog.reminder_key == key)):
        return False
    try:
        with db.begin_nested():
            db.add(ReminderLog(reminder_key=key))
    except IntegrityError:
        return False
    return True


def exam_reminders(db: Session, today: date) -> int:
    tomorrow = today + timedelta(days=1)
    rows = db.execute(
        select(ExamEntry, ExamSlot, Course, ExamSchedule.title)
        .join(ExamSlot, ExamSlot.id == ExamEntry.exam_slot_id)
        .join(ExamSchedule, ExamSchedule.id == ExamEntry.schedule_id)
        .join(Course, Course.id == ExamEntry.course_id)
        .where(ExamSchedule.status == PlanStatus.PUBLISHED, ExamSlot.exam_date == tomorrow)).all()
    sent = 0
    for entry, slot, course, title in rows:
        if not _claim(db, f"exam:{entry.id}:{tomorrow.isoformat()}"):
            continue
        when = f"{slot.start_time:%H:%M}"
        for sid, room, seat in db.execute(
                select(SeatPlan.student_id, Room.code, SeatPlan.seat_no)
                .join(ExamRoom, ExamRoom.id == SeatPlan.exam_room_id).join(Room, Room.id == ExamRoom.room_id)
                .where(SeatPlan.exam_entry_id == entry.id)).all():
            sent += notify(db, [sid], "exam_reminder", f"Exam tomorrow: {course.code} at {when}",
                           f"{course.title} ({title}). Room {room}, seat {seat}. Bring your admit card and ID card.",
                           "/student/exams")
    for slot in db.scalars(select(ExamSlot).join(ExamSchedule, ExamSchedule.id == ExamSlot.schedule_id)
                           .where(ExamSchedule.status == PlanStatus.PUBLISHED, ExamSlot.exam_date == tomorrow)).all():
        if not _claim(db, f"duty:{slot.id}"):
            continue
        for tid, room in db.execute(select(InvigilatorDuty.teacher_id, Room.code)
                                    .join(Room, Room.id == InvigilatorDuty.room_id)
                                    .where(InvigilatorDuty.exam_slot_id == slot.id)).all():
            sent += notify(db, [tid], "exam_reminder",
                           f"Invigilation tomorrow at {slot.start_time:%H:%M}", f"Room {room}.", "/teacher/exam-duty")
    return sent


def plan_reminders(db: Session, now: datetime) -> int:
    if now.hour < PLAN_REMINDER_HOUR:
        return 0
    today = now.date()
    sent = 0
    for row in db.scalars(select(StudyPlan)).all():
        out = planner.plan_out(db, row)
        day = next((d for d in out.days if d.date == today), None)
        tasks = [t for t in (day.tasks if day else []) if t.kind != "exam" and not t.done]
        if not tasks or not _claim(db, f"plan:{row.student_id}:{today.isoformat()}"):
            continue
        minutes = sum(t.minutes for t in tasks)
        first = tasks[0].title
        sent += notify(db, [row.student_id], "study_plan",
                       f"Today's study plan: {len(tasks)} task{'s' if len(tasks) != 1 else ''}, "
                       f"{planner._fmt_minutes(minutes)}", f"Start with: {first}", "/student/planner")
    return sent


def run_due(db: Session, now: datetime | None = None) -> dict[str, int]:
    """One round of every job. `now` is local wall-clock time (like date.today() elsewhere)."""
    now = now or datetime.now()
    out = {
        "notices": notices.announce_due(db),
        "qr_closed": attendance.finalize_expired(db),
        "exam_reminders": exam_reminders(db, now.date()),
        "plan_reminders": plan_reminders(db, now),
    }
    db.commit()
    out["emails"] = email.send_pending(db)
    db.commit()
    return out


_stop = threading.Event()
_thread: threading.Thread | None = None


def start(factory: sessionmaker, interval: float = 60) -> None:
    global _thread
    if not get_settings().background_jobs or (_thread and _thread.is_alive()):
        return
    _stop.clear()

    def loop():
        delay = 10  # first round soon after start-up
        while not _stop.wait(delay):
            delay = interval
            try:
                with factory() as db:
                    done = run_due(db)
                if any(done.values()):
                    log.info("Background jobs: %s", done)
            except Exception:  # noqa: BLE001 - keep the loop alive (e.g. MySQL stopped for a moment)
                log.exception("Background jobs failed; trying again in %s s", interval)

    _thread = threading.Thread(target=loop, name="siu-jobs", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
