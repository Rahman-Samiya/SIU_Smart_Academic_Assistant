"""Attendance: the classes a teacher holds on a date, checklist marking, QR check-in with a
rotating code, and per-course percentages for teachers, students and admins.

Percentages count marked classes only: present and late count as attended. A student is warned
when they fall below the minimum (the `attendance_threshold_percent` setting, 75 by default).

QR check-in: the session gets a random token while it is open. The six-digit code on screen is
an HMAC of the token and the current 20-second step, keyed with the server secret, so it can't
be worked out from the QR link, and a photo of it stops working within one step. The current and
the previous code are accepted. When the check-in closes, everyone who didn't check in is marked
absent; the teacher can still correct any mark from the checklist.
"""
import hashlib
import hmac
import math
import secrets
import time as _time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

import segno
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.rate_limit import RateLimiter
from app.db.base import utcnow
from app.models import (
    Attendance, AttendanceSession, Batch, CalendarDayOff, Course, CourseOffering, Enrollment, Routine, RoutineException,
    Section, Semester, StudentProfile, SystemSetting, TeacherProfile, TimeSlot, User,
)
from app.models.enums import AttendanceMethod, AttendanceStatus, ExceptionKind
from app.schemas.engagement import (
    AttendanceCounts, CheckInIn, CheckInOut, ClassMeetingOut, MarksIn, MyAttendanceOut, MyAttendanceRecord,
    MyCourseAttendance, OfferingBrief, OfferingReport, QrOut, RosterRow, SessionOpenIn, SessionOut, SessionSummary,
    SlotBrief, StudentAttendanceRow, TeacherCourseAttendance, TeacherDayOut,
)
from app.services import routines as rsvc
from app.services.academic import current_semester
from app.services.errors import NotFound, ServiceError
from app.services.notify import notify
from app.solver.class_routine import load_problem
from app.solver.class_routine.problem import working_days

THRESHOLD_DEFAULT = 75
WARN_MARGIN = 5  # "warning" between the minimum and minimum + 5
MIN_MARKED_FOR_ALERT = 3  # don't alarm anyone after their first class or two
EDIT_DAYS = 14  # teachers can correct marks for two weeks after the class

checkin_limiter = RateLimiter(limit=10, window_seconds=60)


# --- Small helpers ------------------------------------------------------------------------------------------------

def threshold(db: Session) -> int:
    value = db.scalar(select(SystemSetting.setting_value)
                      .where(SystemSetting.setting_key == "attendance_threshold_percent"))
    try:
        n = int(value)
    except (TypeError, ValueError):
        return THRESHOLD_DEFAULT
    return n if 1 <= n <= 100 else THRESHOLD_DEFAULT


def percent(attended: int, marked: int) -> float | None:
    return round(100 * attended / marked, 1) if marked else None


def status_of(pct: float | None, thr: int) -> str:
    if pct is None:
        return "none"
    if pct < thr:
        return "low"
    if pct < thr + WARN_MARGIN:
        return "warning"
    return "ok"


def slot_text(slot: TimeSlot | None) -> str:
    return f"{slot.start_time:%H:%M}–{slot.end_time:%H:%M}" if slot else "Extra class"


def editable(s: AttendanceSession, today: date | None = None) -> bool:
    return (today or date.today()) - s.class_date <= timedelta(days=EDIT_DAYS)


@dataclass
class Tally:
    present: int = 0
    late: int = 0
    absent: int = 0

    @property
    def attended(self) -> int:
        return self.present + self.late

    @property
    def marked(self) -> int:
        return self.present + self.late + self.absent

    @property
    def pct(self) -> float | None:
        return percent(self.attended, self.marked)


@dataclass
class OfferingTally:
    sessions: int = 0
    students: dict[int, Tally] = field(default_factory=lambda: defaultdict(Tally))


