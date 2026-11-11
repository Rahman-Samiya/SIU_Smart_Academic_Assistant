"""Admin request/response models (academic data, users, assignments, import, audit).

`In` models validate create requests; `Patch` models have every field optional.
Blank strings from forms are treated as "not given".
"""
from datetime import date, datetime
from typing import Annotated, Any, Generic, TypeVar

from pydantic import (
    BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, field_validator, model_validator,
)

from app.models.enums import CourseType, EnrollType, RoomType

T = TypeVar("T")

def _upper(v: Any) -> Any:
    return v.strip().upper() if isinstance(v, str) else v


def _lower(v: Any) -> Any:
    return v.strip().lower() if isinstance(v, str) else v


# Case is normalised *before* the pattern check, so "cse-301" is accepted as "CSE-301".
Upper, Lower = BeforeValidator(_upper), BeforeValidator(_lower)
Code = Annotated[str, Upper, StringConstraints(min_length=2, max_length=20, pattern=r"^[A-Z0-9][A-Z0-9-]*$")]
DeptCode = Annotated[str, Upper, StringConstraints(pattern=r"^[A-Z]{2,10}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=150)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
SectionName = Annotated[str, Upper, StringConstraints(pattern=r"^[A-Z0-9]{1,10}$")]
Email = Annotated[str, Lower, StringConstraints(max_length=190, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9 -]{6,20}$")]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
IdCode = Annotated[str, Upper, StringConstraints(min_length=2, max_length=30, pattern=r"^[A-Z0-9][A-Z0-9-]*$")]


def split_aliases(v: Any) -> list[str] | None:
    """Accept "Rahim sir; রহিম স্যার" or a list. None stays None (patch: not given)."""
    if v is None:
        return None
    parts = v.replace(",", ";").split(";") if isinstance(v, str) else v
    return [a.strip()[:60] for a in parts if isinstance(a, str) and a.strip()]


class Clean(BaseModel):
    """Base: forbid unknown fields, turn "" into None."""
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _blank_to_none(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: (None if isinstance(v, str) and not v.strip() else v) for k, v in data.items()}
        return data


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# --- Departments ---------------------------------------------------------------

class DepartmentIn(Clean):
    code: DeptCode
    name: Name
    name_bn: str | None = Field(default=None, max_length=150)


class DepartmentPatch(Clean):
    code: DeptCode | None = None
    name: Name | None = None
    name_bn: str | None = Field(default=None, max_length=150)


class DepartmentOut(BaseModel):
    id: int
    code: str
    name: str
    name_bn: str | None
    batches: int
    courses: int
    teachers: int


# --- Batches & sections ---------------------------------------------------------

class BatchIn(Clean):
    department_id: int
    code: Code
    intake_year: int = Field(ge=1990, le=2100)
    sections: list[SectionName] = Field(default_factory=lambda: ["A"], max_length=10)


class BatchPatch(Clean):
    department_id: int | None = None
    code: Code | None = None
    intake_year: int | None = Field(default=None, ge=1990, le=2100)


class SectionBrief(BaseModel):
    id: int
    name: str
    students: int


class BatchOut(BaseModel):
    id: int
    department_id: int
    department_code: str
    code: str
    intake_year: int
    sections: list[SectionBrief]
    students: int


class SectionIn(Clean):
    batch_id: int
    name: SectionName


class SectionPatch(Clean):
    name: SectionName | None = None


class SectionOut(BaseModel):
    id: int
    batch_id: int
    batch_code: str
    department_code: str
    name: str
    label: str
    students: int


# --- Courses --------------------------------------------------------------------

class CourseIn(Clean):
    department_id: int
    code: Code
    title: Title
    credit: float = Field(ge=0.5, le=6)
    course_type: CourseType = CourseType.THEORY
    weekly_classes: int = Field(default=3, ge=1, le=6)
    lab_slot_span: int = Field(default=1, ge=1, le=3)
    is_core: bool = False


class CoursePatch(Clean):
    department_id: int | None = None
    code: Code | None = None
    title: Title | None = None
    credit: float | None = Field(default=None, ge=0.5, le=6)
    course_type: CourseType | None = None
    weekly_classes: int | None = Field(default=None, ge=1, le=6)
    lab_slot_span: int | None = Field(default=None, ge=1, le=3)
    is_core: bool | None = None


class CourseOut(BaseModel):
    id: int
    department_id: int
    department_code: str
    code: str
    title: str
    credit: float
    course_type: CourseType
    weekly_classes: int
    lab_slot_span: int
    is_core: bool
    offerings: int


# --- Rooms ----------------------------------------------------------------------

class RoomIn(Clean):
    code: Code
    building: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    floor: int = Field(default=0, ge=0, le=50)
    capacity: int = Field(ge=1, le=1000)
    exam_capacity: int = Field(default=0, ge=0, le=1000)
    room_type: RoomType = RoomType.CLASSROOM
    department_id: int | None = None
    is_active: bool = True


class RoomPatch(Clean):
    code: Code | None = None
    building: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    floor: int | None = Field(default=None, ge=0, le=50)
    capacity: int | None = Field(default=None, ge=1, le=1000)
    exam_capacity: int | None = Field(default=None, ge=0, le=1000)
    room_type: RoomType | None = None
    department_id: int | None = None
    is_active: bool | None = None


class RoomOut(BaseModel):
    id: int
    code: str
    building: str
    floor: int
    capacity: int
    exam_capacity: int
    room_type: RoomType
    department_id: int | None
    department_code: str | None
    is_active: bool


# --- Semesters ------------------------------------------------------------------

class SemesterIn(Clean):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=30)]
    start_date: date
    end_date: date
    is_current: bool = False

    @model_validator(mode="after")
    def _order(self) -> "SemesterIn":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class SemesterPatch(Clean):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=30)] | None = None
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool | None = None


