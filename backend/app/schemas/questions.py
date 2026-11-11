"""Question bank, AI generator, paper builder and practice quiz models."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import Difficulty, QuestionExamType, QuestionSource, QuestionType, ReviewStatus

MAX_BODY = 5000


def clean_topics(v: list[str] | None) -> list[str]:
    out: list[str] = []
    for t in v or []:
        t = " ".join(str(t).split())[:100]
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:5]


class QuestionFields(BaseModel):
    """What a question is, shared by manual entry, edits and saved AI drafts."""
    model_config = ConfigDict(extra="forbid")
    q_type: QuestionType
    body: str = Field(min_length=5, max_length=MAX_BODY)
    options: list[str] | None = None
    answer: str | None = Field(None, max_length=MAX_BODY)
    solution: str | None = Field(None, max_length=MAX_BODY)
    marks: float | None = Field(None, ge=0, le=100)
    difficulty: Difficulty = Difficulty.MEDIUM
    chapter: str | None = Field(None, max_length=150)
    topics: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        return clean_topics(v)

    @model_validator(mode="after")
    def _check(self):
        self.body = self.body.strip()
        self.answer = (self.answer or "").strip() or None
        self.solution = (self.solution or "").strip() or None
        self.chapter = (self.chapter or "").strip() or None
        check_options(self.q_type, self)
        return self


def check_options(q_type: QuestionType, q) -> None:
    """MCQ: 2-6 distinct options and an answer that is one of them. Others: no options."""
    if q_type == QuestionType.MCQ:
        opts = [" ".join(o.split()) for o in (q.options or []) if o and o.strip()]
        if len(opts) < 2 or len(opts) > 6:
            raise ValueError("an MCQ needs 2 to 6 options")
        if len({o.lower() for o in opts}) != len(opts):
            raise ValueError("MCQ options must be different from each other")
        if not q.answer or q.answer.strip().lower() not in {o.lower() for o in opts}:
            raise ValueError("the answer of an MCQ must be one of its options")
        q.answer = next(o for o in opts if o.lower() == q.answer.strip().lower())
        q.options = opts
    else:
        q.options = None


class QuestionIn(QuestionFields):
    course_id: int
    exam_type: QuestionExamType
    exam_year: int | None = Field(None, ge=1990, le=2100)


class QuestionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exam_type: QuestionExamType | None = None
    exam_year: int | None = Field(None, ge=1990, le=2100)
    q_type: QuestionType | None = None
    body: str | None = Field(None, min_length=5, max_length=MAX_BODY)
    options: list[str] | None = None
    answer: str | None = Field(None, max_length=MAX_BODY)
    solution: str | None = Field(None, max_length=MAX_BODY)
    marks: float | None = Field(None, ge=0, le=100)
    difficulty: Difficulty | None = None
    chapter: str | None = Field(None, max_length=150)
    topics: list[str] | None = Field(None, max_length=8)


class SimilarRef(BaseModel):
    id: int
    body: str
    score: float  # 1.0 = identical text


class QuestionOut(BaseModel):
    id: int
    course_id: int
    course_code: str
    course_title: str
    exam_type: QuestionExamType
    exam_year: int | None
    q_type: QuestionType
    body: str
    options: list[str] | None
    answer: str | None
    solution: str | None
    marks: float | None
    difficulty: Difficulty
    chapter: str | None
    topics: list[str]
    source: QuestionSource
    status: ReviewStatus
    uploaded_by: str | None
    review_note: str | None
    created_at: datetime
    bookmarked: bool = False
    similar: list[SimilarRef] = []


class Facets(BaseModel):
    years: list[int]
    topics: list[dict]  # {name, count}
    chapters: list[str]
    counts: dict[str, int]  # by q_type


class CourseChoice(BaseModel):
    id: int
    code: str
    title: str
    approved: int
    mcq: int


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["approved", "rejected"]
    note: str | None = Field(None, max_length=255)


class BulkReviewIn(ReviewIn):
    ids: list[int] = Field(min_length=1, max_length=200)


class BulkReviewOut(BaseModel):
    updated: int


# --- AI generator and extraction -------------------------------------------------------------------

class GenerateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: int
    topic: str = Field(min_length=2, max_length=150)
    chapter: str | None = Field(None, max_length=150)
    q_type: QuestionType
    difficulty: Difficulty = Difficulty.MEDIUM
    count: int = Field(5, ge=1, le=10)
    marks: float | None = Field(None, ge=0.5, le=50)
    language: Literal["en", "bn"] = "en"
    notes: str | None = Field(None, max_length=500)


class DraftOut(BaseModel):
    q_type: QuestionType
    body: str
    options: list[str] | None
    answer: str | None
    solution: str | None
    marks: float | None
    difficulty: Difficulty
    chapter: str | None
    topics: list[str]
    problems: list[str] = []  # why it can't be saved as is
    similar: list[SimilarRef] = []


class DraftsOut(BaseModel):
    drafts: list[DraftOut]
    model: str
    input_tokens: int
    output_tokens: int
    seconds: float


class SaveDraftsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: int
    exam_type: QuestionExamType
    exam_year: int | None = Field(None, ge=1990, le=2100)
    source: Literal["ai", "upload"]
    questions: list[QuestionFields] = Field(min_length=1, max_length=60)


class SavedOut(BaseModel):
    saved: int
    skipped_duplicates: int
    ids: list[int]


class AIStatus(BaseModel):
    enabled: bool
    model: str


# --- Paper builder -------------------------------------------------------------------------------

class SectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q_type: QuestionType
    count: int = Field(ge=1, le=60)
    marks_each: float = Field(ge=0.5, le=50)


class PaperBuildIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: int
    title: str = Field(min_length=3, max_length=180)
    duration_min: int = Field(120, ge=10, le=300)
    sections: list[SectionIn] = Field(min_length=1, max_length=3)
    easy: int = Field(30, ge=0, le=100)
    medium: int = Field(50, ge=0, le=100)
    hard: int = Field(20, ge=0, le=100)
    topics: list[str] = Field(default_factory=list, max_length=20)
    sets: Literal[1, 2] = 2
    avoid_recent: bool = True  # skip questions used in this course's papers in the last 365 days
    exam_types: list[QuestionExamType] = Field(default_factory=list)  # empty = any

    @model_validator(mode="after")
    def _check(self):
        if self.easy + self.medium + self.hard != 100:
            raise ValueError("the difficulty mix must add up to 100%")
        if len({s.q_type for s in self.sections}) != len(self.sections):
            raise ValueError("use each question type once")
        self.topics = clean_topics(self.topics) if self.topics else []
        return self


class PaperItemOut(BaseModel):
    position: int
    marks: float
    question: QuestionOut


class PaperOut(BaseModel):
    id: int
    title: str
    set_label: str
    course_id: int | None
    course_code: str
    course_title: str
    total_marks: float
    duration_min: int | None
    created_at: datetime
    sibling_id: int | None  # the other set built together with this one
    items: list[PaperItemOut]
    difficulty: dict[str, int]
    topics: list[str]


class PaperSummary(BaseModel):
    id: int
    title: str
    set_label: str
    course_code: str
    total_marks: float
    questions: int
    duration_min: int | None
    created_at: datetime
    sibling_id: int | None


class SwapIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: int
    with_question_id: int | None = None  # None: the builder picks the best fit


# --- Practice quiz --------------------------------------------------------------------------------

class QuizStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: int
    count: int = Field(10, ge=3, le=20)
    topics: list[str] = Field(default_factory=list, max_length=10)
    difficulty: Difficulty | None = None
    use_ai: bool = True  # let the AI write extra MCQs when the bank has too few


class QuizQuestionOut(BaseModel):
    id: int
    body: str
    options: list[str]
    topics: list[str]
    difficulty: Difficulty
    unreviewed: bool  # written by the AI for this quiz, not yet checked by a teacher


class QuizResultOut(BaseModel):
    question_id: int
    chosen: str | None
    answer: str
    is_correct: bool
    explanation: str | None


class QuizAttemptOut(BaseModel):
    id: int
    course_id: int
    course_code: str
    course_title: str
    total: int
    score: int
    started_at: datetime
    finished_at: datetime | None
    topics: list[str]
    ai_added: int
    questions: list[QuizQuestionOut]
    results: list[QuizResultOut]  # empty until submitted
    explained_by_ai: bool = False


class QuizAnswerIn(BaseModel):
    question_id: int
    chosen: str | None = Field(None, max_length=1000)


class QuizSubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: list[QuizAnswerIn] = Field(max_length=50)


class QuizSummary(BaseModel):
    id: int
    course_code: str
    total: int
    score: int
    started_at: datetime
    finished_at: datetime | None
    topics: list[str]


class TopicStat(BaseModel):
    topic: str
    course_id: int
    course_code: str
    answered: int
    correct: int
    accuracy: float
    last_seen: datetime
    weak: bool
    bank_questions: int


class WeakTopicsOut(BaseModel):
    topics: list[TopicStat]
    quizzes: int
    answered: int
    accuracy: float | None