def tallies(db: Session, offering_ids: set[int] | list[int]) -> dict[int, OfferingTally]:
    """Per offering: number of classes with marks, and each student's present/late/absent counts."""
    out: dict[int, OfferingTally] = defaultdict(OfferingTally)
    ids = list(offering_ids)
    if not ids:
        return out
    for off, sid, st, n in db.execute(
            select(AttendanceSession.offering_id, Attendance.student_id, Attendance.status, func.count())
            .join(Attendance, Attendance.session_id == AttendanceSession.id)
            .where(AttendanceSession.offering_id.in_(ids))
            .group_by(AttendanceSession.offering_id, Attendance.student_id, Attendance.status)).all():
        setattr(out[off].students[sid], AttendanceStatus(st).value,
                getattr(out[off].students[sid], AttendanceStatus(st).value) + n)
    for off, n in db.execute(
            select(AttendanceSession.offering_id, func.count(func.distinct(AttendanceSession.id)))
            .join(Attendance, Attendance.session_id == AttendanceSession.id)
            .where(AttendanceSession.offering_id.in_(ids)).group_by(AttendanceSession.offering_id)).all():
        out[off].sessions = n
    return out


def session_counts(db: Session, sessions: list[AttendanceSession]) -> dict[int, AttendanceCounts]:
    if not sessions:
        return {}
    enrolled = dict(db.execute(select(Enrollment.offering_id, func.count())
                               .where(Enrollment.offering_id.in_({s.offering_id for s in sessions}))
                               .group_by(Enrollment.offering_id)).all())
    out = {s.id: AttendanceCounts(total=enrolled.get(s.offering_id, 0)) for s in sessions}
    for sid, st, n in db.execute(select(Attendance.session_id, Attendance.status, func.count())
                                 .where(Attendance.session_id.in_(out))
                                 .group_by(Attendance.session_id, Attendance.status)).all():
        setattr(out[sid], AttendanceStatus(st).value, n)
    for c in out.values():
        c.unmarked = max(0, c.total - c.present - c.late - c.absent)
    return out


def _semester(db: Session) -> Semester:
    sem = current_semester(db)
    if sem is None:
        raise NotFound("No semester is marked as current.")
    return sem


def _load_offering(db: Session, offering_id: int) -> CourseOffering | None:
    return db.scalar(select(CourseOffering).where(CourseOffering.id == offering_id).options(
        joinedload(CourseOffering.course), joinedload(CourseOffering.section).joinedload(Section.batch),
        joinedload(CourseOffering.teacher).joinedload(TeacherProfile.user)))


def is_open(s: AttendanceSession) -> bool:
    return bool(s.qr_token and s.qr_expires_at and s.qr_expires_at > utcnow())


# --- A teacher's classes on a date -------------------------------------------------------------------------------

def _closed_reason(db: Session, day: date) -> str | None:
    title = db.scalar(select(CalendarDayOff.title).where(CalendarDayOff.day == day))
    if title:
        return title
    if day.weekday() not in set(working_days(db)):
        return "Weekly off day"
    return None


def _teacher_offerings(db: Session, teacher: User, sem: Semester) -> list[CourseOffering]:
    return list(db.scalars(select(CourseOffering).where(CourseOffering.teacher_id == teacher.id,
                                                        CourseOffering.semester_id == sem.id)
                           .options(joinedload(CourseOffering.course),
                                    joinedload(CourseOffering.section).joinedload(Section.batch))).all())


