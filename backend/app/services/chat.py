"""Chatbot service: sessions, the question pipeline and the answer stream.

Pipeline per message: rate limit -> language + intent (rule-based, `classify`) -> follow-up
resolution from the previous question in the session -> live data and document lookups for the
user (`facts.gather`) -> answer. With an API key, Claude writes the answer from those facts and
streams it; without one (or if Claude fails), the facts themselves are the answer, worded in
the user's language. Both questions and answers are logged in `chat_logs` for insights.
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.chatbot.facts import Ctx, Facts, gather
from app.ai.chatbot.intents import KNOWLEDGE, SOCIAL_INTENTS, Catalog, Entities, classify, now_local
from app.ai.chatbot.phrases import EXAMPLES, THANKS, WEEKDAY_FULL_EN, greeting, help_text, t
from app.ai.chatbot.prompts import CHAT_SYSTEM, user_turn
from app.ai.client import StreamEnd, ai_enabled, get_ai, model_name
from app.core.config import get_settings
from app.core.rate_limit import RateLimiter
from app.db.base import utcnow
from app.models import ChatLog, ChatSession, Role, User
from app.models.enums import ChatLang, ChatSender, RoleName
from app.schemas.chat import (
    ChatInsights, ChatMessageOut, ChatQA, ChatSessionDetail, ChatSessionOut, ChatSourceOut, CountRow, DayCount,
)
from app.services.errors import NotFound, ServiceError

log = logging.getLogger("siu.chat")
limiter = RateLimiter(limit=get_settings().chat_messages_per_hour, window_seconds=3600)
HISTORY_MESSAGES = 6
# Intents that can be about one course, and which ones share a topic (for carrying details over).
COURSE_AWARE = {"exam_schedule", "exam_seat", "course_teacher", "class_schedule", "next_class", "weak_topics",
                "attendance"}
FAMILY = {"exam_schedule": "exam", "exam_seat": "exam", "invigilation": "exam", "class_schedule": "class",
          "next_class": "class", "course_teacher": "course", "course_info": "course", "free_room": "room"}

# --- Catalog (names the classifier can recognise), cached briefly ----------------------------------------------

_catalog: tuple[float, int, Catalog] | None = None


def catalog(db: Session) -> Catalog:
    """Course titles, teacher names/aliases and room codes. Rebuilt every minute (they change rarely)."""
    global _catalog
    from app.models import Course, Room, TeacherProfile
    key = id(db.get_bind())
    if _catalog is not None and _catalog[1] == key and time.monotonic() - _catalog[0] < 60:
        return _catalog[2]
    courses = dict(db.execute(select(Course.code, Course.title)).all())
    teachers: dict[int, list[str]] = {}
    for uid, name, name_bn, aliases in db.execute(
            select(User.id, User.full_name, User.full_name_bn, TeacherProfile.aliases)
            .join(TeacherProfile, TeacherProfile.user_id == User.id).where(User.is_active.is_(True))).all():
        teachers[uid] = [n for n in [name, name_bn, *(aliases or [])] if n]
    rooms = list(db.scalars(select(Room.code).where(Room.is_active.is_(True))).all())
    cat = Catalog(courses=courses, teachers=teachers, rooms=rooms)
    _catalog = (time.monotonic(), key, cat)
    return cat


def reset_catalog() -> None:
    global _catalog
    _catalog = None


# --- Sessions and messages ----------------------------------------------------------------------------------

def _parse_meta(entry: ChatLog) -> dict | None:
    for s in entry.sources or []:
        if s.get("kind") == "parse":
            return s
    return None


def _answer_meta(entry: ChatLog) -> dict:
    for s in entry.sources or []:
        if s.get("kind") == "meta":
            return s
    return {}


def message_out(entry: ChatLog) -> ChatMessageOut:
    public = [ChatSourceOut(**{k: v for k, v in s.items() if k in ChatSourceOut.model_fields})
              for s in entry.sources or [] if s.get("kind") in ("page", "doc", "notice")]
    return ChatMessageOut(id=entry.id, sender=entry.sender.value, content=entry.content,
                          lang=entry.lang.value if entry.lang else None, intent=entry.intent, sources=public,
                          feedback=entry.feedback or 0, by_ai=bool(_answer_meta(entry).get("ai")),
                          created_at=entry.created_at)


def get_session(db: Session, user: User, session_id: int) -> ChatSession:
    s = db.get(ChatSession, session_id)
    if s is None or s.user_id != user.id:
        raise NotFound("Conversation not found.")
    return s


def list_sessions(db: Session, user: User, limit: int = 50) -> list[ChatSessionOut]:
    rows = db.scalars(select(ChatSession).where(ChatSession.user_id == user.id)
                      .order_by(ChatSession.updated_at.desc(), ChatSession.id.desc()).limit(limit)).all()
    previews = {}
    if rows:
        last_ids = db.execute(select(ChatLog.session_id, func.max(ChatLog.id)).where(
            ChatLog.session_id.in_([r.id for r in rows])).group_by(ChatLog.session_id)).all()
        texts = dict(db.execute(select(ChatLog.id, ChatLog.content).where(
            ChatLog.id.in_([i for _, i in last_ids]))).all())
        previews = {sid: texts.get(mid) for sid, mid in last_ids}
    return [ChatSessionOut(id=r.id, title=r.title or "Conversation", created_at=r.created_at, updated_at=r.updated_at,
                           preview=_plain(previews.get(r.id) or "")[:120] or None) for r in rows]


def _plain(text: str) -> str:
    """One line of text without Markdown marks, for conversation previews."""
    return " ".join(re.sub(r"[*`#]+|^\s*[-•]\s+", "", line) for line in text.splitlines()).strip()


def session_detail(db: Session, s: ChatSession) -> ChatSessionDetail:
    logs = db.scalars(select(ChatLog).where(ChatLog.session_id == s.id).order_by(ChatLog.id)).all()
    return ChatSessionDetail(id=s.id, title=s.title or "Conversation", created_at=s.created_at,
                             updated_at=s.updated_at, messages=[message_out(x) for x in logs])


def set_feedback(db: Session, user: User, message_id: int, value: int) -> ChatMessageOut:
    entry = db.get(ChatLog, message_id)
    if entry is None or entry.sender != ChatSender.ASSISTANT or get_session(db, user, entry.session_id) is None:
        raise NotFound("Message not found.")
    entry.feedback = value
    db.flush()
    return message_out(entry)


# --- The question pipeline ----------------------------------------------------------------------------------

@dataclass
class Turn:
    """Everything the answer stream needs, as plain values: the request's database session
    is closed before a streamed response body is sent, so no ORM objects cross over."""
    session_id: int
    title: str
    question: ChatMessageOut
    lang: ChatLang
    intents: list[str]
    entities: Entities
    facts: list[Facts]
    history: list[tuple[str, str]]  # (role, text), oldest first
    profile: str
    now: datetime
    first_name: str
    role: str
    started: float = field(default_factory=time.perf_counter)


def _profile(user: User, ctx: Ctx) -> str:
    sem = ctx.semester.name if ctx.semester else "no current semester"
    if user.role_name == RoleName.STUDENT and (sp := user.student_profile):
        b = sp.section.batch
        return (f"{user.full_name}, student {sp.student_no}, section {sp.section.label}, "
                f"{b.department.code} department, semester {sem}")
    if user.role_name == RoleName.TEACHER and (tp := user.teacher_profile):
        return f"{user.full_name}, {tp.designation}, {tp.department.code} department (teacher), semester {sem}"
    return f"{user.full_name}, admin (academic office), semester {sem}"


def _resolve(parsed, previous: ChatLog | None) -> tuple[list[str], Entities]:
    """A follow-up ("and tomorrow?", "CSE-303?") continues the previous question's topic."""
    ents = parsed.entities
    meta = _parse_meta(previous) if previous is not None else None
    if not parsed.follow_up:
        # A short question that names no course or day ("seat?", "teacher ke?") is about the
        # course (and, for the same topic, the day) of the previous question.
        if meta and len(parsed.text.split()) <= 4 and not ents.any() and parsed.intent in COURSE_AWARE:
            prev = Entities.from_dict(meta.get("entities"))
            same_topic = FAMILY.get(parsed.intent) == FAMILY.get((meta.get("intents") or [""])[0])
            ents = Entities(courses=prev.courses, day=prev.day if same_topic else None,
                            week=prev.week if same_topic else False, lab=ents.lab, all=ents.all)
        return parsed.intents, ents
    prev_intents = [i for i in (meta or {}).get("intents", []) if i not in SOCIAL_INTENTS and i != KNOWLEDGE]
    if prev_intents:
        return prev_intents, ents.merged_over(Entities.from_dict(meta.get("entities")))
    if ents.rooms:
        return ["free_room"], ents
    if ents.courses and not (ents.day or ents.week or ents.now or ents.at):
        return ["course_info"], ents
    if ents.teachers and not (ents.day or ents.week):
        return ["course_teacher"], ents
    return ["class_schedule"], ents


