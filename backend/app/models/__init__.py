"""Import every model so Base.metadata is complete (Alembic autogenerate relies on this)."""
from app.models.academic import Batch, Course, CourseOffering, Department, Enrollment, Section, Semester
from app.models.engagement import Attendance, AttendanceSession, Material, Notice, Notification
from app.models.exam import (
    AdmitCard, ExamEntry, ExamRoom, ExamSchedule, ExamScheduleDepartment, ExamSlot, InvigilatorDuty, SeatPlan,
    TeacherUnavailableDate,
)
from app.models.knowledge import KnowledgeChunk, KnowledgeDoc
from app.models.question import (
    ChatLog, ChatSession, Question, QuestionBookmark, QuestionEmbeddingRef, QuestionPaper, QuestionPaperItem,
    QuestionTag, QuizAnswer, QuizAttempt, StudyPlan, Tag,
)
from app.models.routine import (
    CalendarDayOff, Room, Routine, RoutineChangeRequest, RoutineEntry, RoutineException, TeacherAvailability, TimeSlot,
)
from app.models.system import AuditLog, ReminderLog, SystemSetting
from app.models.user import RefreshToken, Role, StudentProfile, TeacherProfile, User

__all__ = [
    "Role", "User", "TeacherProfile", "StudentProfile", "RefreshToken",
    "Department", "Batch", "Section", "Course", "Semester", "CourseOffering", "Enrollment",
    "Room", "TimeSlot", "TeacherAvailability", "Routine", "RoutineEntry", "RoutineException",
    "RoutineChangeRequest", "CalendarDayOff",
    "ExamSchedule", "ExamScheduleDepartment", "ExamSlot", "ExamEntry", "ExamRoom", "SeatPlan",
    "InvigilatorDuty", "TeacherUnavailableDate", "AdmitCard",
    "Question", "Tag", "QuestionTag", "QuestionEmbeddingRef", "QuestionBookmark", "QuestionPaper",
    "QuestionPaperItem", "QuizAttempt", "QuizAnswer", "StudyPlan", "ChatSession", "ChatLog",
    "AttendanceSession", "Attendance", "Material", "Notice", "Notification",
    "KnowledgeDoc", "KnowledgeChunk",
    "AuditLog", "SystemSetting", "ReminderLog",
]