def teacher_day(db: Session, teacher: User, day: date) -> TeacherDayOut:
    today = date.today()
    sem = current_semester(db)
    slots = db.scalars(select(TimeSlot).order_by(TimeSlot.sort_order)).all()
    slot_out = [SlotBrief(id=s.id, label=s.label, start=s.start_time, end=s.end_time) for s in slots]
    if sem is None:
        return TeacherDayOut(day=day, today=today, closed=None, semester=None, meetings=[], offerings=[], slots=slot_out)
    offerings = _teacher_offerings(db, teacher, sem)
    by_id = {o.id: o for o in offerings}
    enrolled = dict(db.execute(select(Enrollment.offering_id, func.count())
                               .where(Enrollment.offering_id.in_(by_id)).group_by(Enrollment.offering_id)).all())
    closed = _closed_reason(db, day)
    meetings: list[ClassMeetingOut] = []

    def meeting(o: CourseOffering, slot_id: int, start, end, room: str | None, kind: str, note: str | None = None):
        return ClassMeetingOut(offering_id=o.id, course_code=o.course.code, course_title=o.course.title,
                               course_type=o.course.course_type.value, section=o.section.label, slot_id=slot_id,
                               start=start, end=end, room_code=room, kind=kind, note=note)

    routine = rsvc.published_routine(db, sem.id)
    if routine is not None and by_id:
        p = load_problem(db, sem.id)
        rooms = p.room_by_id
        mine = [e for e in routine.entries if e.offering_id in by_id]
        changes = db.scalars(select(RoutineException).where(
            RoutineException.routine_entry_id.in_([e.id for e in mine]),
            (RoutineException.class_date == day) | (RoutineException.new_date == day))).all()
        moved_in = {x.routine_entry_id: x for x in changes if x.kind == ExceptionKind.RESCHEDULE and x.new_date == day}
        if not closed or moved_in:
            for a, eid in rsvc._busy_on(db, routine, p, day):
                if a.offering_id not in by_id or a.start < 0:
                    continue
                if closed and eid not in moved_in:
                    continue
                first, last = p.slots[a.start], p.slots[min(a.start + a.span, len(p.slots)) - 1]
                x = moved_in.get(eid)
                meetings.append(meeting(by_id[a.offering_id], first.id, first.start, last.end,
                                        rooms[a.room_id].code if a.room_id in rooms else None,
                                        "makeup" if x else "routine",
                                        f"Make-up for {x.class_date:%a %d %b}" if x else None))
        entries = {e.id: e for e in mine}
        slot_by_id = {s.id: s for s in p.slots}
        for x in changes:
            if x.class_date != day or x.routine_entry_id not in entries:
                continue
            e = entries[x.routine_entry_id]
            first = slot_by_id.get(e.start_slot_id)
            if first is None:
                continue
            last = p.slots[min(first.index + e.slot_span, len(p.slots)) - 1]
            note = (f"Moved to {x.new_date:%a %d %b}" if x.kind == ExceptionKind.RESCHEDULE and x.new_date
                    else "Cancelled") + (f": {x.reason}" if x.reason else "")
            meetings.append(meeting(by_id[e.offering_id], first.id, first.start, last.end,
                                    rooms[e.room_id].code if e.room_id in rooms else None, "cancelled", note))

    sessions = db.scalars(select(AttendanceSession).where(AttendanceSession.offering_id.in_(by_id),
                                                         AttendanceSession.class_date == day)).all() if by_id else []
    counts = session_counts(db, list(sessions))
    by_key = {(s.offering_id, s.time_slot_id): s for s in sessions}
    for m in meetings:
        s = by_key.pop((m.offering_id, m.slot_id), None)
        if s is not None:
            m.session_id, m.counts, m.qr_open = s.id, counts[s.id], is_open(s)
    slot_map = {s.id: s for s in slots}
    for (off, slot_id), s in by_key.items():  # extra classes taken outside the routine
        sl = slot_map.get(slot_id)
        if sl is None or off not in by_id:
            continue
        m = meeting(by_id[off], sl.id, sl.start_time, sl.end_time, None, "extra", "Extra class")
        m.session_id, m.counts, m.qr_open = s.id, counts[s.id], is_open(s)
        meetings.append(m)
    meetings.sort(key=lambda m: (m.start, m.course_code))
    return TeacherDayOut(
        day=day, today=today, closed=closed, semester=sem.name, meetings=meetings, slots=slot_out,
        offerings=sorted((OfferingBrief(offering_id=o.id, course_code=o.course.code, course_title=o.course.title,
                                        section=o.section.label, students=enrolled.get(o.id, 0)) for o in offerings),
                         key=lambda b: (b.course_code, b.section)))


