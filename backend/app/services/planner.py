"""Study planner: a day-by-day plan from today to the last exam.

Rule-based, so it works without an API key:

- Exam dates come from the published exam routine (with room and seat), or from dates the
  student enters before the routine is out.
- Each course needs about 4 hours of study per credit, plus 2 hours per weak topic from the
  student's quizzes.
- Each day's study blocks go to the course with the most study still needed per day left
  before its exam, so nearer exams get more time.
- Topics come in this order: weak topics first (study, then a practice quiz), then the topics
  asked most often in the question bank, then a second round of revision.
- The day before an exam is kept for that course: revise everything, solve a past paper, and
  check the seat and admit card. On an exam day, the remaining time goes to the next exam.
- Rest days are kept free unless an exam is the next day.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models import (
    Course, CourseOffering, Enrollment, ExamEntry, ExamRoom, ExamSchedule, ExamSlot, Question, QuestionTag, Room,
    SeatPlan, StudyPlan, Tag, User,
)
from app.models.enums import ReviewStatus
from app.schemas.engagement import (
    PlanDay, PlanExam, PlannerCourse, PlannerIn, PlannerOut, PlanTask, StudyPlanOut,
)
from app.services import exams as exam_svc
from app.services import quiz
from app.services.academic import current_semester
from app.services.errors import NotFound, ServiceError

HOURS_PER_CREDIT = 4
HOURS_PER_WEAK_TOPIC = 2
MAX_DAYS = 120
GENERIC_TOPICS = ["Lecture notes and slides", "Class test questions", "Textbook exercises"]


# --- Inputs -------------------------------------------------------------------------------------------------------

def _courses(db: Session, student: User) -> list[Course]:
    sem = current_semester(db)
    if sem is None:
        return []
    return list(db.scalars(select(Course).join(CourseOffering, CourseOffering.course_id == Course.id)
                           .join(Enrollment, Enrollment.offering_id == CourseOffering.id)
                           .where(Enrollment.student_id == student.id, CourseOffering.semester_id == sem.id)
                           .order_by(Course.code)).unique().all())


def _schedule(db: Session) -> ExamSchedule | None:
    """The published exam routine whose exams are still ahead (the earliest one if several)."""
    sem = current_semester(db)
    today = date.today()
    live = [s for s in exam_svc.published_schedules(db, sem.id if sem else None) if s.end_date >= today]
    return live[0] if live else None


def routine_exams(db: Session, student: User, schedule: ExamSchedule | None) -> list[PlanExam]:
    if schedule is None:
        return []
    rows = db.execute(
        select(Course.id, Course.code, Course.title, ExamSlot.exam_date, ExamSlot.start_time, Room.code,
               SeatPlan.seat_no)
        .join(ExamEntry, ExamEntry.id == SeatPlan.exam_entry_id)
        .join(ExamSlot, ExamSlot.id == ExamEntry.exam_slot_id)
        .join(Course, Course.id == ExamEntry.course_id)
        .join(ExamRoom, ExamRoom.id == SeatPlan.exam_room_id)
        .join(Room, Room.id == ExamRoom.room_id)
        .where(ExamEntry.schedule_id == schedule.id, SeatPlan.student_id == student.id)
        .order_by(ExamSlot.exam_date, ExamSlot.start_time)).all()
    return [PlanExam(course_id=cid, course_code=code, course_title=title, day=d, start=st, room=room,
                     seat=str(seat) if seat is not None else None)
            for cid, code, title, d, st, room, seat in rows]


def _weak(db: Session, student: User) -> dict[int, list[str]]:
    out: dict[int, list[str]] = defaultdict(list)
    for t in quiz.weak_topics(db, student).topics:
        if t.weak:
            out[t.course_id].append(t.topic)
    return out


def _bank_topics(db: Session, course_ids: set[int], limit: int = 10) -> dict[int, list[str]]:
    """Topics asked most often in the approved question bank, per course (chapters as a fallback)."""
    out: dict[int, list[str]] = defaultdict(list)
    if not course_ids:
        return out
    rows = db.execute(select(Question.course_id, Tag.name, func.count().label("n"))
                      .join(QuestionTag, QuestionTag.question_id == Question.id).join(Tag, Tag.id == QuestionTag.tag_id)
                      .where(Question.course_id.in_(course_ids), Question.status == ReviewStatus.APPROVED)
                      .group_by(Question.course_id, Tag.name).order_by(func.count().desc(), Tag.name)).all()
    for cid, name, _ in rows:
        if len(out[cid]) < limit:
            out[cid].append(name)
    missing = course_ids - set(out)
    if missing:
        for cid, chapter, _ in db.execute(
                select(Question.course_id, Question.chapter, func.count())
                .where(Question.course_id.in_(missing), Question.chapter.is_not(None),
                       Question.status == ReviewStatus.APPROVED)
                .group_by(Question.course_id, Question.chapter).order_by(func.count().desc())).all():
            if len(out[cid]) < limit:
                out[cid].append(chapter)
    return out


def _has_past_papers(db: Session, course_ids: set[int]) -> set[int]:
    return set(db.scalars(select(Question.course_id).where(Question.course_id.in_(course_ids),
                                                           Question.status == ReviewStatus.APPROVED,
                                                           Question.exam_year.is_not(None)).distinct()).all())


# --- Planning ------------------------------------------------------------------------------------------------------

@dataclass
class _Course:
    exam: PlanExam
    weak: list[str]
    queue: list[tuple[str, str | None]]  # (kind, topic)
    need: int  # minutes
    given: int = 0
    pos: int = 0
    seen: set[str] = field(default_factory=set)

    def next_item(self) -> tuple[str, str | None, bool]:
        """(kind, topic, is_revision) — cycles through the queue; the second round is revision."""
        kind, topic = self.queue[self.pos % len(self.queue)]
        revision = self.pos >= len(self.queue)
        self.pos += 1
        return kind, topic, revision


def _queue(weak: list[str], bank: list[str]) -> list[tuple[str, str | None]]:
    items: list[tuple[str, str | None]] = []
    for w in weak:
        items += [("study", w), ("practice", w)]
    others = [b for b in bank if b.lower() not in {w.lower() for w in weak}] or ([] if weak else GENERIC_TOPICS)
    items += [("study", b) for b in others]
    items.append(("practice", None))
    return items


def _fmt_minutes(m: int) -> str:
    h, r = divmod(m, 60)
    return f"{h} h {r} min" if h and r else (f"{h} h" if h else f"{r} min")


def build(exams: list[PlanExam], weak: dict[int, list[str]], bank: dict[int, list[str]], papers: set[int], *,
          credits: dict[int, float] | None = None, hours_per_day: float, rest_days: list[int], start: date, from_routine: bool) -> tuple[list[PlanDay], list[str]]:
    exams = sorted(exams, key=lambda e: (e.day, e.start or time(0)))
    last = exams[-1].day
    block = 30 if hours_per_day < 1.5 else 60
    daily = int(round(hours_per_day * 60 / block)) * block
    courses = {e.course_id: _Course(exam=e, weak=weak.get(e.course_id, []),
                                    queue=_queue(weak.get(e.course_id, []), bank.get(e.course_id, [])),
                                    need=0) for e in exams}
    for c in courses.values():
        c.need = int((HOURS_PER_CREDIT * float((credits or {}).get(c.exam.course_id) or 3) + HOURS_PER_WEAK_TOPIC * len(c.weak)) * 60)

    days: list[PlanDay] = []
    d = start
    while d <= last:
        today_exams = [c for c in courses.values() if c.exam.day == d]
        tomorrow = [c for c in courses.values() if c.exam.day == d + timedelta(days=1)]
        tasks: list[PlanTask] = []

        def add(course: _Course | None, title: str, minutes: int, kind: str, detail: str | None = None,
                topic: str | None = None, link: str | None = None):
            tasks.append(PlanTask(id=f"{d:%Y%m%d}-{len(tasks) + 1}", course_code=course.exam.course_code if course else None,
                                  title=title, detail=detail, minutes=minutes, kind=kind, topic=topic, link=link))

        for c in today_exams:
            e = c.exam
            where = " · ".join(x for x in [f"{e.start:%H:%M}" if e.start else None,
                                           f"Room {e.room}" if e.room else None,
                                           f"Seat {e.seat}" if e.seat else None] if x)
            add(c, f"Exam: {e.course_code} {e.course_title}", 0, "exam",
                (where + ". " if where else "") + "Bring your admit card and ID card.")
        rest = d.weekday() in rest_days and not today_exams and not tomorrow
        capacity = 0 if rest else (daily // 2 // block * block if today_exams else daily)

        if tomorrow and capacity:
            share = max(block, capacity // len(tomorrow) // block * block)
            for c in tomorrow:
                code = c.exam.course_code
                left = share
                if c.weak:
                    m = min(left, max(block, share // 3 // block * block))
                    add(c, f"{code}: go over your weak topics", m, "revise", ", ".join(c.weak[:4]))
                    left -= m
                if c.exam.course_id in papers and left > block:
                    m = max(block, left // 2 // block * block)
                    add(c, f"{code}: solve a past paper under exam time", m, "paper",
                        "Pick a past final or mid-term from the question bank and time yourself.", link="/student/questions")
                    left -= m
                if left > 0:
                    add(c, f"{code}: revise all topics", left, "revise",
                        "Skim your notes, formulas and definitions. Sleep early.")
                c.given += share
                if from_routine:
                    add(c, f"Check your {code} seat and admit card", 5, "check", link="/student/exams")
        elif capacity:
            active = [c for c in courses.values() if c.exam.day > d]
            for _ in range(capacity // block):
                if not active:
                    break
                pick = max(active, key=lambda c: (max(c.need - c.given, 0) / max((c.exam.day - d).days, 1),
                                                  -(c.exam.day - d).days))
                kind, topic, revision = pick.next_item()
                code = pick.exam.course_code
                if kind == "practice":
                    add(pick, f"Practice quiz: {topic}" if topic else f"{code}: mixed practice quiz", block, "practice",
                        "Answer 10 questions and read the explanations for the ones you miss.", topic, "/student/quiz")
                else:
                    weak_note = "A weak topic in your quizzes. " if topic in pick.weak else ""
                    add(pick, f"{code}: {'revise ' if revision else ''}{topic}", block, "study",
                        weak_note + "Read your notes, then answer 2–3 past questions on it.", topic,
                        "/student/questions")
                pick.given += block
            # Merge back-to-back blocks of the same task (e.g. two hours of the same topic).
            merged: list[PlanTask] = []
            for t in tasks:
                if merged and merged[-1].title == t.title and t.kind in ("study", "practice"):
                    merged[-1].minutes += t.minutes
                else:
                    merged.append(t)
            tasks = [t.model_copy(update={"id": f"{d:%Y%m%d}-{i + 1}"}) for i, t in enumerate(merged)]
        days.append(PlanDay(date=d, rest=rest, exams=[c.exam.course_code for c in today_exams], tasks=tasks))
        d += timedelta(days=1)

    warnings = []
    for c in courses.values():
        if c.given < c.need * 0.5:
            warnings.append(f"Only about {_fmt_minutes(c.given)} for {c.exam.course_code} before its exam "
                            f"(about {_fmt_minutes(c.need)} is a good target). Add hours a day or start earlier.")
    if not rest_days and len(days) > 6:
        warnings.append("No rest days. Taking one day a week off usually helps you keep going.")
    return days, warnings


# --- API --------------------------------------------------------------------------------------------------------

def _latest(db: Session, student: User) -> StudyPlan | None:
    return db.scalar(select(StudyPlan).where(StudyPlan.student_id == student.id)
                     .order_by(StudyPlan.created_at.desc(), StudyPlan.id.desc()).limit(1))


def plan_out(db: Session, row: StudyPlan, live: list[PlanExam] | None = None) -> StudyPlanOut:
    data = dict(row.plan or {})
    days = [PlanDay.model_validate(x) for x in data.get("days", [])]
    exams = [PlanExam.model_validate(x) for x in data.get("exams", [])]
    tasks = [t for d in days for t in d.tasks if t.kind != "exam"]
    stale = False
    if data.get("source") == "routine" and live is not None:
        today = date.today()
        stale = ({(e.course_id, e.day) for e in exams if e.day >= today}
                 != {(e.course_id, e.day) for e in live if e.day >= today})
    return StudyPlanOut(id=row.id, created_at=row.created_at, source=data.get("source", "custom"),
                        exam_schedule_id=row.exam_schedule_id, title=data.get("title", "Study plan"),
                        hours_per_day=data.get("hours_per_day", 3), rest_days=data.get("rest_days", []), exams=exams,
                        days=days, warnings=data.get("warnings", []), total_tasks=len(tasks),
                        done_tasks=sum(t.done for t in tasks), stale=stale)


def overview(db: Session, student: User) -> PlannerOut:
    today = date.today()
    schedule = _schedule(db)
    upcoming = [e for e in routine_exams(db, student, schedule) if e.day >= today]
    weak = _weak(db, student)
    row = _latest(db, student)
    return PlannerOut(
        today=today, plan=plan_out(db, row, upcoming if schedule else None) if row else None,
        schedule_id=schedule.id if schedule and upcoming else None,
        schedule_title=schedule.title if schedule and upcoming else None, upcoming=upcoming,
        courses=[PlannerCourse(course_id=c.id, course_code=c.code, course_title=c.title, weak_topics=weak.get(c.id, []))
                 for c in _courses(db, student)])


def generate(db: Session, student: User, data: PlannerIn) -> StudyPlan:
    today = date.today()
    start = max(today, data.start_date or today)
    courses = {c.id: c for c in _courses(db, student)}
    schedule = None
    if data.exams is None:
        schedule = _schedule(db)
        exams = [e for e in routine_exams(db, student, schedule) if e.day >= start]
        if not exams:
            raise ServiceError("There's no published exam routine with exams ahead for you. "
                               "Add your exam dates to build a plan.")
        source, title = "routine", f"Plan for {schedule.title}"
    else:
        if not data.exams:
            raise ServiceError("Add at least one exam date.")
        exams = []
        for x in data.exams:
            c = courses.get(x.course_id)
            if c is None:
                raise ServiceError("You can plan only for courses you're enrolled in this semester.")
            if x.day < start:
                raise ServiceError(f"The {c.code} exam date is before the plan starts.")
            exams.append(PlanExam(course_id=c.id, course_code=c.code, course_title=c.title, day=x.day, start=x.start))
        source, title = "custom", "Plan for my exam dates"
    if (max(e.day for e in exams) - start).days > MAX_DAYS:
        raise ServiceError(f"Plans can cover up to {MAX_DAYS} days. Start closer to your exams.")
    ids = {e.course_id for e in exams}
    credit_of = dict(db.execute(select(Course.id, Course.credit).where(Course.id.in_(ids))).all())
    days, warnings = build(exams, _weak(db, student), _bank_topics(db, ids), _has_past_papers(db, ids),
                           credits=credit_of, hours_per_day=data.hours_per_day, rest_days=data.rest_days, start=start,
                           from_routine=source == "routine")
    for old in db.scalars(select(StudyPlan).where(StudyPlan.student_id == student.id)).all():
        db.delete(old)
    row = StudyPlan(student_id=student.id, exam_schedule_id=schedule.id if schedule else None, plan={
        "source": source, "title": title, "hours_per_day": data.hours_per_day, "rest_days": data.rest_days,
        "start": start.isoformat(), "generated_at": utcnow().isoformat(timespec="seconds"),
        "exams": [e.model_dump(mode="json") for e in exams],
        "days": [d.model_dump(mode="json") for d in days],
        "warnings": warnings,
    })
    db.add(row)
    db.flush()
    return row


def mine(db: Session, student: User) -> StudyPlan:
    row = _latest(db, student)
    if row is None:
        raise NotFound("You don't have a study plan yet.")
    return row


def set_done(db: Session, student: User, task_id: str, done: bool) -> StudyPlan:
    row = mine(db, student)
    plan = dict(row.plan)
    days = [dict(d) for d in plan.get("days", [])]
    found = False
    for d in days:
        tasks = [dict(t) for t in d.get("tasks", [])]
        for t in tasks:
            if t.get("id") == task_id:
                t["done"], found = done, True
        d["tasks"] = tasks
    if not found:
        raise NotFound("Task not found in your plan.")
    plan["days"] = days
    row.plan = plan  # reassign so the JSON column is saved
    db.flush()
    return row


def today_summary(db: Session, student: User) -> tuple[int, int, int, str | None] | None:
    """(tasks, done, minutes, next exam) for today's part of the plan, or None."""
    row = _latest(db, student)
    if row is None:
        return None
    out = plan_out(db, row)
    today = date.today()
    day = next((d for d in out.days if d.date == today), None)
    upcoming = [e for e in out.exams if e.day >= today]
    nxt = f"{upcoming[0].course_code} on {upcoming[0].day:%a %d %b}" if upcoming else None
    if day is None and not upcoming:
        return None
    tasks = [t for t in (day.tasks if day else []) if t.kind != "exam"]
    return len(tasks), sum(t.done for t in tasks), sum(t.minutes for t in tasks), nxt
