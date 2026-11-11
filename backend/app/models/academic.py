"""Departments, batches, sections, courses, semesters, offerings and enrollments.

A CourseOffering is one course taught to one section by one teacher in one
semester. Both routine solvers schedule offerings. Retake / irregular students
enroll in another section's offering, which is how the exam clash matrix sees them.
"""
from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Numeric, SmallInteger, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BigId, Base, IdMixin, TimestampMixin, TinyInt, enum_col, table_args
from app.models.enums import CourseType, EnrollType


class Department(IdMixin, TimestampMixin, Base):
    __tablename__ = "departments"

    code: Mapped[str] = mapped_column(String(10), unique=True)  # e.g. CSE
    name: Mapped[str] = mapped_column(String(150))
    name_bn: Mapped[str | None] = mapped_column(String(150))

    batches: Mapped[list["Batch"]] = relationship(back_populates="department")


class Batch(IdMixin, TimestampMixin, Base):
    __tablename__ = "batches"

    department_id: Mapped[int] = mapped_column(BigId, ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)  # e.g. CSE-52
    intake_year: Mapped[int] = mapped_column(SmallInteger)

    department: Mapped[Department] = relationship(back_populates="batches")
    sections: Mapped[list["Section"]] = relationship(
        back_populates="batch", order_by="Section.name", cascade="all, delete-orphan", passive_deletes=True
    )


class Section(IdMixin, TimestampMixin, Base):
    __tablename__ = "sections"
    __table_args__ = table_args(UniqueConstraint("batch_id", "name", name="uq_sections_batch_name"))

    batch_id: Mapped[int] = mapped_column(BigId, ForeignKey("batches.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(10))  # A, B
    student_count: Mapped[int] = mapped_column(SmallInteger, default=0)

    batch: Mapped[Batch] = relationship(back_populates="sections")
    students: Mapped[list["StudentProfile"]] = relationship(back_populates="section")  # noqa: F821

    @property
    def label(self) -> str:
        return f"{self.batch.code} {self.name}"


class Course(IdMixin, TimestampMixin, Base):
    __tablename__ = "courses"
    __table_args__ = table_args(
        CheckConstraint("lab_slot_span BETWEEN 1 AND 3", name="lab_slot_span_range"),
    )

    department_id: Mapped[int] = mapped_column(BigId, ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)  # e.g. CSE-301
    title: Mapped[str] = mapped_column(String(200))
    credit: Mapped[float] = mapped_column(Numeric(3, 1))
    course_type: Mapped[CourseType] = mapped_column(enum_col(CourseType), default=CourseType.THEORY)
    # Theory: number of single-slot classes per week. Lab: number of lab sessions per week.
    weekly_classes: Mapped[int] = mapped_column(TinyInt, default=3)
    # Continuous slots one lab session occupies (2 or 3); 1 for theory.
    lab_slot_span: Mapped[int] = mapped_column(TinyInt, default=1)
    # Admin flag: core/hard courses get more preparation gap in the exam routine.
    is_core: Mapped[bool] = mapped_column(Boolean, default=False)

    department: Mapped[Department] = relationship()


class Semester(IdMixin, TimestampMixin, Base):
    __tablename__ = "semesters"
    __table_args__ = table_args(CheckConstraint("end_date >= start_date", name="date_order"))

    name: Mapped[str] = mapped_column(String(30), unique=True)  # e.g. Fall 2026
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


class CourseOffering(IdMixin, TimestampMixin, Base):
    __tablename__ = "course_offerings"
    __table_args__ = table_args(
        UniqueConstraint("semester_id", "course_id", "section_id", name="uq_offering_sem_course_section"),
    )

    semester_id: Mapped[int] = mapped_column(BigId, ForeignKey("semesters.id", ondelete="CASCADE"))
    course_id: Mapped[int] = mapped_column(BigId, ForeignKey("courses.id", ondelete="RESTRICT"), index=True)
    section_id: Mapped[int] = mapped_column(BigId, ForeignKey("sections.id", ondelete="CASCADE"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("teacher_profiles.user_id", ondelete="SET NULL"), index=True
    )
    expected_students: Mapped[int] = mapped_column(SmallInteger, default=0)

    semester: Mapped[Semester] = relationship()
    course: Mapped[Course] = relationship()
    section: Mapped[Section] = relationship()
    teacher: Mapped["TeacherProfile | None"] = relationship()  # noqa: F821
    enrollments: Mapped[list["Enrollment"]] = relationship(back_populates="offering")


class Enrollment(IdMixin, TimestampMixin, Base):
    __tablename__ = "enrollments"
    __table_args__ = table_args(UniqueConstraint("student_id", "offering_id", name="uq_enrollment_student_offering"))

    student_id: Mapped[int] = mapped_column(BigId, ForeignKey("student_profiles.user_id", ondelete="CASCADE"))
    offering_id: Mapped[int] = mapped_column(BigId, ForeignKey("course_offerings.id", ondelete="CASCADE"), index=True)
    enroll_type: Mapped[EnrollType] = mapped_column(enum_col(EnrollType), default=EnrollType.REGULAR)

    offering: Mapped[CourseOffering] = relationship(back_populates="enrollments")
    student: Mapped["StudentProfile"] = relationship()  # noqa: F821