# --- Sessions ----------------------------------------------------------------------------------------------------

def open_session(db: Session, teacher: User, data: SessionOpenIn) -> AttendanceSession:
    sem = _semester(db)
    o = db.get(CourseOffering, data.offering_id)
    if o is None or o.teacher_id != teacher.id or o.semester_id != sem.id:
        raise NotFound("Course section not found among your classes this semester.")
    today = date.today()
    if data.class_date > today:
        raise ServiceError("You can't take attendance for a class that hasn't happened yet.")
    if not (sem.start_date <= data.class_date <= sem.end_date):
        raise ServiceError(f"That date is outside {sem.name}.")
    if today - data.class_date > timedelta(days=EDIT_DAYS):
        raise ServiceError(f"Attendance can be taken up to {EDIT_DAYS} days after the class.")
    if db.get(TimeSlot, data.time_slot_id) is None:
        raise ServiceError("Unknown time slot.")
    s = db.scalar(select(AttendanceSession).where(AttendanceSession.offering_id == o.id,
                                                  AttendanceSession.class_date == data.class_date,
                                                  AttendanceSession.time_slot_id == data.time_slot_id))
    if s is None:
        s = AttendanceSession(offering_id=o.id, class_date=data.class_date, time_slot_id=data.time_slot_id,
                              method=AttendanceMethod.MANUAL, taken_by=teacher.id)
        db.add(s)
        db.flush()
    return s


def teacher_session(db: Session, teacher: User, session_id: int) -> AttendanceSession:
    s = db.get(AttendanceSession, session_id)
    if s is None:
        raise NotFound("Attendance record not found.")
    o = db.get(CourseOffering, s.offering_id)
    if o is None or o.teacher_id != teacher.id:
        raise NotFound("Attendance record not found.")
    return s


def _roster(db: Session, offering_id: int) -> list[tuple[Enrollment, StudentProfile, User, Section]]:
    return list(db.execute(
        select(Enrollment, StudentProfile, User, Section)
        .join(StudentProfile, StudentProfile.user_id == Enrollment.student_id)
        .join(User, User.id == StudentProfile.user_id)
        .join(Section, Section.id == StudentProfile.section_id)
        .join(Batch, Batch.id == Section.batch_id)
        .where(Enrollment.offering_id == offering_id)
        .order_by(Batch.code, Section.name, StudentProfile.roll_no)
        .options(joinedload(Section.batch))).all())


def session_out(db: Session, s: AttendanceSession) -> SessionOut:
    o = _load_offering(db, s.offering_id)
    thr = threshold(db)
    marks = {a.student_id: a for a in db.scalars(select(Attendance).where(Attendance.session_id == s.id)).all()}
    t = tallies(db, [o.id]).get(o.id, OfferingTally())
    slot = db.get(TimeSlot, s.time_slot_id) if s.time_slot_id else None
    taker = db.get(User, s.taken_by) if s.taken_by else None
    students = []
    for e, sp, u, sec in _roster(db, o.id):
        a = marks.get(u.id)
        students.append(RosterRow(student_id=u.id, student_no=sp.student_no, roll_no=sp.roll_no, name=u.full_name,
                                  section=sec.label, status=a.status if a else None, source=a.source if a else None,
                                  marked_at=a.marked_at if a else None, percent=t.students[u.id].pct,
                                  enroll_type=e.enroll_type.value))
    return SessionOut(
        id=s.id, offering_id=o.id, course_code=o.course.code, course_title=o.course.title, section=o.section.label,
        class_date=s.class_date, slot_id=s.time_slot_id, slot_text=slot_text(slot), method=s.method.value,
        qr_open=is_open(s), qr_ends_at=s.qr_expires_at if s.qr_token else None,
        taken_by=taker.full_name if taker else None, counts=session_counts(db, [s])[s.id], threshold=thr,
        students=students, editable=editable(s))


