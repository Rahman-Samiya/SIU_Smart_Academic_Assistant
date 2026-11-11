"""Demo activity on top of the base seed, so every page has something to show:

- a published class routine and a published mid-term exam routine (starting in about 9 days);
- attendance for every class in the routine over the last few weeks, with a handful of
  students below the minimum (and their low-attendance notifications);
- practice quizzes for the demo student, so Weak topics and the study planner have data;
- teacher notices and course materials (links, no files);
- assistant conversations in English, Bangla and Banglish over the last two weeks, so Chat
  insights has data (answered from data, without calling Claude).

Run by `python -m scripts.seed` (skip it with --basic). Deterministic: the same day gives the
same data.
"""
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session, selectinload

from app.db.base import utcnow
from app.models import (
    Attendance, AttendanceSession, CalendarDayOff, ChatLog, ChatSession, Course, CourseOffering, Enrollment, Material,
    Notice, Notification, Question, QuizAnswer, QuizAttempt, Semester, User,
)
from app.models.enums import AttendanceMethod, AttendanceStatus, ChatSender, NoticeTarget, ReviewStatus
from app.schemas.exam import ExamConfigIn
from app.services import attendance as att
from app.services import exams as esvc
from app.services import routines as rsvc
from app.services.academic import current_semester
from app.services.notify import notify
from app.solver.class_routine import load_problem

DEMO_STUDENT = "student@siu.edu.bd"
DEMO_TEACHER = "rahim@siu.edu.bd"
ADMIN = "admin@siu.edu.bd"


def _utc(d: date, t: time) -> datetime:
    """Local wall-clock time on the server -> naive UTC (how DATETIMEs are stored)."""
    return datetime.combine(d, t).astimezone(timezone.utc).replace(tzinfo=None)


def _fit_semester(db: Session, today: date) -> tuple[Semester, bool]:
    """The demo needs 'today' well inside the semester (history behind, exams ahead). If the
    seeded dates don't fit (the demo is run in another season), move the semester around today."""
    sem = current_semester(db)
    moved = False
    if not (sem.start_date + timedelta(days=28) <= today <= sem.end_date - timedelta(days=35)):
        sem.start_date, sem.end_date = today - timedelta(weeks=9), today + timedelta(weeks=8)
        moved = True
        db.flush()
    return sem, moved


def publish_routines(db: Session, today: date, *, time_limit: int = 15) -> dict[str, str]:
    admin = db.scalar(select(User).where(User.email == ADMIN))
    sem, moved = _fit_semester(db, today)
    [routine] = rsvc.generate(db, sem, admin, alternatives=1, time_limit=time_limit)
    rsvc.publish(db, routine, admin)
    db.flush()
    start = today + timedelta(days=9)
    end = min(start + timedelta(days=18), sem.end_date)
    cfg = ExamConfigIn(title=f"{sem.name} Mid-term", exam_type="mid", start_date=start, end_date=end,
                       slot_times=[{"start": "10:00", "end": "12:00"}, {"start": "14:00", "end": "16:00"}],
                       min_gap_days=1, max_exams_per_day=1, allow_shared_rooms=True, seat_strategy="roll")
    [schedule] = esvc.generate(db, sem, admin, cfg, alternatives=1, time_limit=time_limit)
    db.flush()
    schedule = esvc.get_schedule(db, schedule.id)
    esvc.publish(db, schedule, admin)
    db.flush()
    out = {"class routine": routine.name, "exam routine": f"{schedule.title} ({start:%d %b}–{end:%d %b})"}
    if moved:
        out["semester dates"] = f"moved to {sem.start_date:%d %b %Y}–{sem.end_date:%d %b %Y} to fit today"
    return out