def prepare(db: Session, user: User, message: str, session_id: int | None) -> Turn:
    ok, wait = limiter.hit(f"chat:{user.id}")
    if not ok:
        raise ServiceError(f"You've reached the chat limit for this hour. Try again in {wait // 60 + 1} minutes.",
                           status_code=429)
    if session_id is not None:
        session = get_session(db, user, session_id)
    else:
        session = ChatSession(user_id=user.id, title=_title(message))
        db.add(session)
        db.flush()
    previous = db.scalar(select(ChatLog).where(ChatLog.session_id == session.id, ChatLog.sender == ChatSender.USER)
                         .order_by(ChatLog.id.desc()).limit(1))
    history = list(reversed(db.scalars(select(ChatLog).where(ChatLog.session_id == session.id)
                                       .order_by(ChatLog.id.desc()).limit(HISTORY_MESSAGES)).all()))
    now = now_local()
    parsed = classify(message, today=now.date(), catalog=catalog(db))
    intents, ents = _resolve(parsed, previous)
    ctx = Ctx(db, user, parsed.lang, now)
    facts = [] if intents[0] in SOCIAL_INTENTS else gather(ctx, intents, ents, message)
    question = ChatLog(session_id=session.id, sender=ChatSender.USER, content=message, lang=parsed.lang,
                       intent=intents[0], sources=[{"kind": "parse", "intents": intents, "entities": ents.as_dict(),
                                                    "confidence": round(parsed.confidence, 2),
                                                    "follow_up": parsed.follow_up}])
    db.add(question)
    session.updated_at = utcnow()
    db.flush()
    profile = _profile(user, ctx)
    db.commit()
    db.refresh(question)  # load the server-set created_at while the session is open
    return Turn(session.id, session.title or "Conversation", message_out(question), parsed.lang, intents, ents, facts,
                [("user" if h.sender == ChatSender.USER else "assistant", h.content) for h in history], profile, now,
                user.full_name.split()[0], user.role_name)