def _alert_low(db: Session, o: CourseOffering, before: dict[int, Tally], after: dict[int, Tally], thr: int) -> int:
    """Tell students who just dropped below the minimum (once per drop, not after every class)."""
    newly = []
    for sid, t in after.items():
        if t.marked < MIN_MARKED_FOR_ALERT or t.pct is None or t.pct >= thr:
            continue
        b = before.get(sid)
        if b is None or b.marked < MIN_MARKED_FOR_ALERT or (b.pct is not None and b.pct >= thr):
            newly.append((sid, t))
    for sid, t in newly:
        notify(db, [sid], "attendance_low", f"Your attendance in {o.course.code} is {t.pct:g}%",
               f"The minimum is {thr}%. Below it you may not be allowed to sit the final exam of "
               f"{o.course.title}. Talk to your course teacher if you missed classes for a valid reason.",
               "/student/attendance")
    return len(newly)


def _snapshot(db: Session, offering_id: int) -> dict[int, Tally]:
    t = tallies(db, [offering_id]).get(offering_id, OfferingTally())
    return {sid: Tally(x.present, x.late, x.absent) for sid, x in t.students.items()}


def save_marks(db: Session, teacher: User | None, s: AttendanceSession, data: MarksIn) -> int:
    """Upsert marks; returns how many students were alerted about low attendance."""
    if teacher is not None and not editable(s):
        raise ServiceError(f"Attendance older than {EDIT_DAYS} days can't be changed.")
    enrolled = set(db.scalars(select(Enrollment.student_id).where(Enrollment.offering_id == s.offering_id)).all())
    if any(m.student_id not in enrolled for m in data.marks):
        raise ServiceError("Some of those students aren't enrolled in this course section.")
    o = _load_offering(db, s.offering_id)
    before = _snapshot(db, o.id)
    existing = {a.student_id: a for a in db.scalars(select(Attendance).where(Attendance.session_id == s.id)).all()}
    now = utcnow()
    for m in data.marks:
        a = existing.get(m.student_id)
        if a is None:
            db.add(Attendance(session_id=s.id, student_id=m.student_id, status=m.status, source="manual", marked_at=now))
        elif a.status != m.status:
            a.status, a.source, a.marked_at = m.status, "manual", now
    if data.rest is not None:
        given = {m.student_id for m in data.marks}
        for sid in sorted(enrolled - given - set(existing)):
            db.add(Attendance(session_id=s.id, student_id=sid, status=data.rest, source="manual", marked_at=now))
    if teacher is not None:
        s.taken_by = teacher.id
    db.flush()
    return _alert_low(db, o, before, _snapshot(db, o.id), threshold(db))


def delete_session(db: Session, s: AttendanceSession) -> None:
    if not editable(s):
        raise ServiceError(f"Attendance older than {EDIT_DAYS} days can't be deleted.")
    db.delete(s)


# --- QR check-in -------------------------------------------------------------------------------------------------

def _step_seconds() -> int:
    return max(5, get_settings().attendance_qr_step_seconds)