def attendance_history(db: Session, today: date, *, weeks: int = 4, rng: random.Random) -> dict[str, int]:
    """Attendance for every routine class from `weeks` ago up to yesterday."""
    sem = current_semester(db)
    routine = rsvc.published_routine(db, sem.id)
    p = load_problem(db, sem.id)
    holidays = set(db.scalars(select(CalendarDayOff.day)).all())
    teacher_of = {o.id: o.teacher_id for o in db.scalars(select(CourseOffering)
                                                         .where(CourseOffering.semester_id == sem.id)).all()}
    roster: dict[int, list[int]] = defaultdict(list)
    for off, sid in db.execute(select(Enrollment.offering_id, Enrollment.student_id)).all():
        roster[off].append(sid)

    # How likely each student is to come: most 85-98%, a few around 60%.
    demo = db.scalar(select(User.id).where(User.email == DEMO_STUDENT))
    students = sorted({s for ids in roster.values() for s in ids})
    habit = {s: (rng.uniform(0.52, 0.68) if rng.random() < 0.05 else rng.uniform(0.88, 0.99)) for s in students}
    habit[demo] = 0.93
    # The demo student skips one course often enough to be close to the minimum.
    demo_course = db.scalar(select(Enrollment.offering_id).join(CourseOffering).join(Course)
                            .where(Enrollment.student_id == demo, Course.code == "CSE-305"))

    start = max(sem.start_date, today - timedelta(weeks=weeks))
    sessions = marks = 0
    held: dict[int, int] = defaultdict(int)
    d = start
    while d < today:
        if d in holidays or d.weekday() not in p.days:
            d += timedelta(days=1)
            continue
        for a, _ in rsvc._busy_on(db, routine, p, d):
            if a.start < 0 or not teacher_of.get(a.offering_id):
                continue
            slot = p.slots[a.start]
            qr = rng.random() < 0.35
            s = AttendanceSession(offering_id=a.offering_id, class_date=d, time_slot_id=slot.id,
                                  method=AttendanceMethod.QR if qr else AttendanceMethod.MANUAL,
                                  taken_by=teacher_of[a.offering_id])
            db.add(s)
            db.flush()
            sessions += 1
            held[a.offering_id] += 1
            when = _utc(d, slot.start)
            rows = []
            for sid in roster[a.offering_id]:
                r = rng.random()
                if sid == demo and a.offering_id == demo_course:
                    r = 1.0 if held[a.offering_id] % 4 == 0 else 0.0  # misses every 4th class: 75%
                p_come = habit[sid]
                status = (AttendanceStatus.ABSENT if r > p_come else
                          AttendanceStatus.LATE if r > p_come - 0.03 else AttendanceStatus.PRESENT)
                rows.append({"session_id": s.id, "student_id": sid, "status": status,
                             "source": "qr" if qr and status != AttendanceStatus.ABSENT else "manual",
                             "marked_at": when + timedelta(minutes=rng.randint(1, 12))})
            if rows:
                db.execute(insert(Attendance), rows)
                marks += len(rows)
        d += timedelta(days=1)

    # Tell the students who are below the minimum (as the app does when it happens).
    thr = att.threshold(db)
    codes = dict(db.execute(select(CourseOffering.id, Course.code).join(Course)
                            .where(CourseOffering.semester_id == sem.id)).all())
    alerted = 0
    for off, t in att.tallies(db, list(roster)).items():
        for sid, x in t.students.items():
            if x.marked >= att.MIN_MARKED_FOR_ALERT and x.pct is not None and x.pct < thr:
                notify(db, [sid], "attendance_low", f"Your attendance in {codes.get(off, 'a course')} is {x.pct:g}%",
                       f"The minimum is {thr}%. Below it you may not be allowed to sit the final exam.",
                       "/student/attendance")
                alerted += 1
    return {"attendance sessions": sessions, "attendance marks": marks, "low-attendance alerts": alerted}


def quiz_history(db: Session, rng: random.Random) -> int:
    """Four finished practice quizzes for the demo student: Deadlock goes badly, the rest well."""
    student = db.scalar(select(User).where(User.email == DEMO_STUDENT))
    made = 0
    for code, weak in (("CSE-301", {"deadlock"}), ("CSE-303", {"normalization"})):
        course = db.scalar(select(Course).where(Course.code == code))
        if course is None:
            continue
        pool = db.scalars(select(Question).where(Question.course_id == course.id,
                                                 Question.status == ReviewStatus.APPROVED)
                          .options(selectinload(Question.tags))).all()
        if len(pool) < 4:
            continue

        def topics_of(q: Question) -> set[str]:
            return {t.name.lower() for t in q.tags} or {(q.chapter or "").lower()}

        on_weak = [q for q in pool if topics_of(q) & weak]
        others = [q for q in pool if q not in on_weak]
        for k in range(2):
            # Every quiz includes the weak topic's questions, so it is answered often enough to count.
            picked = on_weak[:4] + rng.sample(others, min(6, len(others)))
            finished = utcnow() - timedelta(days=6 - 3 * k, hours=rng.randint(1, 5))
            attempt = QuizAttempt(student_id=student.id, course_id=course.id, total=len(picked), score=0,
                                  settings={"count": len(picked), "topics": [], "difficulty": None},
                                  started_at=finished - timedelta(minutes=12), finished_at=finished)
            db.add(attempt)
            db.flush()
            score = 0
            for q in picked:
                right = rng.random() < (0.25 if topics_of(q) & weak else 0.85)
                score += right
                db.add(QuizAnswer(attempt_id=attempt.id, question_id=q.id, chosen=q.answer if right else "(skipped)",
                                  is_correct=right))
            attempt.score = score
            made += 1
    return made


