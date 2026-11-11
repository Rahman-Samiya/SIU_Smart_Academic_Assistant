"""Class routine request/response models."""
from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import AvailabilityStatus, ExceptionKind, PlanStatus, ReviewStatus


class SlotOut(BaseModel):
    id: int
    index: int
    label: str
    start: time
    end: time
    break_after: bool  # a break (e.g. lunch) follows this slot


class DayOut(BaseModel):
    day: int
    name: str
    working: bool


class IssueOut(BaseModel):
    kind: str
    severity: str
    message: str
    entry_ids: list[int] = []
    offering_ids: list[int] = []


class RoutineSetup(BaseModel):
    semester_id: int | None
    semester: str | None
    days: list[DayOut]
    slots: list[SlotOut]
    offerings: int
    unassigned: int
    meetings: int  # weekly class meetings to place
    rooms: dict[str, int]  # classroom / lab / hall counts
    issues: list[IssueOut]


class WorkingDaysIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    working_days: list[int] = Field(min_length=1, max_length=7)

    @model_validator(mode="after")
    def _range(self) -> "WorkingDaysIn":
        if any(d < 0 or d > 6 for d in self.working_days):
            raise ValueError("days are 0 (Monday) to 6 (Sunday)")
        return self


class SlotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=30)
    start: time
    end: time

    @model_validator(mode="after")
    def _order(self) -> "SlotIn":
        if self.end <= self.start:
            raise ValueError("a slot must end after it starts")
        return self


class SlotsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slots: list[SlotIn] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _no_overlap(self) -> "SlotsIn":
        ordered = sorted(self.slots, key=lambda s: s.start)
        for a, b in zip(ordered, ordered[1:]):
            if b.start < a.end:
                raise ValueError(f"slots {a.label} and {b.label} overlap")
        self.slots = ordered
        return self


class GenerateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    semester_id: int | None = None
    alternatives: int = Field(default=3, ge=1, le=3)
    time_limit: int = Field(default=15, ge=3, le=120, description="Seconds per alternative")


class RoutineSummary(BaseModel):
    id: int
    semester_id: int
    name: str
    variant: str
    status: PlanStatus
    score: int | None
    stats: dict
    errors: int
    warnings: int
    generated_by: str | None
    created_at: datetime
    published_at: datetime | None


class EntryOut(BaseModel):
    id: int
    offering_id: int
    course_code: str
    course_title: str
    course_type: str
    section_id: int
    section_label: str
    teacher_id: int | None
    teacher_name: str | None
    room_id: int
    room_code: str
    day: int
    start_slot_id: int
    start_index: int
    span: int
    students: int
    is_locked: bool


class RoomBrief(BaseModel):
    id: int
    code: str
    room_type: str
    capacity: int


class RoutineDetail(BaseModel):
    routine: RoutineSummary
    days: list[DayOut]
    slots: list[SlotOut]
    rooms: list[RoomBrief]
    entries: list[EntryOut]
    issues: list[IssueOut]


class EntryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: int | None = Field(default=None, ge=0, le=6)
    start_slot_id: int | None = None
    room_id: int | None = None
    is_locked: bool | None = None


class RenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=100)


class RepairIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time_limit: int = Field(default=10, ge=3, le=60)


# --- Availability -------------------------------------------------------------------------------

class AvailabilityCell(BaseModel):
    day: int = Field(ge=0, le=6)
    slot_id: int
    status: AvailabilityStatus


class AvailabilityOut(BaseModel):
    semester: str | None
    days: list[DayOut]
    slots: list[SlotOut]
    cells: list[AvailabilityCell]  # only preferred/unavailable cells; everything else is available


class AvailabilityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cells: list[AvailabilityCell] = Field(max_length=100)


class AvailabilitySaved(BaseModel):
    saved: int
    clashes: list[IssueOut]
    repaired_routine_id: int | None
    message: str


# --- Personal routine, exceptions -------------------------------------------------------------------

class ExceptionOut(BaseModel):
    id: int
    entry_id: int
    course_code: str
    section_label: str
    class_date: date
    kind: ExceptionKind
    new_date: date | None
    new_slot_id: int | None
    new_room_code: str | None
    reason: str | None


class MyRoutine(BaseModel):
    semester: str | None
    routine_id: int | None
    routine_name: str | None
    published_at: datetime | None
    days: list[DayOut]
    slots: list[SlotOut]
    entries: list[EntryOut]
    exceptions: list[ExceptionOut]  # upcoming cancellations / reschedules
    today: date


class ExceptionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_date: date
    kind: ExceptionKind
    new_date: date | None = None
    new_slot_id: int | None = None
    new_room_id: int | None = None
    reason: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _reschedule_fields(self) -> "ExceptionIn":
        if self.kind == ExceptionKind.RESCHEDULE and not (self.new_date and self.new_slot_id and self.new_room_id):
            raise ValueError("a reschedule needs the new date, slot and room")
        return self


class RescheduleOption(BaseModel):
    slot_id: int
    slot_text: str
    rooms: list[RoomBrief]


# --- Change requests ----------------------------------------------------------------------------

class ChangeRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    routine_entry_id: int
    requested_day: int | None = Field(default=None, ge=0, le=6)
    requested_slot_id: int | None = None
    reason: str = Field(min_length=5, max_length=1000)


class ChangeRequestOut(BaseModel):
    id: int
    teacher_id: int
    teacher_name: str
    routine_entry_id: int | None
    class_text: str | None  # "CSE-301 · CSE-52 A · Sunday 10:00–10:50"
    requested_text: str | None
    reason: str
    status: ReviewStatus
    review_note: str | None
    created_at: datetime


class ChangeRequestReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["approved", "rejected"]
    review_note: str | None = Field(default=None, max_length=255)


# --- Notifications --------------------------------------------------------------------------------

class NotificationOut(BaseModel):
    id: int
    kind: str
    title: str
    body: str | None
    link: str | None
    is_read: bool
    created_at: datetime


class NotificationList(BaseModel):
    unread: int
    items: list[NotificationOut]


class MarkReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int] | None = None  # None = all
