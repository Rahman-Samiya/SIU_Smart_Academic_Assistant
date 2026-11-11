"""Attendance, notices, course materials, the study planner, reports and notification settings."""
from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import AttendanceStatus, NoticeTarget


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Attendance ------------------------------------------------------------------------------------------------

class AttendanceCounts(BaseModel):
    present: int = 0
    late: int = 0
    absent: int = 0
    unmarked: int = 0
    total: int = 0


class ClassMeetingOut(BaseModel):
    """A class a teacher holds on a date, from the published routine (or an extra class that
    already has attendance)."""
    offering_id: int
    course_code: str
    course_title: str
    course_type: str
    section: str
    slot_id: int
    start: time
    end: time
    room_code: str | None
    kind: Literal["routine", "makeup", "extra", "cancelled"]
    note: str | None = None
    session_id: int | None = None
    counts: AttendanceCounts | None = None
    qr_open: bool = False


class TeacherDayOut(BaseModel):
    day: date
    today: date
    closed: str | None  # holiday / weekly off day
    semester: str | None
    meetings: list[ClassMeetingOut]
    offerings: list["OfferingBrief"]  # for "another class" (an extra or make-up class not in the routine)
    slots: list["SlotBrief"]


class OfferingBrief(BaseModel):
    offering_id: int
    course_code: str
    course_title: str
    section: str
    students: int


class SlotBrief(BaseModel):
    id: int
    label: str
    start: time
    end: time


class SessionOpenIn(_In):
    offering_id: int
    class_date: date
    time_slot_id: int


class RosterRow(BaseModel):
    student_id: int
    student_no: str
    roll_no: int
    name: str
    section: str
    status: AttendanceStatus | None
    source: str | None
    marked_at: datetime | None
    percent: float | None  # this course, all sessions so far
    enroll_type: str


class SessionOut(BaseModel):
    id: int
    offering_id: int
    course_code: str
    course_title: str
    section: str
    class_date: date
    slot_id: int | None
    slot_text: str
    method: str
    qr_open: bool
    qr_ends_at: datetime | None
    taken_by: str | None
    counts: AttendanceCounts
    threshold: int
    students: list[RosterRow]
    editable: bool


class MarkIn(_In):
    student_id: int
    status: AttendanceStatus


class MarksIn(_In):
    marks: list[MarkIn] = Field(default_factory=list, max_length=500)
    # Mark everyone not in `marks` and not yet marked with this status (e.g. "absent" after a QR check-in).
    rest: AttendanceStatus | None = None

    @field_validator("marks")
    @classmethod
    def _unique(cls, v: list[MarkIn]) -> list[MarkIn]:
        if len({m.student_id for m in v}) != len(v):
            raise ValueError("each student can appear only once")
        return v


class QrStartIn(_In):
    minutes: int = Field(10, ge=1, le=60)


class QrOut(BaseModel):
    session_id: int
    open: bool
    code: str | None
    url: str | None
    svg: str | None
    step_seconds: int
    refresh_in: float  # seconds until the code changes
    ends_at: datetime | None
    counts: AttendanceCounts
    recent: list[str]  # names of the latest check-ins


class CheckInIn(_In):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    token: str | None = Field(None, max_length=64)


class CheckInOut(BaseModel):
    course_code: str
    course_title: str
    class_date: date
    slot_text: str
    status: AttendanceStatus
    already: bool
    message: str


class SessionSummary(BaseModel):
    id: int
    class_date: date
    slot_text: str
    method: str
    counts: AttendanceCounts


class StudentAttendanceRow(BaseModel):
    student_id: int
    student_no: str
    roll_no: int
    name: str
    section: str
    present: int
    late: int
    absent: int
    percent: float | None
    status: str  # ok | warning | low | none


class OfferingReport(BaseModel):
    offering_id: int
    course_code: str
    course_title: str
    section: str
    threshold: int
    sessions: list[SessionSummary]
    students: list[StudentAttendanceRow]
    average: float | None


class TeacherCourseAttendance(BaseModel):
    offering_id: int
    course_code: str
    course_title: str
    section: str
    students: int
    sessions: int
    average: float | None
    at_risk: int


class MyAttendanceRecord(BaseModel):
    class_date: date
    slot_text: str
    status: AttendanceStatus
    source: str


class MyCourseAttendance(BaseModel):
    offering_id: int
    course_code: str
    course_title: str
    course_type: str
    teacher: str | None
    held: int  # classes with your attendance marked
    present: int
    late: int
    absent: int
    percent: float | None
    status: str  # ok | warning | low | none
    remaining: int  # classes left in the routine until the semester ends
    can_miss: int | None  # how many more you can miss and still finish at the minimum; negative = can't reach it
    records: list[MyAttendanceRecord]


class MyAttendanceOut(BaseModel):
    semester: str | None
    threshold: int
    semester_end: date | None
    courses: list[MyCourseAttendance]
    open_checkins: list[str]  # "CSE-301 · 10:00" — QR check-ins open right now for your courses


# --- Notices -----------------------------------------------------------------------------------------------------