def _title(message: str) -> str:
    one_line = " ".join(message.split())
    return one_line if len(one_line) <= 60 else one_line[:57].rstrip() + "…"


def template_answer(turn: Turn) -> str:
    """The reply without AI: social phrases, or the facts worded in the user's language."""
    lang, intent = turn.lang, turn.intents[0]
    if intent == "greeting":
        return greeting(turn.first_name, turn.role, lang)
    if intent == "thanks":
        return THANKS[lang]
    if intent == "help":
        return help_text(turn.role, lang)
    blocks = []
    for f in turn.facts:
        if f.intent == KNOWLEDGE and f.hits:
            # The two best excerpts read better than four; list the other documents.
            parts, shown = [], set()
            for h in f.hits[:2]:
                body = h.content if len(h.content) <= 700 else h.content[:700].rsplit(" ", 1)[0] + "…"
                where = f"{h.title} · {h.heading}" if h.heading and h.heading != h.title else h.title
                parts.append(f"**{where}**\n{body}")
                shown.add(h.document_id)
            text = "\n\n".join(parts)
            others = [s.label for s in f.sources if s.doc_id not in shown]
            if others:
                text += "\n\n" + t("kb_more", lang, titles=", ".join(others))
            blocks.append(text)
        else:
            blocks.append(f.text())
    return "\n\n".join(b for b in blocks if b) or t("kb_none", lang)


