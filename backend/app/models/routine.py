"""Class routine: rooms, time slots, teacher availability, generated routines.

Day-of-week convention everywhere: Python weekday(), 0 = Monday ... 6 = Sunday.
"""
from datetime import date, datetime, time

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, SmallInteger, String, Text, Time, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BigId, Base, CreatedAtMixin, IdMixin, TimestampMixin, TinyInt, enum_col, table_args
from app.models.enums import AvailabilityStatus, DayOffKind, ExceptionKind, PlanStatus, ReviewStatus, RoomType


class Room(IdMixin, TimestampMixin, Base):
    __tablename__ = "rooms"

    code: Mapped[str] = mapped_column(String(20), unique=True)  # 402, CSE-LAB-1
    building: Mapped[str] = mapped_column(String(60))
    floor: Mapped[int] = mapped_column(TinyInt, default=0)
    capacity: Mapped[int] = mapped_column(SmallInteger)  # class seating
    exam_capacity: Mapped[int] = mapped_column(SmallInteger, default=0)  # spaced exam seating
    room_type: Mapped[RoomType] = mapped_column(enum_col(RoomType), default=RoomType.CLASSROOM)
    # Labs belong to a department; NULL = shared room.
    department_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("departments.id", ondelete="SET NULL"), index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class TimeSlot(IdMixin, Base):
    __tablename__ = "time_slots"

    label: Mapped[str] = mapped_column(String(30))
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    sort_order: Mapped[int] = mapped_column(TinyInt, unique=True)


class TeacherAvailability(IdMixin, TimestampMixin, Base):
    __tablename__ = "teacher_availability"
    __table_args__ = table_args(
        UniqueConstraint("teacher_id", "semester_id", "day_of_week", "time_slot_id", name="uq_availability_cell"),
    )

    teacher_id: Mapped[int] = mapped_column(BigId, ForeignKey("teacher_profiles.user_id", ondelete="CASCADE"))
    semester_id: Mapped[int] = mapped_column(BigId, ForeignKey("semesters.id", ondelete="CASCADE"), index=True)
    day_of_week: Mapped[int] = mapped_column(TinyInt)
    time_slot_id: Mapped[int] = mapped_column(BigId, ForeignKey("time_slots.id", ondelete="CASCADE"), index=True)
    status: Mapped[AvailabilityStatus] = mapped_column(enum_col(AvailabilityStatus))


class Routine(IdMixin, TimestampMixin, Base):
    __tablename__ = "routines"
    __table_args__ = table_args(Index("ix_routines_semester_status", "semester_id", "status"))

    semester_id: Mapped[int] = mapped_column(BigId, ForeignKey("semesters.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    variant: Mapped[str] = mapped_column(String(1), default="A")  # A / B / C alternatives
    status: Mapped[PlanStatus] = mapped_column(enum_col(PlanStatus), default=PlanStatus.DRAFT)
    score: Mapped[int | None] = mapped_column(Integer)
    solver_stats: Mapped[dict | None] = mapped_column(JSON)
    generated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)

    entries: Mapped[list["RoutineEntry"]] = relationship(back_populates="routine", cascade="all, delete-orphan")


class RoutineEntry(IdMixin, Base):
    __tablename__ = "routine_entries"
    __table_args__ = table_args(
        Index("ix_routine_entries_day_slot", "routine_id", "day_of_week", "start_slot_id"),
        Index("ix_routine_entries_room", "routine_id", "room_id"),
    )

    routine_id: Mapped[int] = mapped_column(BigId, ForeignKey("routines.id", ondelete="CASCADE"))
    offering_id: Mapped[int] = mapped_column(BigId, ForeignKey("course_offerings.id", ondelete="CASCADE"), index=True)
    room_id: Mapped[int] = mapped_column(BigId, ForeignKey("rooms.id", ondelete="RESTRICT"), index=True)
    day_of_week: Mapped[int] = mapped_column(TinyInt)
    start_slot_id: Mapped[int] = mapped_column(BigId, ForeignKey("time_slots.id", ondelete="RESTRICT"), index=True)
    slot_span: Mapped[int] = mapped_column(TinyInt, default=1)  # 2-3 for labs
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False)  # pinned by manual edit

    routine: Mapped[Routine] = relationship(back_populates="entries")


class RoutineException(IdMixin, CreatedAtMixin, Base):
    """A one-off cancel / reschedule of a published class on a specific date."""
    __tablename__ = "routine_exceptions"

    routine_entry_id: Mapped[int] = mapped_column(BigId, ForeignKey("routine_entries.id", ondelete="CASCADE"), index=True)
    class_date: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[ExceptionKind] = mapped_column(enum_col(ExceptionKind))
    new_date: Mapped[date | None] = mapped_column(Date)
    new_slot_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("time_slots.id", ondelete="SET NULL"), index=True)
    new_room_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("rooms.id", ondelete="SET NULL"), index=True)
    reason: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)


class RoutineChangeRequest(IdMixin, TimestampMixin, Base):
    __tablename__ = "routine_change_requests"

    teacher_id: Mapped[int] = mapped_column(BigId, ForeignKey("teacher_profiles.user_id", ondelete="CASCADE"), index=True)
    routine_entry_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("routine_entries.id", ondelete="SET NULL"), index=True
    )
    requested_day: Mapped[int | None] = mapped_column(TinyInt)
    requested_slot_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("time_slots.id", ondelete="SET NULL"), index=True
    )
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[ReviewStatus] = mapped_column(enum_col(ReviewStatus), default=ReviewStatus.PENDING, index=True)
    reviewed_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    review_note: Mapped[str | None] = mapped_column(String(255))


class CalendarDayOff(IdMixin, CreatedAtMixin, Base):
    """Holidays used by both the class and the exam routine makers."""
    __tablename__ = "calendar_days_off"

    semester_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("semesters.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date, unique=True)
    title: Mapped[str] = mapped_column(String(150))
    kind: Mapped[DayOffKind] = mapped_column(enum_col(DayOffKind), default=DayOffKind.HOLIDAY)
