"""Chatbot, knowledge base and chat insights."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

KB_CATEGORIES = ("academic", "exams", "attendance", "fees", "admission", "facilities", "portal", "general")
KBCategory = Literal["academic", "exams", "attendance", "fees", "admission", "facilities", "portal", "general"]


def _clean(v: str) -> str:
    v = v.replace("\r\n", "\n").strip()
    if not v:
        raise ValueError("can't be empty")
    return v


# --- Chat -------------------------------------------------------------------------------------------------------

class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: int | None = None

    _strip = field_validator("message")(_clean)


class ChatSourceOut(BaseModel):
    kind: str  # page | doc | notice
    label: str
    link: str | None = None
    doc_id: int | None = None
    snippet: str | None = None


class ChatMessageOut(BaseModel):
    id: int
    sender: Literal["user", "assistant"]
    content: str
    lang: str | None
    intent: str | None
    sources: list[ChatSourceOut]
    feedback: int
    by_ai: bool
    created_at: datetime


class ChatSessionOut(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    preview: str | None = None


class ChatSessionDetail(ChatSessionOut):
    messages: list[ChatMessageOut]


class SessionPatch(BaseModel):
    title: str = Field(min_length=1, max_length=150)

    _strip = field_validator("title")(_clean)


class FeedbackIn(BaseModel):
    value: Literal[-1, 0, 1]


class VectorStatus(BaseModel):
    enabled: bool
    ready: bool
    loading: bool
    chunks: int
    error: str | None
    model: str


class ChatStatus(BaseModel):
    ai: bool
    model: str | None
    vector: VectorStatus
    messages_per_hour: int
    suggestions: dict[str, list[str]]  # language -> example questions for this role


# --- Knowledge base ----------------------------------------------------------------------------------------------

class KnowledgeIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    category: KBCategory = "general"
    body: str = Field(min_length=20, max_length=300_000)
    source_name: str | None = Field(default=None, max_length=255)
    is_published: bool = True

    _strip = field_validator("title", "body")(_clean)


class KnowledgePatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    category: KBCategory | None = None
    body: str | None = Field(default=None, min_length=20, max_length=300_000)
    is_published: bool | None = None

    @field_validator("title", "body")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return None if v is None else _clean(v)


class KnowledgeOut(BaseModel):
    id: int
    title: str
    category: str
    source_name: str | None
    is_published: bool
    chunks: int
    chars: int
    author: str | None
    created_at: datetime
    updated_at: datetime


class KnowledgeDetail(KnowledgeOut):
    body: str


class ExtractOut(BaseModel):
    title: str
    body: str
    pages: int
    chars: int


class KBHitOut(BaseModel):
    chunk_id: int
    document_id: int
    title: str
    category: str
    heading: str | None
    content: str
    score: float
    via: str


class KBSearchOut(BaseModel):
    terms: list[str]
    hits: list[KBHitOut]
    vector: VectorStatus


class ReindexOut(BaseModel):
    added: int
    removed: int
    total: int
    vector: VectorStatus


# --- Insights -----------------------------------------------------------------------------------------------------

class CountRow(BaseModel):
    key: str
    count: int


class DayCount(BaseModel):
    day: date
    count: int


class ChatQA(BaseModel):
    message_id: int
    question: str
    answer: str
    intent: str | None
    lang: str | None
    role: str | None
    feedback: int
    created_at: datetime


class ChatInsights(BaseModel):
    questions: int
    sessions: int
    users: int
    ai_answers: int
    avg_latency_ms: int | None
    feedback_up: int
    feedback_down: int
    answered_rate: float | None
    by_intent: list[CountRow]
    by_lang: list[CountRow]
    by_role: list[CountRow]
    per_day: list[DayCount]
    unanswered: list[ChatQA]
    disliked: list[ChatQA]
