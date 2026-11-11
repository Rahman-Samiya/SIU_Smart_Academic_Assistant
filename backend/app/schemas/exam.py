"""Exam routine request/response models."""
from datetime import date, datetime, time, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import DutyRole, ExamType, PlanStatus, ReviewStatus, SeatStrategy

MAX_PERIOD_DAYS = 60


class SlotTime(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: time
    end: time

    @model_validator(mode="after")
    def _order(self) -> "SlotTime":
        if self.end <= self.start:
            raise ValueError("an exam slot must end after it starts")
        return self


class ExamConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    semester_id: int | None = None
    title: str = Field(min_length=3, max_length=150)
    exam_type: ExamType
    start_date: date
    end_date: date
    department_ids: list[int] = Field(default_factory=list, max_length=50)
    slot_times: list[SlotTime] = Field(min_length=1, max_length=4)
    weekly_off_days: list[int] | None = Field(None, max_length=6)
    min_gap_days: int = Field(1, ge=0, le=3)
    max_exams_per_day: int = Field(1, ge=1, le=2)
    allow_shared_rooms: bool = True
    seat_strategy: SeatStrategy = SeatStrategy.ROLL
    include_labs: bool = False

    @model_validator(mode="after")
    def _check(self) -> "ExamConfigIn":
        if self.end_date < self.start_date:
            raise ValueError("the exam period ends before it starts")
        if (self.end_date - self.start_date) > timedelta(days=MAX_PERIOD_DAYS):
            raise ValueError(f"the exam period can be at most {MAX_PERIOD_DAYS} days")
        if self.weekly_off_days and any(d < 0 or d > 6 for d in self.weekly_off_days):
            raise ValueError("off-days are 0 (Monday) to 6 (Sunday)")
        ordered = sorted(self.slot_times, key=lambda s: s.start)
        for a, b in zip(ordered, ordered[1:]):
            if b.start < a.end:
                raise ValueError("exam slots overlap")
        self.slot_times = ordered
        return self


class ExamGenerateIn(ExamConfigIn):
    alternatives: int = Field(2, ge=1, le=3)
    time_limit: int = Field(10, ge=3, le=120)


class DepartmentChoice(BaseModel):
    id: int
    code: str
    name: str
    courses: int
    students: int


class ExamRoomBrief(BaseModel):
    id: int
    code: str
    building: str
    floor: int
    seats: int
    room_type: str


class DayOffOut(BaseModel):
    day: date
    title: str


class ExamDefaults(BaseModel):
    start_date: date
    end_date: date
    slot_times: list[SlotTime]
    weekly_off_days: list[int]
    min_gap_days: int
    max_exams_per_day: int


class ExamSetupOut(BaseModel):
    semester_id: int
    semester: str
    departments: list[DepartmentChoice]
    defaults: ExamDefaults
    rooms: list[ExamRoomBrief]
    total_seats: int
    teachers: int
    holidays: list[DayOffOut]
    pending_unavailable: int


class ExamIssueOut(BaseModel):
    kind: str
    severity: str
    message: str
    course_ids: list[int] = []
    slot_id: int | None = None


class GroupOut(BaseModel):
    label: str
    size: int
    course_ids: list[int]


class ExamCheckOut(BaseModel):
    issues: list[ExamIssueOut]
    courses: int
    students: int
    slots: int
    exam_days: int
    seats: int
    teachers: int
    groups: list[GroupOut]


class ExamSummary(BaseModel):
    id: int
    semester_id: int
    title: str
    exam_type: ExamType
    variant: str
    status: PlanStatus
    start_date: date
    end_date: date
    min_gap_days: int
    max_exams_per_day: int
    allow_shared_rooms: bool
    seat_strategy: SeatStrategy
    departments: list[str]
    score: int | None
    stats: dict
    errors: int
    warnings: int
    generated_by: str | None
    created_at: datetime
    published_at: datetime | None


class ExamSlotOut(BaseModel):
    id: int
    index: int
    day: date
    start: time
    end: time


class RoomAllocOut(BaseModel):
    room_id: int
    room_code: str
    seats: int


class ExamEntryOut(BaseModel):
    id: int
    course_id: int
    course_code: str
    course_title: str
    batches: list[str]
    department_id: int
    students: int
    is_core: bool
    is_locked: bool
    slot_id: int | None
    rooms: list[RoomAllocOut]


class DutyOut(BaseModel):
    id: int
    slot_id: int
    room_id: int
    room_code: str
    teacher_id: int
    teacher_name: str
    role: DutyRole


class TeacherLoad(BaseModel):
    id: int
    name: str
    duties: int
    unavailable: list[date]


class ClashPair(BaseModel):
    a: int
    b: int
    students: int


class ExamDetail(BaseModel):
    schedule: ExamSummary
    slots: list[ExamSlotOut]
    days_off: list[DayOffOut]
    entries: list[ExamEntryOut]
    rooms: list[ExamRoomBrief]
    duties: list[DutyOut]
    teachers: list[TeacherLoad]
    clashes: list[ClashPair]
    groups: list[GroupOut]
    issues: list[ExamIssueOut]


class ExamEntryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot_id: int | None = None
    is_locked: bool | None = None


class ExamRenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=150)


class RepairExamIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time_limit: int = Field(10, ge=3, le=60)


class DutyPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teacher_id: int


class SeatOut(BaseModel):
    row: int
    col: int
    seat_no: str
    course_code: str
    student_id: int | None = None
    student_no: str | None = None
    name: str | None = None
    mine: bool = False


class DoorListRow(BaseModel):
    course_code: str
    course_title: str
    count: int
    first: str
    last: str


class SeatMapOut(BaseModel):
    schedule_id: int
    slot: ExamSlotOut
    room: ExamRoomBrief
    rows: int
    cols: int
    seats: list[SeatOut]
    door_list: list[DoorListRow]
    invigilators: list[str]


# --- Teacher -----------------------------------------------------------------------------------------

class UnavailableIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: date
    reason: str = Field(min_length=3, max_length=255)


class UnavailableOut(BaseModel):
    id: int
    teacher_id: int
    teacher_name: str
    day: date
    reason: str | None
    status: ReviewStatus
    affected_duties: int
    created_at: datetime


class UnavailableReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["approved", "rejected"]


class UnavailableReviewed(BaseModel):
    request: UnavailableOut
    reassigned: int
    unfilled: int
    message: str


class MyDutyOut(BaseModel):
    id: int
    schedule_id: int
    schedule_title: str
    schedule_status: PlanStatus
    day: date
    start: time
    end: time
    room_code: str
    building: str
    floor: int
    role: DutyRole
    courses: list[str]
    students: int
    co_invigilators: list[str]


class TeacherExamDuties(BaseModel):
    duties: list[MyDutyOut]
    unavailable: list[UnavailableOut]
    today: date


# --- Student -----------------------------------------------------------------------------------------

class MyExamOut(BaseModel):
    entry_id: int
    slot_id: int
    room_id: int | None
    course_code: str
    course_title: str
    day: date
    start: time
    end: time
    room_code: str | None
    building: str | None
    floor: int | None
    seat_no: str | None


class MyExamSchedule(BaseModel):
    id: int
    title: str
    exam_type: ExamType
    start_date: date
    end_date: date
    published_at: datetime | None
    admit_card_serial: str | None
    exams: list[MyExamOut]


class StudentExams(BaseModel):
    schedules: list[MyExamSchedule]
    today: date


class AdmitVerifyOut(BaseModel):
    valid: bool
    serial: str
    student_name: str | None = None
    student_no: str | None = None
    section: str | None = None
    exam_title: str | None = None
    semester: str | None = None
    issued_at: datetime | None = None
    status: str | None = None