def _step(now: float | None = None) -> int:
    return int((now if now is not None else _time.time()) // _step_seconds())


def qr_code(token: str, step: int) -> str:
    key = get_settings().jwt_secret.encode()
    digest = hmac.new(key, f"attendance:{token}:{step}".encode(), hashlib.sha256).digest()
    return f"{int.from_bytes(digest[:4], 'big') % 1_000_000:06d}"


def start_qr(db: Session, s: AttendanceSession, minutes: int) -> None:
    if s.class_date != date.today():
        raise ServiceError("QR check-in works only on the day of the class. Use the checklist for other days.")
    if not is_open(s):
        s.qr_token = secrets.token_urlsafe(18)
    s.method = AttendanceMethod.QR
    s.qr_expires_at = utcnow() + timedelta(minutes=minutes)


def finalize(db: Session, s: AttendanceSession) -> bool:
    """Close a QR check-in whose time is up: everyone who didn't check in is marked absent."""
    if not s.qr_token or is_open(s):
        return False
    save_marks(db, None, s, MarksIn(marks=[], rest=AttendanceStatus.ABSENT))
    s.qr_token = None
    return True


def stop_qr(db: Session, s: AttendanceSession) -> None:
    if s.qr_token:
        s.qr_expires_at = utcnow()
        finalize(db, s)


def finalize_expired(db: Session) -> int:
    rows = db.scalars(select(AttendanceSession).where(AttendanceSession.qr_token.is_not(None),
                                                      AttendanceSession.qr_expires_at <= utcnow())).all()
    return sum(finalize(db, s) for s in rows)


def qr_state(db: Session, s: AttendanceSession) -> QrOut:
    step_s = _step_seconds()
    counts = session_counts(db, [s])[s.id]
    recent = [name for name, in db.execute(
        select(User.full_name).join(Attendance, Attendance.student_id == User.id)
        .where(Attendance.session_id == s.id, Attendance.source == "qr")
        .order_by(Attendance.marked_at.desc(), Attendance.id.desc()).limit(6)).all()]
    if not is_open(s):
        return QrOut(session_id=s.id, open=False, code=None, url=None, svg=None, step_seconds=step_s, refresh_in=0,
                     ends_at=None, counts=counts, recent=recent)
    now = _time.time()
    code = qr_code(s.qr_token, _step(now))
    url = f"{get_settings().app_url}/student/attendance?t={s.qr_token}&c={code}"
    svg = segno.make(url, error="m").svg_inline(scale=1, border=2, omitsize=True, dark="#0E2341", light="#FFFFFF")
    return QrOut(session_id=s.id, open=True, code=code, url=url, svg=svg, step_seconds=step_s,
                 refresh_in=round(step_s - (now % step_s), 1), ends_at=s.qr_expires_at, counts=counts, recent=recent)


def student_offerings(db: Session, student_id: int, sem: Semester) -> set[int]:
    return rsvc.student_offering_ids(db, student_id, sem.id)


def check_in(db: Session, student: User, data: CheckInIn) -> CheckInOut:
    sem = _semester(db)
    mine = student_offerings(db, student.id, sem)
    stmt = select(AttendanceSession).where(AttendanceSession.qr_token.is_not(None),
                                           AttendanceSession.qr_expires_at > utcnow())
    if data.token:
        stmt = stmt.where(AttendanceSession.qr_token == data.token)
    else:
        stmt = stmt.where(AttendanceSession.offering_id.in_(mine))
    candidates = db.scalars(stmt).all()
    if data.token:
        if not candidates:
            raise ServiceError("This check-in has closed. Ask your teacher if you were in class.")
        if candidates[0].offering_id not in mine:
            raise ServiceError("You aren't enrolled in this course section, so you can't check in to it.", 403)
    step = _step()
    match = next((s for s in candidates if data.code in (qr_code(s.qr_token, step), qr_code(s.qr_token, step - 1))),
                 None)
    if match is None:
        raise ServiceError("That code has changed. Scan the code on the screen again." if data.token else
                           "That code doesn't match an open check-in for your courses. Check the code on the screen.")
    o = _load_offering(db, match.offering_id)
    slot = db.get(TimeSlot, match.time_slot_id) if match.time_slot_id else None
    a = db.scalar(select(Attendance).where(Attendance.session_id == match.id, Attendance.student_id == student.id))
    already = a is not None
    if a is None:
        a = Attendance(session_id=match.id, student_id=student.id, status=AttendanceStatus.PRESENT, source="qr",
                       marked_at=utcnow())
        db.add(a)
        db.flush()
    message = (f"You're already marked {a.status.value} for this class." if already
               else f"Checked in to {o.course.code}. You're marked present.")
    return CheckInOut(course_code=o.course.code, course_title=o.course.title, class_date=match.class_date,
                      slot_text=slot_text(slot), status=a.status, already=already, message=message)


# --- Reports -----------------------------------------------------------------------------------------------------

def _rows(db: Session, o: CourseOffering, t: OfferingTally, thr: int) -> list[StudentAttendanceRow]:
    out = []
    for _, sp, u, sec in _roster(db, o.id):
        x = t.students.get(u.id, Tally())
        out.append(StudentAttendanceRow(student_id=u.id, student_no=sp.student_no, roll_no=sp.roll_no,
                                        name=u.full_name, section=sec.label, present=x.present, late=x.late,
                                        absent=x.absent, percent=x.pct, status=status_of(x.pct, thr)))
    return out


def _average(t: OfferingTally) -> float | None:
    return percent(sum(x.attended for x in t.students.values()), sum(x.marked for x in t.students.values()))


def at_risk(t: OfferingTally, thr: int) -> int:
    return sum(1 for x in t.students.values() if x.marked >= MIN_MARKED_FOR_ALERT and x.pct is not None and x.pct < thr)


def offering_report(db: Session, teacher: User, offering_id: int) -> OfferingReport:
    o = _load_offering(db, offering_id)
    if o is None or o.teacher_id != teacher.id:
        raise NotFound("Course section not found among your classes.")
    thr = threshold(db)
    t = tallies(db, [o.id]).get(o.id, OfferingTally())
    sessions = db.scalars(select(AttendanceSession).where(AttendanceSession.offering_id == o.id)
                          .order_by(AttendanceSession.class_date.desc(), AttendanceSession.id.desc())).all()
    counts = session_counts(db, list(sessions))
    slots = {s.id: s for s in db.scalars(select(TimeSlot)).all()}
    return OfferingReport(
        offering_id=o.id, course_code=o.course.code, course_title=o.course.title, section=o.section.label,
        threshold=thr, average=_average(t), students=_rows(db, o, t, thr),
        sessions=[SessionSummary(id=s.id, class_date=s.class_date, slot_text=slot_text(slots.get(s.time_slot_id)),
                                 method=s.method.value, counts=counts[s.id]) for s in sessions])


def report_csv(r: OfferingReport) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"{r.course_code} {r.course_title}", r.section, f"Minimum {r.threshold}%"])
    w.writerow(["Student ID", "Roll", "Name", "Section", "Present", "Late", "Absent", "Attendance %", "Status"])
    for s in r.students:
        w.writerow([s.student_no, s.roll_no, s.name, s.section, s.present, s.late, s.absent,
                    "" if s.percent is None else s.percent,
                    {"ok": "OK", "warning": "Close to the minimum", "low": "Below the minimum", "none": "No classes yet"}[s.status]])
    return "﻿" + buf.getvalue()  # BOM so Excel opens Bangla names correctly


