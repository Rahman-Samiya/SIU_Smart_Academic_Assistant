"""Enumerations stored as native MySQL ENUM columns (values are lowercase)."""
from enum import StrEnum


class RoleName(StrEnum):
    ADMIN = "admin"
    TEACHER = "teacher"
    STUDENT = "student"


class CourseType(StrEnum):
    THEORY = "theory"
    LAB = "lab"


class EnrollType(StrEnum):
    REGULAR = "regular"
    RETAKE = "retake"
    IMPROVEMENT = "improvement"


class RoomType(StrEnum):
    CLASSROOM = "classroom"
    LAB = "lab"
    HALL = "hall"


class AvailabilityStatus(StrEnum):
    PREFERRED = "preferred"
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class PlanStatus(StrEnum):
    """Lifecycle of a generated class routine or exam schedule."""
    DRAFT = "draft"
    APPROVED = "approved"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ExceptionKind(StrEnum):
    CANCEL = "cancel"
    RESCHEDULE = "reschedule"


class DayOffKind(StrEnum):
    HOLIDAY = "holiday"
    EXAM_OFF = "exam_off"
    OTHER = "other"


class ExamType(StrEnum):
    CT = "ct"
    MID = "mid"
    FINAL = "final"


class QuestionExamType(StrEnum):
    CT = "ct"
    MID = "mid"
    FINAL = "final"
    PRACTICE = "practice"


class SeatStrategy(StrEnum):
    ROLL = "roll"
    RANDOM = "random"


class DutyRole(StrEnum):
    CHIEF = "chief"
    ASSISTANT = "assistant"


class QuestionType(StrEnum):
    MCQ = "mcq"
    SHORT = "short"
    LONG = "long"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class QuestionSource(StrEnum):
    UPLOAD = "upload"
    AI = "ai"
    MANUAL = "manual"


class TagKind(StrEnum):
    TOPIC = "topic"
    CHAPTER = "chapter"


class ChatSender(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ChatLang(StrEnum):
    BN = "bn"
    EN = "en"
    BANGLISH = "banglish"


class AttendanceMethod(StrEnum):
    MANUAL = "manual"
    QR = "qr"


class AttendanceStatus(StrEnum):
    PRESENT = "present"
    ABSENT = "absent"
    LATE = "late"


class NoticeTarget(StrEnum):
    ALL = "all"
    DEPARTMENT = "department"
    BATCH = "batch"
    SECTION = "section"
    OFFERING = "offering"
