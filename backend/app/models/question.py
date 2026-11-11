"""Question bank, question papers, quizzes, study plans and chatbot logs.

`questions.body` has a MySQL FULLTEXT index for keyword search. Each question's
embedding lives in ChromaDB under the same id; `question_embeddings_ref` records
which model and content hash produced it so edited questions get re-embedded.
"""
from datetime import datetime

from sqlalchemy import (
    JSON, Boolean, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import NOW, BigId, Base, CreatedAtMixin, IdMixin, TimestampMixin, enum_col, table_args
from app.models.enums import (
    ChatLang, ChatSender, Difficulty, QuestionExamType, QuestionSource, QuestionType, ReviewStatus, TagKind,
)


class Question(IdMixin, TimestampMixin, Base):
    __tablename__ = "questions"
    __table_args__ = table_args(
        Index("ix_questions_course_exam_year", "course_id", "exam_type", "exam_year"),
        Index("ft_questions_body", "body", "chapter", mysql_prefix="FULLTEXT"),
    )

    course_id: Mapped[int] = mapped_column(BigId, ForeignKey("courses.id", ondelete="CASCADE"))
    semester_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("semesters.id", ondelete="SET NULL"), index=True)
    exam_type: Mapped[QuestionExamType] = mapped_column(enum_col(QuestionExamType))
    exam_year: Mapped[int | None] = mapped_column(SmallInteger)
    q_type: Mapped[QuestionType] = mapped_column(enum_col(QuestionType))
    body: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str] | None] = mapped_column(JSON)  # MCQ choices
    answer: Mapped[str | None] = mapped_column(Text)
    solution: Mapped[str | None] = mapped_column(Text)  # step-by-step
    marks: Mapped[float | None] = mapped_column(Numeric(5, 2))
    difficulty: Mapped[Difficulty] = mapped_column(enum_col(Difficulty), default=Difficulty.MEDIUM)
    chapter: Mapped[str | None] = mapped_column(String(150))
    source: Mapped[QuestionSource] = mapped_column(enum_col(QuestionSource), default=QuestionSource.MANUAL)
    status: Mapped[ReviewStatus] = mapped_column(enum_col(ReviewStatus), default=ReviewStatus.PENDING, index=True)
    uploaded_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    reviewed_by: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    review_note: Mapped[str | None] = mapped_column(String(255))
    file_path: Mapped[str | None] = mapped_column(String(255))  # original upload (PDF)
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)  # exact-duplicate check

    tags: Mapped[list["Tag"]] = relationship(secondary="question_tags")


class Tag(IdMixin, Base):
    __tablename__ = "tags"

    name: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[TagKind] = mapped_column(enum_col(TagKind), default=TagKind.TOPIC)


class QuestionTag(Base):
    __tablename__ = "question_tags"

    question_id: Mapped[int] = mapped_column(BigId, ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(BigId, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class QuestionEmbeddingRef(Base):
    __tablename__ = "question_embeddings_ref"

    question_id: Mapped[int] = mapped_column(BigId, ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True)
    chroma_id: Mapped[str] = mapped_column(String(64), unique=True)
    model_name: Mapped[str] = mapped_column(String(120))
    content_hash: Mapped[str] = mapped_column(String(64))
    embedded_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)


class QuestionBookmark(CreatedAtMixin, Base):
    __tablename__ = "question_bookmarks"

    user_id: Mapped[int] = mapped_column(BigId, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    question_id: Mapped[int] = mapped_column(BigId, ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True)


class QuestionPaper(IdMixin, TimestampMixin, Base):
    """A question paper built by a teacher (Set A / Set B)."""
    __tablename__ = "question_papers"

    teacher_id: Mapped[int] = mapped_column(BigId, ForeignKey("teacher_profiles.user_id", ondelete="CASCADE"), index=True)
    offering_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("course_offerings.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    set_label: Mapped[str] = mapped_column(String(1), default="A")
    total_marks: Mapped[float | None] = mapped_column(Numeric(6, 2))
    duration_min: Mapped[int | None] = mapped_column(SmallInteger)
    file_path: Mapped[str | None] = mapped_column(String(255))


class QuestionPaperItem(Base):
    __tablename__ = "question_paper_items"

    paper_id: Mapped[int] = mapped_column(BigId, ForeignKey("question_papers.id", ondelete="CASCADE"), primary_key=True)
    question_id: Mapped[int] = mapped_column(BigId, ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger)
    marks: Mapped[float | None] = mapped_column(Numeric(5, 2))  # override question marks


class QuizAttempt(IdMixin, Base):
    __tablename__ = "quiz_attempts"

    student_id: Mapped[int] = mapped_column(BigId, ForeignKey("student_profiles.user_id", ondelete="CASCADE"), index=True)
    course_id: Mapped[int] = mapped_column(BigId, ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    total: Mapped[int] = mapped_column(SmallInteger, default=0)
    score: Mapped[int] = mapped_column(SmallInteger, default=0)
    settings: Mapped[dict | None] = mapped_column(JSON)  # topics, difficulty, count
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class QuizAnswer(IdMixin, Base):
    __tablename__ = "quiz_answers"

    attempt_id: Mapped[int] = mapped_column(BigId, ForeignKey("quiz_attempts.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(BigId, ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    chosen: Mapped[str | None] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    explanation: Mapped[str | None] = mapped_column(Text)


class StudyPlan(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "study_plans"

    student_id: Mapped[int] = mapped_column(BigId, ForeignKey("student_profiles.user_id", ondelete="CASCADE"), index=True)
    exam_schedule_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("exam_schedules.id", ondelete="SET NULL"), index=True
    )
    plan: Mapped[dict] = mapped_column(JSON)  # {"days": [{"date": ..., "tasks": [...]}]}


class ChatSession(IdMixin, TimestampMixin, Base):
    __tablename__ = "chat_sessions"

    user_id: Mapped[int] = mapped_column(BigId, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str | None] = mapped_column(String(150))


class ChatLog(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "chat_logs"
    __table_args__ = table_args(Index("ix_chat_logs_session_created", "session_id", "created_at"))

    session_id: Mapped[int] = mapped_column(BigId, ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    sender: Mapped[ChatSender] = mapped_column(enum_col(ChatSender))
    content: Mapped[str] = mapped_column(Text)
    lang: Mapped[ChatLang | None] = mapped_column(enum_col(ChatLang))
    intent: Mapped[str | None] = mapped_column(String(40), index=True)
    sources: Mapped[list[dict] | None] = mapped_column(JSON)
    feedback: Mapped[int] = mapped_column(SmallInteger, default=0)  # -1 down, 0 none, 1 up
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