class NoticeIn(_In):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=5000)
    target_type: NoticeTarget = NoticeTarget.ALL
    target_id: int | None = None
    is_pinned: bool = False
    # None = save as a draft; a past or present time = publish now; a future time = scheduled.
    published_at: datetime | None = None
    publish_now: bool = True
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def _check(self) -> "NoticeIn":
        if self.target_type == NoticeTarget.ALL:
            self.target_id = None
        elif self.target_id is None:
            raise ValueError("choose who the notice is for")
        start = self.published_at
        if self.expires_at and start and self.expires_at <= start:
            raise ValueError("the notice must expire after it is published")
        return self


class NoticePatch(_In):
    title: str | None = Field(None, min_length=3, max_length=200)
    body: str | None = Field(None, min_length=3, max_length=5000)
    is_pinned: bool | None = None
    expires_at: datetime | None = None
    clear_expiry: bool = False
    publish_now: bool = False


class AudienceOption(BaseModel):
    target_type: NoticeTarget
    target_id: int | None
    label: str
    people: int


class NoticeList(BaseModel):
    items: list["NoticeOutRef"]
    total: int
    page: int
    page_size: int


# --- Course materials --------------------------------------------------------------------------------------------

class MaterialOut(BaseModel):
    id: int
    offering_id: int
    course_code: str
    course_title: str
    section: str
    title: str
    description: str | None
    file_name: str | None
    file_size: int | None
    link: str | None
    uploaded_by: str | None
    created_at: datetime
    can_delete: bool


# --- Study planner -----------------------------------------------------------------------------------------------

class PlannerExamIn(_In):
    course_id: int
    day: date
    start: time | None = None


class PlannerIn(_In):
    hours_per_day: float = Field(3, ge=0.5, le=12)
    rest_days: list[int] = Field(default_factory=list, max_length=6)
    start_date: date | None = None
    # None = use the published exam routine; otherwise the student's own exam dates.
    exams: list[PlannerExamIn] | None = Field(None, max_length=15)

    @field_validator("rest_days")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("rest days are weekday numbers 0 (Monday) to 6 (Sunday)")
        return sorted(set(v))

    @field_validator("exams")
    @classmethod
    def _one_per_course(cls, v: list[PlannerExamIn] | None) -> list[PlannerExamIn] | None:
        if v is not None and len({e.course_id for e in v}) != len(v):
            raise ValueError("add each course only once")
        return v


class PlanTask(BaseModel):
    id: str
    course_code: str | None
    title: str
    detail: str | None = None
    minutes: int
    kind: Literal["study", "practice", "revise", "paper", "exam", "check"]
    topic: str | None = None
    link: str | None = None
    done: bool = False


class PlanDay(BaseModel):
    date: date
    rest: bool = False
    exams: list[str] = []
    tasks: list[PlanTask] = []


class PlanExam(BaseModel):
    course_id: int
    course_code: str
    course_title: str
    day: date
    start: time | None = None
    room: str | None = None
    seat: str | None = None


class StudyPlanOut(BaseModel):
    id: int
    created_at: datetime
    source: Literal["routine", "custom"]
    exam_schedule_id: int | None
    title: str
    hours_per_day: float
    rest_days: list[int]
    exams: list[PlanExam]
    days: list[PlanDay]
    warnings: list[str]
    total_tasks: int
    done_tasks: int
    stale: bool = False  # the exam routine changed after the plan was made


class PlannerCourse(BaseModel):
    course_id: int
    course_code: str
    course_title: str
    weak_topics: list[str]


class PlannerOut(BaseModel):
    today: date
    plan: StudyPlanOut | None
    schedule_id: int | None  # the published exam routine the plan can use
    schedule_title: str | None
    upcoming: list[PlanExam]  # from the published exam routine
    courses: list[PlannerCourse]  # your courses (for your own exam dates)


class TaskDoneIn(_In):
    done: bool


# --- Reports -----------------------------------------------------------------------------------------------------

class RoomUse(BaseModel):
    room_id: int
    code: str
    building: str
    room_type: str
    capacity: int
    used_slots: int
    total_slots: int
    percent: float


class TeacherLoad(BaseModel):
    teacher_id: int
    name: str
    department: str
    courses: int
    weekly_slots: int
    max_weekly_slots: int
    duties: int
    attendance_sessions: int


class CourseAttendanceRow(BaseModel):
    offering_id: int
    course_code: str
    section: str
    teacher: str | None
    students: int
    sessions: int
    average: float | None
    at_risk: int


class ReportsOut(BaseModel):
    semester: str | None
    routine_name: str | None
    exam_schedules: list[str]
    threshold: int
    rooms: list[RoomUse]
    teachers: list[TeacherLoad]
    attendance: list[CourseAttendanceRow]
    average_attendance: float | None
    students_at_risk: int


# --- Notification settings ----------------------------------------------------------------------------------------

class PreferencesOut(BaseModel):
    email: str
    email_notifications: bool
    email_available: bool


class PreferencesIn(_In):
    email_notifications: bool


from app.schemas.dashboard import NoticeOut as NoticeOutRef  # noqa: E402

NoticeList.model_rebuild()
TeacherDayOut.model_rebuild()
