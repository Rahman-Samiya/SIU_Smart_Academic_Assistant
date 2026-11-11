"""Attendance, course materials, notices and notifications."""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import NOW, BigId, Base, CreatedAtMixin, IdMixin, TimestampMixin, enum_col, table_args
from app.models.enums import AttendanceMethod, AttendanceStatus, NoticeTarget


class AttendanceSession(IdMixin, CreatedAtMixin, Base):
    """One class meeting. A QR session carries a short-lived token."""
    __tablename__ = "attendance_sessions"
    __table_args__ = table_args(
        UniqueConstraint("offering_id", "class_date", "time_slot_id", name="uq_attendance_session_meeting"),
    )

    offering_id: Mapped[int] = mapped_column(BigId, ForeignKey("course_offerings.id", ondelete="CASCADE"))
    class_date: Mapped[date] = mapped_column(Date, index=True)
    time_slot_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("time_slots.id", ondelete="SET NULL"), index=True)
    method: Mapped[AttendanceMethod] = mapped_column(enum_col(AttendanceMethod), default=AttendanceMethod.MANUAL)
    qr_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    qr_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    taken_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)


class Attendance(IdMixin, Base):
    __tablename__ = "attendance"
    __table_args__ = table_args(UniqueConstraint("session_id", "student_id", name="uq_attendance_session_student"))

    session_id: Mapped[int] = mapped_column(BigId, ForeignKey("attendance_sessions.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(BigId, ForeignKey("student_profiles.user_id", ondelete="CASCADE"), index=True)
    status: Mapped[AttendanceStatus] = mapped_column(enum_col(AttendanceStatus))
    # How the mark was made: "qr" (student checked in) or "manual" (teacher's checklist).
    source: Mapped[str] = mapped_column(String(10), default="manual", server_default="manual")
    marked_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)


class Material(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "materials"

    offering_id: Mapped[int] = mapped_column(BigId, ForeignKey("course_offerings.id", ondelete="CASCADE"), index=True)
    uploaded_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    file_path: Mapped[str | None] = mapped_column(String(255))  # stored name under UPLOADS_DIR/materials
    file_name: Mapped[str | None] = mapped_column(String(255))  # original name, used for downloads
    file_size: Mapped[int | None] = mapped_column(Integer)
    link: Mapped[str | None] = mapped_column(String(500))

    offering: Mapped["CourseOffering"] = relationship()  # noqa: F821


class Notice(IdMixin, TimestampMixin, Base):
    __tablename__ = "notices"
    __table_args__ = table_args(Index("ix_notices_target", "target_type", "target_id"))

    author_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    target_type: Mapped[NoticeTarget] = mapped_column(enum_col(NoticeTarget), default=NoticeTarget.ALL)
    target_id: Mapped[int | None] = mapped_column(BigId)  # id of department/batch/section/offering
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    # When the audience was notified. Scheduled notices are announced once published_at passes.
    notified_at: Mapped[datetime | None] = mapped_column(DateTime)


class Notification(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = table_args(Index("ix_notifications_user_read", "user_id", "is_read"))

    user_id: Mapped[int] = mapped_column(BigId, ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))  # routine_published, class_cancelled, ...
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(255))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime)
