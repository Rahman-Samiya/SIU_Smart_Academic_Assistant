"""Problem description for the class routine solver, and how to load it from the database.

Everything inside the solver works with *slot indexes* (0..n-1, in time order) and
weekday numbers (Python weekday(): 0 = Monday ... 4 = Friday ... 6 = Sunday).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    Course, CourseOffering, Enrollment, Room, Section, SystemSetting, TeacherAvailability, TeacherProfile, TimeSlot,
)
from app.models.enums import AvailabilityStatus, CourseType, RoomType

# Bangladesh academic week starts on Saturday.
WEEK_ORDER = [5, 6, 0, 1, 2, 3, 4]
DAY_NAMES = {0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday", 4: "Friday", 5: "Saturday", 6: "Sunday"}
DAY_SHORT = {k: v[:3] for k, v in DAY_NAMES.items()}

# Slots whose gap is at most this many minutes count as continuous (a lab may span them).
CONTINUOUS_GAP_MINUTES = 15
# Classes per day above which a section's day counts as overloaded.
COMFORTABLE_DAILY_LOAD = 4


@dataclass(frozen=True)
class Slot:
    id: int
    index: int
    label: str
    start: time
    end: time

    @property
    def text(self) -> str:
        return f"{self.start:%H:%M}–{self.end:%H:%M}"


@dataclass(frozen=True)
class RoomInfo:
    id: int
    code: str
    capacity: int
    room_type: str  # classroom | lab | hall
    department_id: int | None


@dataclass(frozen=True)
class OfferingInfo:
    id: int
    course_code: str
    course_title: str
    course_type: str  # theory | lab
    department_id: int
    section_id: int
    section_label: str
    teacher_id: int | None
    teacher_name: str | None
    students: int
    sessions: int  # meetings per week
    span: int  # slots per meeting (1 theory, 2-3 lab)


@dataclass(frozen=True)
class Assignment:
    """One weekly meeting of an offering."""
    offering_id: int
    day: int
    start: int  # slot index
    span: int
    room_id: int
    locked: bool = False
    entry_id: int | None = None  # set when it comes from the database

    def cells(self) -> range:
        return range(self.start, self.start + self.span)


@dataclass
class ClassProblem:
    semester_id: int
    days: list[int]
    slots: list[Slot]
    rooms: list[RoomInfo]
    offerings: list[OfferingInfo]
    unavailable: dict[int, set[tuple[int, int]]] = field(default_factory=dict)  # teacher -> {(day, slot)}
    preferred: dict[int, set[tuple[int, int]]] = field(default_factory=dict)
    # Fixed meetings (locked entries) and hints, keyed by offering id, in session order.
    fixed: dict[int, list[Assignment]] = field(default_factory=dict)
    hints: dict[int, list[Assignment]] = field(default_factory=dict)

    # -- derived helpers ---------------------------------------------------------------------
    @property
    def offering_by_id(self) -> dict[int, OfferingInfo]:
        return {o.id: o for o in self.offerings}

    @property
    def room_by_id(self) -> dict[int, RoomInfo]:
        return {r.id: r for r in self.rooms}

    def continuous(self, a: int, b: int) -> bool:
        """Is slot b directly after slot a (no long break in between)?"""
        sa, sb = self.slots[a], self.slots[b]
        gap = (datetime.combine(datetime.min, sb.start) - datetime.combine(datetime.min, sa.end)).total_seconds() / 60
        return 0 <= gap <= CONTINUOUS_GAP_MINUTES

    def valid_starts(self, span: int) -> list[int]:
        """Slot indexes where a meeting of `span` slots fits without crossing a break."""
        out = []
        for t in range(len(self.slots) - span + 1):
            if all(self.continuous(t + i, t + i + 1) for i in range(span - 1)):
                out.append(t)
        return out

    def suitable_rooms(self, o: OfferingInfo) -> list[RoomInfo]:
        if o.course_type == CourseType.LAB.value:
            return [r for r in self.rooms if r.room_type == RoomType.LAB.value and r.capacity >= o.students
                    and r.department_id in (None, o.department_id)]
        return [r for r in self.rooms if r.room_type in (RoomType.CLASSROOM.value, RoomType.HALL.value)
                and r.capacity >= o.students]


def weekly_off_days(db: Session) -> list[int]:
    value = db.scalar(select(SystemSetting.setting_value).where(SystemSetting.setting_key == "weekly_off_days"))
    return [int(d) for d in value] if isinstance(value, list) else [4]


def working_days(db: Session) -> list[int]:
    off = set(weekly_off_days(db))
    return [d for d in WEEK_ORDER if d not in off]


def load_slots(db: Session) -> list[Slot]:
    rows = db.scalars(select(TimeSlot).order_by(TimeSlot.sort_order)).all()
    return [Slot(id=s.id, index=i, label=s.label, start=s.start_time, end=s.end_time) for i, s in enumerate(rows)]


def load_problem(db: Session, semester_id: int, *, include_unassigned: bool = True) -> ClassProblem:
    slots = load_slots(db)
    slot_index = {s.id: s.index for s in slots}

    rooms = [RoomInfo(r.id, r.code, r.capacity, r.room_type.value, r.department_id)
             for r in db.scalars(select(Room).where(Room.is_active.is_(True)).order_by(Room.code)).all()]

    counts = dict(db.execute(select(Enrollment.offering_id, func.count()).group_by(Enrollment.offering_id)).all())
    rows = db.scalars(
        select(CourseOffering).where(CourseOffering.semester_id == semester_id)
        .options(joinedload(CourseOffering.course), joinedload(CourseOffering.section).joinedload(Section.batch),
                 joinedload(CourseOffering.teacher).joinedload(TeacherProfile.user))
        .order_by(CourseOffering.id)
    ).unique().all()
    offerings = []
    for o in rows:
        c: Course = o.course
        if o.teacher_id is None and not include_unassigned:
            continue
        lab = c.course_type == CourseType.LAB
        offerings.append(OfferingInfo(
            id=o.id, course_code=c.code, course_title=c.title, course_type=c.course_type.value,
            department_id=c.department_id, section_id=o.section_id, section_label=o.section.label,
            teacher_id=o.teacher_id, teacher_name=o.teacher.user.full_name if o.teacher else None,
            students=counts.get(o.id, o.expected_students or 0), sessions=c.weekly_classes,
            span=c.lab_slot_span if lab else 1,
        ))

    unavailable: dict[int, set] = defaultdict(set)
    preferred: dict[int, set] = defaultdict(set)
    for a in db.scalars(select(TeacherAvailability).where(TeacherAvailability.semester_id == semester_id)).all():
        cell = (a.day_of_week, slot_index.get(a.time_slot_id, -1))
        if a.status == AvailabilityStatus.UNAVAILABLE:
            unavailable[a.teacher_id].add(cell)
        elif a.status == AvailabilityStatus.PREFERRED:
            preferred[a.teacher_id].add(cell)

    return ClassProblem(semester_id=semester_id, days=working_days(db), slots=slots, rooms=rooms,
                        offerings=offerings, unavailable=dict(unavailable), preferred=dict(preferred))
