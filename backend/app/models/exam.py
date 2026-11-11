"""Exam routine: schedules, slots, entries, room allocation, seats, duties, admit cards.

Unique keys make the database itself reject a double-booked seat, a student
seated twice for one exam, and a teacher with two duties in one exam slot.
"""
from datetime import date, datetime, time

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, SmallInteger, String, Time, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BigId, Base, CreatedAtMixin, IdMixin, TimestampMixin, TinyInt, enum_col, table_args
from app.models.enums import DutyRole, ExamType, PlanStatus, ReviewStatus, SeatStrategy


class ExamSchedule(IdMixin, TimestampMixin, Base):
    __tablename__ = "exam_schedules"
    __table_args__ = table_args(CheckConstraint("end_date >= start_date", name="date_order"))

    semester_id: Mapped[int] = mapped_column(BigId, ForeignKey("semesters.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    exam_type: Mapped[ExamType] = mapped_column(enum_col(ExamType))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    weekly_off_days: Mapped[list[int] | None] = mapped_column(JSON)  # weekday numbers, 4 = Friday
    min_gap_days: Mapped[int] = mapped_column(TinyInt, default=1)
    max_exams_per_day: Mapped[int] = mapped_column(TinyInt, default=1)
    allow_shared_rooms: Mapped[bool] = mapped_column(Boolean, default=True)
    seat_strategy: Mapped[SeatStrategy] = mapped_column(enum_col(SeatStrategy), default=SeatStrategy.ROLL)
    variant: Mapped[str] = mapped_column(String(1), default="A")
    status: Mapped[PlanStatus] = mapped_column(enum_col(PlanStatus), default=PlanStatus.DRAFT, index=True)
    score: Mapped[int | None] = mapped_column(Integer)
    stats: Mapped[dict | None] = mapped_column(JSON)  # gap stats, clash count, room usage
    generated_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)

    slots: Mapped[list["ExamSlot"]] = relationship(back_populates="schedule", cascade="all, delete-orphan")
    entries: Mapped[list["ExamEntry"]] = relationship(back_populates="schedule", cascade="all, delete-orphan")


class ExamScheduleDepartment(Base):
    __tablename__ = "exam_schedule_departments"

    schedule_id: Mapped[int] = mapped_column(BigId, ForeignKey("exam_schedules.id", ondelete="CASCADE"), primary_key=True)
    department_id: Mapped[int] = mapped_column(BigId, ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True)


class ExamSlot(IdMixin, Base):
    __tablename__ = "exam_slots"
    __table_args__ = table_args(UniqueConstraint("schedule_id", "exam_date", "start_time", name="uq_exam_slot_time"))

    schedule_id: Mapped[int] = mapped_column(BigId, ForeignKey("exam_schedules.id", ondelete="CASCADE"))
    exam_date: Mapped[date] = mapped_column(Date, index=True)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)

    schedule: Mapped[ExamSchedule] = relationship(back_populates="slots")


class ExamEntry(IdMixin, Base):
    """One course's exam inside a schedule. exam_slot_id is NULL until solved."""
    __tablename__ = "exam_entries"
    __table_args__ = table_args(UniqueConstraint("schedule_id", "course_id", name="uq_exam_entry_course"))

    schedule_id: Mapped[int] = mapped_column(BigId, ForeignKey("exam_schedules.id", ondelete="CASCADE"))
    course_id: Mapped[int] = mapped_column(BigId, ForeignKey("courses.id", ondelete="RESTRICT"), index=True)
    exam_slot_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("exam_slots.id", ondelete="SET NULL"), index=True)
    duration_min: Mapped[int] = mapped_column(SmallInteger, default=120)
    student_count: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_core: Mapped[bool] = mapped_column(Boolean, default=False)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False)

    schedule: Mapped[ExamSchedule] = relationship(back_populates="entries")
    rooms: Mapped[list["ExamRoom"]] = relationship(back_populates="entry", cascade="all, delete-orphan")


class ExamRoom(IdMixin, Base):
    """Room allocation: a course split across rooms has one row per room."""
    __tablename__ = "exam_rooms"
    __table_args__ = table_args(UniqueConstraint("exam_entry_id", "room_id", name="uq_exam_room_entry_room"))

    exam_entry_id: Mapped[int] = mapped_column(BigId, ForeignKey("exam_entries.id", ondelete="CASCADE"))
    room_id: Mapped[int] = mapped_column(BigId, ForeignKey("rooms.id", ondelete="RESTRICT"), index=True)
    allocated_seats: Mapped[int] = mapped_column(SmallInteger)

    entry: Mapped[ExamEntry] = relationship(back_populates="rooms")


class SeatPlan(IdMixin, Base):
    __tablename__ = "seat_plans"
    __table_args__ = table_args(
        UniqueConstraint("exam_room_id", "seat_no", name="uq_seat_room_seat"),
        UniqueConstraint("exam_entry_id", "student_id", name="uq_seat_entry_student"),
    )

    exam_room_id: Mapped[int] = mapped_column(BigId, ForeignKey("exam_rooms.id", ondelete="CASCADE"))
    exam_entry_id: Mapped[int] = mapped_column(BigId, ForeignKey("exam_entries.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(BigId, ForeignKey("student_profiles.user_id", ondelete="CASCADE"), index=True)
    seat_no: Mapped[str] = mapped_column(String(10))  # e.g. B-17
    row_no: Mapped[int] = mapped_column(TinyInt)
    col_no: Mapped[int] = mapped_column(TinyInt)


class InvigilatorDuty(IdMixin, Base):
    __tablename__ = "invigilator_duties"
    __table_args__ = table_args(UniqueConstraint("exam_slot_id", "teacher_id", name="uq_duty_slot_teacher"))

    exam_slot_id: Mapped[int] = mapped_column(BigId, ForeignKey("exam_slots.id", ondelete="CASCADE"))
    room_id: Mapped[int] = mapped_column(BigId, ForeignKey("rooms.id", ondelete="RESTRICT"), index=True)
    teacher_id: Mapped[int] = mapped_column(BigId, ForeignKey("teacher_profiles.user_id", ondelete="CASCADE"), index=True)
    duty_role: Mapped[DutyRole] = mapped_column(enum_col(DutyRole), default=DutyRole.ASSISTANT)


class TeacherUnavailableDate(IdMixin, TimestampMixin, Base):
    __tablename__ = "teacher_unavailable_dates"
    __table_args__ = table_args(UniqueConstraint("teacher_id", "day", name="uq_unavailable_teacher_day"))

    teacher_id: Mapped[int] = mapped_column(BigId, ForeignKey("teacher_profiles.user_id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date, index=True)
    reason: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[ReviewStatus] = mapped_column(enum_col(ReviewStatus), default=ReviewStatus.PENDING)
    reviewed_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)


class AdmitCard(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "admit_cards"
    __table_args__ = table_args(UniqueConstraint("schedule_id", "student_id", name="uq_admit_schedule_student"))

    schedule_id: Mapped[int] = mapped_column(BigId, ForeignKey("exam_schedules.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(BigId, ForeignKey("student_profiles.user_id", ondelete="CASCADE"), index=True)
    serial_no: Mapped[str] = mapped_column(String(40), unique=True)
    file_path: Mapped[str | None] = mapped_column(String(255))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime)
