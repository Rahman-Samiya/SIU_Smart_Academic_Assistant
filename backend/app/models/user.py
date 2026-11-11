"""Users, roles, role-specific profiles and refresh tokens."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, SmallInteger, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BigId, Base, CreatedAtMixin, IdMixin, TimestampMixin, TinyInt, table_args


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(TinyInt, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(20), unique=True)  # admin | teacher | student


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    role_id: Mapped[int] = mapped_column(TinyInt, ForeignKey("roles.id", ondelete="RESTRICT"), index=True)
    email: Mapped[str] = mapped_column(String(190), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(150))
    full_name_bn: Mapped[str | None] = mapped_column(String(150))
    phone: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Also send notifications by email (when the server has email set up).
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("1"))

    role: Mapped[Role] = relationship(lazy="joined")
    teacher_profile: Mapped["TeacherProfile | None"] = relationship(back_populates="user", uselist=False)
    student_profile: Mapped["StudentProfile | None"] = relationship(back_populates="user", uselist=False)

    @property
    def role_name(self) -> str:
        return self.role.name


class TeacherProfile(Base):
    __tablename__ = "teacher_profiles"

    user_id: Mapped[int] = mapped_column(BigId, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    department_id: Mapped[int] = mapped_column(BigId, ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    employee_code: Mapped[str] = mapped_column(String(30), unique=True)
    designation: Mapped[str] = mapped_column(String(80))
    # Names students use in chat, e.g. ["Rahim sir", "রহিম স্যার"].
    aliases: Mapped[list[str] | None] = mapped_column(JSON)
    max_weekly_slots: Mapped[int] = mapped_column(TinyInt, default=18)

    user: Mapped[User] = relationship(back_populates="teacher_profile")
    department: Mapped["Department"] = relationship()  # noqa: F821


class StudentProfile(Base):
    __tablename__ = "student_profiles"
    __table_args__ = table_args(UniqueConstraint("section_id", "roll_no", name="uq_student_section_roll"))

    user_id: Mapped[int] = mapped_column(BigId, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    student_no: Mapped[str] = mapped_column(String(30), unique=True)
    section_id: Mapped[int] = mapped_column(BigId, ForeignKey("sections.id", ondelete="RESTRICT"), index=True)
    roll_no: Mapped[int] = mapped_column(SmallInteger)
    is_irregular: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped[User] = relationship(back_populates="student_profile")
    section: Mapped["Section"] = relationship(back_populates="students")  # noqa: F821


class RefreshToken(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "refresh_tokens"

    user_id: Mapped[int] = mapped_column(BigId, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    jti: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
