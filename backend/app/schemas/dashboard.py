"""Dashboard payloads for the three panels."""
from datetime import datetime

from pydantic import BaseModel


class NoticeOut(BaseModel):
    id: int
    title: str
    body: str
    target_type: str
    is_pinned: bool
    published_at: datetime | None
    target_id: int | None = None
    target_label: str | None = None  # "Everyone", "CSE department", "CSE-301 · CSE-52 A"
    author: str | None = None
    expires_at: datetime | None = None
    state: str = "live"  # draft | scheduled | live | expired
    can_edit: bool = False


class AdminSummary(BaseModel):
    semester: str | None
    students: int
    teachers: int
    departments: int
    batches: int
    sections: int
    courses: int
    lab_courses: int
    rooms: int
    offerings: int
    unassigned_offerings: int
    questions_approved: int
    questions_pending: int
    routines_published: int
    exam_schedules_published: int
    notices: list[NoticeOut]
    average_attendance: float | None = None
    students_below_minimum: int = 0
    attendance_threshold: int = 75


class TeacherCourse(BaseModel):
    offering_id: int
    course_code: str
    course_title: str
    course_type: str
    credit: float
    section: str  # "CSE-52 A"
    students: int
    weekly_slots: int  # theory: classes/week; lab: sessions x span


class TeacherDashboard(BaseModel):
    semester: str | None
    courses: list[TeacherCourse]
    total_weekly_slots: int
    max_weekly_slots: int
    notices: list[NoticeOut]


class StudentCourse(BaseModel):
    course_code: str
    course_title: str
    course_type: str
    credit: float
    section: str
    teacher: str | None
    enroll_type: str


class AttendanceBrief(BaseModel):
    course_code: str
    percent: float | None
    status: str  # ok | warning | low | none


class PlanToday(BaseModel):
    tasks: int
    done: int
    minutes: int
    next_exam: str | None  # "CSE-301 on Tue 17 Nov"


class StudentDashboard(BaseModel):
    semester: str | None
    courses: list[StudentCourse]
    total_credits: float
    notices: list[NoticeOut]
    attendance: list[AttendanceBrief] = []
    attendance_threshold: int = 75
    plan_today: PlanToday | None = None