class SemesterOut(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    is_current: bool
    offerings: int


# --- Teachers & students ----------------------------------------------------------

class TeacherIn(Clean):
    email: Email
    full_name: Name
    full_name_bn: str | None = Field(default=None, max_length=150)
    phone: Phone | None = None
    department_id: int
    employee_code: IdCode
    designation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    aliases: list[str] = Field(default_factory=list, max_length=10)
    max_weekly_slots: int = Field(default=18, ge=1, le=40)
    password: Password | None = None  # default: the employee code

    @field_validator("aliases", mode="before")
    @classmethod
    def _aliases(cls, v: Any) -> Any:
        return split_aliases(v) or []


class TeacherPatch(Clean):
    email: Email | None = None
    full_name: Name | None = None
    full_name_bn: str | None = Field(default=None, max_length=150)
    phone: Phone | None = None
    department_id: int | None = None
    employee_code: IdCode | None = None
    designation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)] | None = None
    aliases: list[str] | None = None
    max_weekly_slots: int | None = Field(default=None, ge=1, le=40)
    is_active: bool | None = None

    @field_validator("aliases", mode="before")
    @classmethod
    def _aliases(cls, v: Any) -> Any:
        return split_aliases(v)


class TeacherOut(BaseModel):
    id: int
    email: str
    full_name: str
    full_name_bn: str | None
    phone: str | None
    is_active: bool
    last_login_at: datetime | None
    department_id: int
    department_code: str
    employee_code: str
    designation: str
    aliases: list[str]
    max_weekly_slots: int
    weekly_slots: int  # assigned load in the current semester
    sections: int


class StudentIn(Clean):
    email: Email | None = None  # default: <student_no>@student.siu.edu.bd
    full_name: Name
    full_name_bn: str | None = Field(default=None, max_length=150)
    phone: Phone | None = None
    student_no: IdCode
    section_id: int
    roll_no: int = Field(ge=1, le=9999)
    password: Password | None = None  # default: the student number
    enroll: bool = True  # enroll in the section's current-semester courses


class StudentPatch(Clean):
    email: Email | None = None
    full_name: Name | None = None
    full_name_bn: str | None = Field(default=None, max_length=150)
    phone: Phone | None = None
    student_no: IdCode | None = None
    section_id: int | None = None
    roll_no: int | None = Field(default=None, ge=1, le=9999)
    is_active: bool | None = None


class StudentOut(BaseModel):
    id: int
    email: str
    full_name: str
    full_name_bn: str | None
    phone: str | None
    is_active: bool
    last_login_at: datetime | None
    student_no: str
    roll_no: int
    section_id: int
    section_label: str
    batch_id: int
    department_code: str
    is_irregular: bool
    courses: int  # current-semester enrollments


class ResetPasswordIn(Clean):
    password: Password | None = None  # default: the student number / employee code


class MessageOut(BaseModel):
    message: str


# --- Course assignment (offerings) & enrollments -----------------------------------

class OfferingIn(Clean):
    semester_id: int
    course_id: int
    section_id: int
    teacher_id: int | None = None
    enroll_section: bool = True


class OfferingPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teacher_id: int | None  # explicit null unassigns


class GenerateOfferingsIn(Clean):
    semester_id: int
    batch_id: int
    course_ids: list[int] = Field(min_length=1, max_length=40)
    enroll_section: bool = True


class GenerateOfferingsOut(BaseModel):
    created: int
    skipped: int
    enrolled: int


class OfferingCourse(BaseModel):
    id: int
    code: str
    title: str
    course_type: CourseType
    credit: float
    weekly_classes: int
    lab_slot_span: int


class OfferingTeacher(BaseModel):
    id: int
    full_name: str
    employee_code: str


class OfferingOut(BaseModel):
    id: int
    semester_id: int
    course: OfferingCourse
    section_id: int
    section_label: str
    batch_id: int
    teacher: OfferingTeacher | None
    weekly_slots: int
    enrolled: int
    retakes: int


class TeacherLoad(BaseModel):
    teacher_id: int
    full_name: str
    department_code: str
    weekly_slots: int
    max_weekly_slots: int
    sections: int


class EnrollmentIn(Clean):
    student_no: IdCode
    enroll_type: EnrollType = EnrollType.RETAKE


class EnrollmentOut(BaseModel):
    id: int
    student_id: int
    student_no: str
    full_name: str
    section_label: str
    enroll_type: EnrollType


# --- Import & audit --------------------------------------------------------------

class ImportRowError(BaseModel):
    row: int
    message: str


class ImportResult(BaseModel):
    kind: str
    dry_run: bool
    total_rows: int
    created: int
    updated: int
    errors: list[ImportRowError]
    committed: bool


class AuditOut(BaseModel):
    id: int
    created_at: datetime
    actor_id: int | None
    actor_name: str | None
    action: str
    entity_type: str
    entity_id: int | None
    summary: str | None
    before: dict | None
    after: dict | None
    ip: str | None