def _claude_messages(turn: Turn) -> list[dict]:
    """Earlier turns as plain text, then this question with its context. Roles must alternate
    and start with the user."""
    msgs: list[dict] = []
    for role, text in turn.history:
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"] += "\n\n" + text
        else:
            msgs.append({"role": role, "content": text})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    now = turn.now
    now_text = f"{WEEKDAY_FULL_EN[now.weekday()]} {now:%d %B %Y}, {now:%H:%M}"
    content = user_turn(turn.question.content, turn.lang, turn.profile, now_text, [f.text() for f in turn.facts])
    if msgs and msgs[-1]["role"] == "user":
        msgs.append({"role": "assistant", "content": "(no answer was given)"})
    msgs.append({"role": "user", "content": content})
    return msgs


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def stream_answer(db: Session, turn: Turn) -> Iterator[str]:
    """Server-sent events: start, delta* (text pieces), optional replace (full text that
    supersedes the deltas), done (the saved message) or error."""
    try:
        yield sse("start", {"session_id": turn.session_id, "title": turn.title,
                            "question": turn.question.model_dump(mode="json"),
                            "intents": turn.intents, "lang": turn.lang.value})
        template = template_answer(turn)
        social = turn.intents[0] in SOCIAL_INTENTS
        text, usage, by_ai = template, None, False
        if social or not ai_enabled():
            yield sse("delta", {"text": template})
        else:
            parts: list[str] = []
            try:
                stop = None
                for item in get_ai(None).stream_text(system=CHAT_SYSTEM, messages=_claude_messages(turn),
                                                     effort="low", max_tokens=1500):
                    if isinstance(item, StreamEnd):
                        usage, stop = item.usage, item.stop_reason
                    else:
                        parts.append(item)
                        yield sse("delta", {"text": item})
                text = "".join(parts).strip()
                if not text:
                    raise ServiceError("The AI returned an empty answer.", status_code=502)
                if stop == "max_tokens":
                    text += " …"
                by_ai = True
            except ServiceError as exc:
                log.warning("Chat answer fell back to the template: %s", exc.message)
                text = template + "\n\n" + t("ai_failed", turn.lang)
                yield sse("replace", {"text": text})
        found = all(f.found for f in turn.facts) if turn.facts else social
        sources = [s.as_dict() for f in turn.facts for s in f.sources]
        seen, unique = set(), []
        for s in sources:
            key = (s["kind"], s["label"])
            if key not in seen:
                seen.add(key)
                unique.append(s)
        answer = ChatLog(session_id=turn.session_id, sender=ChatSender.ASSISTANT, content=text, lang=turn.lang,
                         intent=turn.intents[0], sources=unique + [{"kind": "meta", "ai": by_ai, "found": found}],
                         tokens_in=usage.input_tokens if usage else None,
                         tokens_out=usage.output_tokens if usage else None,
                         latency_ms=int((time.perf_counter() - turn.started) * 1000))
        db.add(answer)
        db.get(ChatSession, turn.session_id).updated_at = utcnow()
        db.commit()
        db.refresh(answer)
        yield sse("done", {"message": message_out(answer).model_dump(mode="json")})
    except Exception as exc:  # noqa: BLE001 - the stream must end with an event the UI understands
        log.exception("Chat stream failed")
        db.rollback()
        detail = exc.message if isinstance(exc, ServiceError) else "Something went wrong while answering."
        yield sse("error", {"detail": detail})
    finally:
        db.close()


# --- Status and insights ------------------------------------------------------------------------------------------

def suggestions(role: str) -> dict[str, list[str]]:
    return {lang.value: qs for lang, qs in EXAMPLES[role].items()}


def status_model() -> str | None:
    return model_name() if ai_enabled() else None


