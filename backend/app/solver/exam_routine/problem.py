"""Problem description for the exam routine solver, and how to load it from the database.

An exam is held once per *course* (all sections sit the same paper at the same time).
Students are grouped by the exact set of exams they sit ("groups"): every student in a
group has the same constraints, so the model works with a handful of groups instead of
hundreds of students. Retake students form their own groups, which is how a CSE-52
student retaking CSE-201 (a CSE-54 course) is kept clash-free.

Gaps are counted in calendar days: with min_gap_days = 1 there must be at least one
whole day without an exam between two of a student's exam days (a Friday counts).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Batch, CalendarDayOff, Course, CourseOffering, Enrollment, Room, Section, StudentProfile, TeacherProfile,
    TeacherUnavailableDate, User,
)
from app.models.enums import CourseType, ReviewStatus, RoomType

# Seated students one invigilator can watch; a room needs ceil(seated / this) invigilators.
STUDENTS_PER_INVIGILATOR = 40
# Most duties one teacher can get on one day.
MAX_DUTIES_PER_DAY = 2
# Smallest piece of a course placed in a room when it's split across rooms.
MIN_SPLIT = 5

RANK = {"Professor": 4, "Associate Professor": 3, "Assistant Professor": 2, "Lecturer": 1}


@dataclass(frozen=True)
class ExamSlotInfo:
    index: int
    day: date
    start: time
    end: time
    id: int | None = None  # exam_slots.id once saved

    @property
    def text(self) -> str:
        return f"{self.day:%a %d %b} {self.start:%H:%M}–{self.end:%H:%M}"


@dataclass(frozen=True)
class ExamCourse:
    id: int  # course id
    code: str
    title: str
    department_id: int
    batches: tuple[str, ...]  # batch codes whose sections take it, e.g. ("CSE-52",)
    students: frozenset[int]  # student user ids
    is_core: bool
    teacher_ids: frozenset[int] = frozenset()

    @property
    def count(self) -> int:
        return len(self.students)


@dataclass(frozen=True)
class ExamRoomInfo:
    id: int
    code: str
    building: str
    floor: int
    seats: int  # spaced exam seating
    room_type: str


@dataclass(frozen=True)
class TeacherInfo:
    id: int
    name: str
    department_id: int
    rank: int  # 4 = Professor ... 1 = Lecturer


@dataclass(frozen=True)
class Group:
    """Students who sit exactly the same set of exams."""
    courses: frozenset[int]
    size: int
    label: str


@dataclass
class ExamProblem:
    courses: list[ExamCourse]
    slots: list[ExamSlotInfo]
    rooms: list[ExamRoomInfo]
    teachers: list[TeacherInfo] = field(default_factory=list)
    min_gap_days: int = 1
    max_per_day: int = 1
    allow_shared_rooms: bool = True
    # teacher id -> dates they can't invigilate (approved requests)
    unavailable: dict[int, set[date]] = field(default_factory=dict)
    # student id -> label used in messages / groups ("CSE-52")
    student_batch: dict[int, str] = field(default_factory=dict)
    # Repair: course id -> slot index that must be kept; hints: course id -> preferred slot index.
    fixed: dict[int, int] = field(default_factory=dict)
    hints: dict[int, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.course_by_id = {c.id: c for c in self.courses}
        self.room_by_id = {r.id: r for r in self.rooms}
        self.teacher_by_id = {t.id: t for t in self.teachers}
        self.days: list[date] = sorted({s.day for s in self.slots})
        self.slots_on: dict[date, list[int]] = defaultdict(list)
        for s in self.slots:
            self.slots_on[s.day].append(s.index)
        self.groups = self._groups()
        self.shared = self._shared()

    # --- Derived data ---------------------------------------------------------------------------

    def _groups(self) -> list[Group]:
        by_student: dict[int, set[int]] = defaultdict(set)
        for c in self.courses:
            for sid in c.students:
                by_student[sid].add(c.id)
        sizes: Counter[frozenset[int]] = Counter()
        batches: dict[frozenset[int], Counter[str]] = defaultdict(Counter)
        for sid, cs in by_student.items():
            key = frozenset(cs)
            sizes[key] += 1
            batches[key][self.student_batch.get(sid, "")] += 1
        out = []
        for key, n in sizes.items():
            batch = batches[key].most_common(1)[0][0]
            extra = sorted(self.course_by_id[c].code for c in key if batch not in self.course_by_id[c].batches)
            label = (batch or "Students") + (f" + {', '.join(extra)}" if extra else "")
            out.append(Group(courses=key, size=n, label=label))
        out.sort(key=lambda g: (-g.size, g.label))
        return out

    def _shared(self) -> dict[tuple[int, int], int]:
        """(course a, course b) with a < b -> number of students sitting both."""
        out: dict[tuple[int, int], int] = defaultdict(int)
        for g in self.groups:
            cs = sorted(g.courses)
            for i, a in enumerate(cs):
                for b in cs[i + 1:]:
                    out[(a, b)] += g.size
        return dict(out)

    # --- Helpers ----------------------------------------------------------------------------------

    @property
    def total_seats(self) -> int:
        return sum(r.seats for r in self.rooms)

    def day_of(self, slot_index: int) -> date:
        return self.slots[slot_index].day

    def neighbours(self, course_id: int) -> dict[int, int]:
        """Courses sharing students with this one -> shared count."""
        out = {}
        for (a, b), n in self.shared.items():
            if a == course_id:
                out[b] = n
            elif b == course_id:
                out[a] = n
        return out

    def free_days_between(self, d1: date, d2: date) -> int:
        return abs((d2 - d1).days) - 1

    def invigilators_needed(self, seated: int) -> int:
        return max(1, -(-seated // STUDENTS_PER_INVIGILATOR))


# --- Building slots ------------------------------------------------------------------------------------

def build_slots(start: date, end: date, times: list[tuple[time, time]], off_weekdays: set[int],
                holidays: set[date]) -> list[ExamSlotInfo]:
    out: list[ExamSlotInfo] = []
    d = start
    while d <= end:
        if d.weekday() not in off_weekdays and d not in holidays:
            for a, b in sorted(times):
                out.append(ExamSlotInfo(index=len(out), day=d, start=a, end=b))
        d += timedelta(days=1)
    return out


# --- Loading from the database ----------------------------------------------------------------------------

def exam_rooms(db: Session) -> list[ExamRoomInfo]:
    rows = db.scalars(select(Room).where(Room.is_active.is_(True), Room.exam_capacity > 0,
                                         Room.room_type != RoomType.LAB).order_by(Room.code)).all()
    return [ExamRoomInfo(r.id, r.code, r.building, r.floor, r.exam_capacity, r.room_type.value) for r in rows]


def exam_teachers(db: Session) -> list[TeacherInfo]:
    rows = db.execute(select(TeacherProfile, User).join(User, User.id == TeacherProfile.user_id)
                      .where(User.is_active.is_(True)).order_by(User.full_name)).all()
    return [TeacherInfo(tp.user_id, u.full_name, tp.department_id, RANK.get(tp.designation, 1)) for tp, u in rows]


def unavailable_dates(db: Session, start: date, end: date) -> dict[int, set[date]]:
    out: dict[int, set[date]] = defaultdict(set)
    for tid, day in db.execute(select(TeacherUnavailableDate.teacher_id, TeacherUnavailableDate.day).where(
            TeacherUnavailableDate.status == ReviewStatus.APPROVED,
            TeacherUnavailableDate.day >= start, TeacherUnavailableDate.day <= end)).all():
        out[tid].add(day)
    return dict(out)


def holidays_between(db: Session, start: date, end: date) -> dict[date, str]:
    return {d: t for d, t in db.execute(select(CalendarDayOff.day, CalendarDayOff.title)
                                        .where(CalendarDayOff.day >= start, CalendarDayOff.day <= end)).all()}


def exam_courses(db: Session, semester_id: int, *, department_ids: list[int] | None = None,
                 course_ids: list[int] | None = None, include_labs: bool = False
                 ) -> tuple[list[ExamCourse], dict[int, str]]:
    """Courses with at least one enrolled student this semester, and each student's batch."""
    stmt = (select(CourseOffering.course_id, Enrollment.student_id, Batch.code, CourseOffering.teacher_id)
            .join(Enrollment, Enrollment.offering_id == CourseOffering.id)
            .join(Section, Section.id == CourseOffering.section_id)
            .join(Batch, Batch.id == Section.batch_id)
            .join(Course, Course.id == CourseOffering.course_id)
            .where(CourseOffering.semester_id == semester_id))
    if course_ids is not None:
        stmt = stmt.where(CourseOffering.course_id.in_(course_ids))
    else:
        if department_ids:
            stmt = stmt.where(Course.department_id.in_(department_ids))
        if not include_labs:
            stmt = stmt.where(Course.course_type == CourseType.THEORY)
    students: dict[int, set[int]] = defaultdict(set)
    batches: dict[int, Counter[str]] = defaultdict(Counter)
    teachers: dict[int, set[int]] = defaultdict(set)
    for cid, sid, batch, tid in db.execute(stmt).all():
        students[cid].add(sid)
        batches[cid][batch] += 1
        if tid:
            teachers[cid].add(tid)
    if not students:
        return [], {}
    courses = db.scalars(select(Course).where(Course.id.in_(students)).order_by(Course.code)).all()
    out = [ExamCourse(id=c.id, code=c.code, title=c.title, department_id=c.department_id,
                      batches=tuple(b for b, _ in batches[c.id].most_common()), students=frozenset(students[c.id]),
                      is_core=bool(c.is_core), teacher_ids=frozenset(teachers[c.id])) for c in courses]
    all_students = set().union(*students.values())
    student_batch = {sid: code for sid, code in db.execute(
        select(StudentProfile.user_id, Batch.code).join(Section, Section.id == StudentProfile.section_id)
        .join(Batch, Batch.id == Section.batch_id).where(StudentProfile.user_id.in_(all_students))).all()}
    return out, student_batch