def teacher_courses(db: Session, teacher: User) -> list[TeacherCourseAttendance]:
    sem = current_semester(db)
    if sem is None:
        return []
    offerings = _teacher_offerings(db, teacher, sem)
    thr = threshold(db)
    t = tallies(db, [o.id for o in offerings])
    enrolled = dict(db.execute(select(Enrollment.offering_id, func.count())
                               .where(Enrollment.offering_id.in_([o.id for o in offerings]))
                               .group_by(Enrollment.offering_id)).all())
    out = []
    for o in offerings:
        x = t.get(o.id, OfferingTally())
        out.append(TeacherCourseAttendance(offering_id=o.id, course_code=o.course.code, course_title=o.course.title,
                                           section=o.section.label, students=enrolled.get(o.id, 0),
                                           sessions=x.sessions, average=_average(x), at_risk=at_risk(x, thr)))
    out.sort(key=lambda c: (c.course_code, c.section))
    return out


def remaining_meetings(db: Session, sem: Semester, routine: Routine | None, offering_ids: set[int],
                       start: date) -> dict[int, int]:
    """Weekly-routine classes left for each offering from `start` to the end of the semester."""
    out = {o: 0 for o in offering_ids}
    if routine is None or start > sem.end_date:
        return out
    per_day: dict[int, list[int]] = defaultdict(list)
    for e in routine.entries:
        if e.offering_id in offering_ids:
            per_day[e.day_of_week].append(e.offering_id)
    work = set(working_days(db))
    holidays = set(db.scalars(select(CalendarDayOff.day).where(CalendarDayOff.day >= start,
                                                               CalendarDayOff.day <= sem.end_date)).all())
    d = start
    while d <= sem.end_date:
        if d.weekday() in work and d not in holidays:
            for off in per_day.get(d.weekday(), []):
                out[off] += 1
        d += timedelta(days=1)
    return out