def insights(db: Session, days: int = 14) -> ChatInsights:
    user_q = select(ChatLog).where(ChatLog.sender == ChatSender.USER)
    questions = db.scalar(select(func.count()).select_from(user_q.subquery())) or 0
    sessions = db.scalar(select(func.count(ChatSession.id))) or 0
    users = db.scalar(select(func.count(func.distinct(ChatSession.user_id)))) or 0
    ai_answers = db.scalar(select(func.count(ChatLog.id)).where(ChatLog.sender == ChatSender.ASSISTANT,
                                                                ChatLog.tokens_out.is_not(None))) or 0
    latency = db.scalar(select(func.avg(ChatLog.latency_ms)).where(ChatLog.sender == ChatSender.ASSISTANT))
    up = db.scalar(select(func.count(ChatLog.id)).where(ChatLog.feedback == 1)) or 0
    down = db.scalar(select(func.count(ChatLog.id)).where(ChatLog.feedback == -1)) or 0

    def counts(col):
        rows = db.execute(select(col, func.count(ChatLog.id)).where(ChatLog.sender == ChatSender.USER)
                          .group_by(col).order_by(func.count(ChatLog.id).desc())).all()
        return [CountRow(key=(k.value if hasattr(k, "value") else str(k)) if k is not None else "unknown", count=n)
                for k, n in rows]

    by_role = [CountRow(key=r, count=n) for r, n in db.execute(
        select(Role.name, func.count(ChatLog.id)).join(ChatSession, ChatSession.id == ChatLog.session_id)
        .join(User, User.id == ChatSession.user_id).join(Role, Role.id == User.role_id)
        .where(ChatLog.sender == ChatSender.USER).group_by(Role.name)).all()]
    # created_at is stamped by the database (CURRENT_TIMESTAMP), so "today" comes from the
    # database too: XAMPP's MariaDB uses local time, SQLite uses UTC.
    today = db.scalar(select(func.current_date()))
    today = date.fromisoformat(today) if isinstance(today, str) else today
    first = today - timedelta(days=days - 1)
    day_col = func.date(ChatLog.created_at)
    per_day_rows = {(date.fromisoformat(k) if isinstance(k, str) else k): n for k, n in db.execute(
        select(day_col, func.count(ChatLog.id)).where(
            ChatLog.sender == ChatSender.USER, ChatLog.created_at >= datetime.combine(first, datetime.min.time()))
        .group_by(day_col)).all()}
    per_day = [DayCount(day=first + timedelta(days=i), count=int(per_day_rows.get(first + timedelta(days=i), 0)))
               for i in range(days)]

    recent = db.scalars(select(ChatLog).where(ChatLog.sender == ChatSender.ASSISTANT)
                        .order_by(ChatLog.id.desc()).limit(400)).all()
    unanswered = [a for a in recent if _answer_meta(a).get("found") is False]
    disliked = [a for a in recent if a.feedback == -1]
    rate = (1 - len(unanswered) / len(recent)) if recent else None
    return ChatInsights(
        questions=questions, sessions=sessions, users=users, ai_answers=ai_answers,
        avg_latency_ms=int(latency) if latency is not None else None, feedback_up=up, feedback_down=down,
        answered_rate=round(rate, 3) if rate is not None else None,
        by_intent=counts(ChatLog.intent), by_lang=counts(ChatLog.lang), by_role=by_role, per_day=per_day,
        unanswered=_pairs(db, unanswered[:15]), disliked=_pairs(db, disliked[:15]))


def _pairs(db: Session, answers: list[ChatLog]) -> list[ChatQA]:
    out = []
    for a in answers:
        q = db.scalar(select(ChatLog).where(ChatLog.session_id == a.session_id, ChatLog.sender == ChatSender.USER,
                                            ChatLog.id < a.id).order_by(ChatLog.id.desc()).limit(1))
        role = db.scalar(select(Role.name).join(User, User.role_id == Role.id)
                         .join(ChatSession, ChatSession.user_id == User.id).where(ChatSession.id == a.session_id))
        out.append(ChatQA(message_id=a.id, question=q.content if q else "", answer=_plain(a.content), intent=a.intent,
                          lang=a.lang.value if a.lang else None, role=role, feedback=a.feedback or 0,
                          created_at=a.created_at))
    return out