def teacher_posts(db: Session) -> int:
    rahim = db.scalar(select(User).where(User.email == DEMO_TEACHER))
    sem = current_semester(db)
    offs = db.scalars(select(CourseOffering).join(Course).where(CourseOffering.teacher_id == rahim.id,
                                                                CourseOffering.semester_id == sem.id,
                                                                Course.code == "CSE-301")).all()
    now = utcnow()
    n = 0
    for i, o in enumerate(offs):
        if i == 0:  # one notice (section A); materials for every section
            db.add(Notice(author_id=rahim.id, title="CT-2 next week",
                          body="CT-2 covers Deadlock and Memory Management (chapters 7–8). 30 minutes, in the usual "
                               "class time. Bring your ID card.", target_type=NoticeTarget.OFFERING, target_id=o.id,
                          published_at=now - timedelta(days=2), notified_at=now - timedelta(days=2)))
            n += 1
        db.add(Material(offering_id=o.id, uploaded_by=rahim.id, title="Lecture 7: Deadlock (slides)",
                        description="Slides from the class, with the banker's algorithm example.",
                        link="https://www.os-book.com/OS10/slide-dir/index.html"))
        db.add(Material(offering_id=o.id, uploaded_by=rahim.id, title="Practice problems: CPU scheduling",
                        link="https://pages.cs.wisc.edu/~remzi/OSTEP/"))
        n += 2
    return n


CHATS = {
    DEMO_STUDENT: [
        ["kalke amar ki class ache?", "porer class kothay?", "dhonnobad"],
        ["আমার পরীক্ষার সিট কোথায়?", "CSE-301 পরীক্ষা কবে?"],
        ["amar attendance koto?", "attendance er niyom ki?"],
        ["Who teaches Database Systems?", "Farhana mam er email?"],
        ["What happens if I miss an exam because I'm sick?"],
        ["canteen e ki biryani pawa jay?"],
    ],
    DEMO_TEACHER: [
        ["amar duty kobe?", "ekhon kon room khali?"],
        ["What are my classes today?", "latest notices"],
    ],
    ADMIN: [
        ["Which rooms are free now?", "Rahim sir er duty kobe?"],
        ["CSE-303 কে পড়ান?"],
    ],
}


def conversations(db: Session, rng: random.Random) -> int:
    """Real answers from the chat service (from data, without Claude), dated over the last two weeks."""
    from app.services import chat

    made = 0
    with patch.object(chat, "ai_enabled", lambda: False):
        for email, sessions in CHATS.items():
            user = db.scalar(select(User).where(User.email == email))
            for i, questions in enumerate(sessions):
                session_id = None
                for q in questions:
                    chat.limiter.reset(f"chat:{user.id}")
                    turn = chat.prepare(db, user, q, session_id)
                    session_id = turn.session_id
                    for _ in chat.stream_answer(db, turn):
                        pass
                    made += 1
                # Spread the conversations over the last 13 days, and rate a few answers.
                shift = timedelta(days=(i * 5 + len(email)) % 13, hours=rng.randint(0, 6))
                logs = db.scalars(select(ChatLog).where(ChatLog.session_id == session_id)).all()
                for log in logs:
                    log.created_at = log.created_at - shift
                    if log.sender == ChatSender.ASSISTANT:
                        log.latency_ms = rng.randint(180, 900)  # answers from data are quick
                    if log.sender == ChatSender.ASSISTANT and rng.random() < 0.5:
                        log.feedback = -1 if "canteen" in q else 1
                db.execute(update(ChatSession).where(ChatSession.id == session_id)
                           .values(created_at=ChatSession.created_at - shift, updated_at=ChatSession.updated_at - shift))
    db.flush()
    return made


def add_demo_activity(db: Session, *, today: date | None = None, weeks: int = 4, time_limit: int = 15) -> dict[str, object]:
    today = today or date.today()
    rng = random.Random(f"siu-demo-{today.isoformat()}")
    out: dict[str, object] = dict(publish_routines(db, today, time_limit=time_limit))
    db.commit()
    out.update(attendance_history(db, today, weeks=weeks, rng=rng))
    db.commit()
    out["practice quizzes"] = quiz_history(db, rng)
    out["teacher notices and materials"] = teacher_posts(db)
    db.commit()
    out["assistant questions"] = conversations(db, rng)
    # Older notifications have been seen; the last day's stay unread so the bell has news.
    db.execute(update(Notification).where(Notification.created_at < utcnow() - timedelta(days=1))
               .values(is_read=True))
    db.commit()
    return out