def can_miss(attended: int, marked: int, remaining: int, thr: int) -> int | None:
    total = marked + remaining
    if total == 0:
        return None
    return attended + remaining - math.ceil(thr * total / 100)


def my_attendance(db: Session, student: User, *, records: int = 8) -> MyAttendanceOut:
    thr = threshold(db)
    sem = current_semester(db)
    if sem is None:
        return MyAttendanceOut(semester=None, threshold=thr, semester_end=None, courses=[], open_checkins=[])
    rows = db.scalars(select(Enrollment).join(Enrollment.offering)
                      .where(Enrollment.student_id == student.id, CourseOffering.semester_id == sem.id)
                      .options(joinedload(Enrollment.offering).joinedload(CourseOffering.course),
                               joinedload(Enrollment.offering).joinedload(CourseOffering.teacher)
                               .joinedload(TeacherProfile.user))).all()
    offerings = {e.offering_id: e.offering for e in rows}
    t = tallies(db, set(offerings))
    routine = rsvc.published_routine(db, sem.id)
    left = remaining_meetings(db, sem, routine, set(offerings), date.today() + timedelta(days=1))
    slots = {s.id: s for s in db.scalars(select(TimeSlot)).all()}
    history: dict[int, list[MyAttendanceRecord]] = defaultdict(list)
    for a, s in db.execute(select(Attendance, AttendanceSession)
                           .join(AttendanceSession, AttendanceSession.id == Attendance.session_id)
                           .where(Attendance.student_id == student.id,
                                  AttendanceSession.offering_id.in_(offerings))
                           .order_by(AttendanceSession.class_date.desc(), AttendanceSession.id.desc())).all():
        if len(history[s.offering_id]) < records:
            history[s.offering_id].append(MyAttendanceRecord(class_date=s.class_date,
                                                             slot_text=slot_text(slots.get(s.time_slot_id)),
                                                             status=a.status, source=a.source))
    courses = []
    for off, o in offerings.items():
        x = t.get(off, OfferingTally()).students.get(student.id, Tally())
        courses.append(MyCourseAttendance(
            offering_id=off, course_code=o.course.code, course_title=o.course.title,
            course_type=o.course.course_type.value, teacher=o.teacher.user.full_name if o.teacher else None,
            held=x.marked, present=x.present, late=x.late, absent=x.absent, percent=x.pct,
            status=status_of(x.pct, thr), remaining=left.get(off, 0),
            can_miss=can_miss(x.attended, x.marked, left.get(off, 0), thr) if x.marked or left.get(off) else None,
            records=history.get(off, [])))
    order = {"low": 0, "warning": 1, "ok": 2, "none": 3}
    courses.sort(key=lambda c: (order[c.status], c.course_code))
    open_now = db.execute(select(AttendanceSession, Course.code, TimeSlot.start_time)
                          .join(CourseOffering, CourseOffering.id == AttendanceSession.offering_id)
                          .join(Course, Course.id == CourseOffering.course_id)
                          .outerjoin(TimeSlot, TimeSlot.id == AttendanceSession.time_slot_id)
                          .where(AttendanceSession.offering_id.in_(offerings),
                                 AttendanceSession.qr_token.is_not(None),
                                 AttendanceSession.qr_expires_at > utcnow())).all()
    return MyAttendanceOut(semester=sem.name, threshold=thr, semester_end=sem.end_date, courses=courses,
                           open_checkins=[f"{code} · {start:%H:%M}" if start else code for _, code, start in open_now])
