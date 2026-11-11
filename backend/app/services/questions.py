"""Question bank: create, edit, review, search, bookmarks, duplicate detection, and the AI
draft pipeline (generate new questions / extract questions from a past paper).

Visibility: students see approved questions only; teachers see approved ones plus their own
(any status); admins see everything. A teacher's new question waits for admin review.
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import re
from collections import Counter, defaultdict

from sqlalchemy import Select, and_, func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.ai.client import AIClient
from app.ai.prompts import EXTRACT_SYSTEM, GENERATE_SYSTEM, DraftSet
from app.models import (
    Course, CourseOffering, Question, QuestionBookmark, QuestionPaperItem, QuestionTag, Tag, TeacherProfile, User,
)
from app.models.enums import QuestionExamType, QuestionSource, QuestionType, ReviewStatus, RoleName
from app.schemas.admin import Page
from app.schemas.questions import (
    DraftOut, DraftsOut, Facets, GenerateIn, QuestionFields, QuestionIn, QuestionOut, QuestionPatch, SaveDraftsIn,
    SavedOut, SimilarRef, check_options, clean_topics,
)
from app.services.audit import record
from app.services.errors import Conflict, NotFound, ServiceError
from app.services.notify import admin_ids, notify

SIMILAR_AT = 0.82  # text similarity that counts as "probably the same question"
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_TEXT = 60_000


# --- Text helpers ------------------------------------------------------------------------------------

def normalise(body: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", body.lower()).split())


def content_hash(body: str) -> str:
    return hashlib.sha256(normalise(body).encode()).hexdigest()


def similar(db: Session, course_id: int, body: str, exclude_id: int | None = None, limit: int = 3) -> list[SimilarRef]:
    """Existing questions of the course whose text is nearly the same (rejected ones ignored)."""
    target = normalise(body)
    rows = db.execute(select(Question.id, Question.body).where(
        Question.course_id == course_id, Question.status != ReviewStatus.REJECTED,
        *([Question.id != exclude_id] if exclude_id else []))).all()
    out = []
    for qid, other in rows:
        m = difflib.SequenceMatcher(None, target, normalise(other), autojunk=False)
        if m.real_quick_ratio() < SIMILAR_AT or m.quick_ratio() < SIMILAR_AT:
            continue
        score = m.ratio()
        if score >= SIMILAR_AT:
            out.append(SimilarRef(id=qid, body=other[:200], score=round(score, 2)))
    return sorted(out, key=lambda s: -s.score)[:limit]


# --- Access -------------------------------------------------------------------------------------------

def role(user: User) -> str:
    return user.role_name


def teacher_courses(db: Session, teacher: User) -> set[int]:
    """Courses a teacher may add questions to: their department's, plus any they teach."""
    tp = db.get(TeacherProfile, teacher.id)
    dept = set(db.scalars(select(Course.id).where(Course.department_id == tp.department_id)).all()) if tp else set()
    taught = set(db.scalars(select(CourseOffering.course_id).where(CourseOffering.teacher_id == teacher.id)).all())
    return dept | taught


def require_course(db: Session, user: User, course_id: int) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise NotFound("Course not found.")
    if role(user) == RoleName.TEACHER.value and course_id not in teacher_courses(db, user):
        raise ServiceError("You can only add questions to your department's courses or courses you teach.",
                           status_code=403)
    return course


def get_question(db: Session, qid: int, viewer: User) -> Question:
    q = db.scalar(select(Question).where(Question.id == qid).options(selectinload(Question.tags)))
    if q is None or not can_see(viewer, q):
        raise NotFound("Question not found.")
    return q


def can_see(viewer: User, q: Question) -> bool:
    r = role(viewer)
    if r == RoleName.ADMIN.value or q.status == ReviewStatus.APPROVED:
        return True
    return r == RoleName.TEACHER.value and q.uploaded_by == viewer.id


def can_edit(viewer: User, q: Question) -> bool:
    if role(viewer) == RoleName.ADMIN.value:
        return True
    return role(viewer) == RoleName.TEACHER.value and q.uploaded_by == viewer.id and q.status != ReviewStatus.APPROVED


# --- Serialisation -------------------------------------------------------------------------------------

def to_out(db: Session, rows: list[Question], viewer: User | None = None, *, with_similar: bool = False
           ) -> list[QuestionOut]:
    if not rows:
        return []
    courses = {c.id: c for c in db.scalars(select(Course).where(Course.id.in_({q.course_id for q in rows}))).all()}
    uploader_ids = {q.uploaded_by for q in rows if q.uploaded_by}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(uploader_ids))).all()) if uploader_ids else {}
    marked: set[int] = set()
    if viewer is not None:
        marked = set(db.scalars(select(QuestionBookmark.question_id).where(
            QuestionBookmark.user_id == viewer.id, QuestionBookmark.question_id.in_([q.id for q in rows]))).all())
    out = []
    for q in rows:
        c = courses.get(q.course_id)
        out.append(QuestionOut(
            id=q.id, course_id=q.course_id, course_code=c.code if c else "?", course_title=c.title if c else "",
            exam_type=q.exam_type, exam_year=q.exam_year, q_type=q.q_type, body=q.body, options=q.options,
            answer=q.answer, solution=q.solution,
            marks=float(q.marks) if q.marks is not None else None, difficulty=q.difficulty, chapter=q.chapter,
            topics=sorted(t.name for t in q.tags), source=q.source, status=q.status,
            uploaded_by=names.get(q.uploaded_by), review_note=q.review_note, created_at=q.created_at,
            bookmarked=q.id in marked,
            similar=similar(db, q.course_id, q.body, exclude_id=q.id) if with_similar else [],
        ))
    return out


# --- Tags ------------------------------------------------------------------------------------------------

def tag_ids(db: Session, names: list[str]) -> list[int]:
    out = []
    for name in clean_topics(names):
        tag = db.scalar(select(Tag).where(func.lower(Tag.name) == name.lower()))
        if tag is None:
            tag = Tag(name=name)
            db.add(tag)
            db.flush()
        out.append(tag.id)
    return out


def set_topics(db: Session, q: Question, names: list[str]) -> None:
    db.query(QuestionTag).filter(QuestionTag.question_id == q.id).delete()
    for tid in tag_ids(db, names):
        db.add(QuestionTag(question_id=q.id, tag_id=tid))
    db.flush()
    db.expire(q, ["tags"])


# --- Create / edit / delete ----------------------------------------------------------------------------

def _new(db: Session, course_id: int, exam_type: QuestionExamType, exam_year: int | None, f: QuestionFields,
         actor: User | None, source: QuestionSource, status: ReviewStatus) -> Question:
    q = Question(course_id=course_id, exam_type=exam_type, exam_year=exam_year, q_type=f.q_type, body=f.body,
                 options=f.options, answer=f.answer, solution=f.solution, marks=f.marks, difficulty=f.difficulty,
                 chapter=f.chapter, source=source, status=status, uploaded_by=actor.id if actor else None,
                 reviewed_by=actor.id if actor and status == ReviewStatus.APPROVED else None,
                 content_hash=content_hash(f.body))
    db.add(q)
    db.flush()
    set_topics(db, q, f.topics)
    return q


def duplicate_of(db: Session, course_id: int, body: str, exclude_id: int | None = None) -> int | None:
    return db.scalar(select(Question.id).where(
        Question.course_id == course_id, Question.content_hash == content_hash(body),
        Question.status != ReviewStatus.REJECTED, *([Question.id != exclude_id] if exclude_id else [])).limit(1))


def initial_status(actor: User) -> ReviewStatus:
    return ReviewStatus.APPROVED if role(actor) == RoleName.ADMIN.value else ReviewStatus.PENDING


def create(db: Session, data: QuestionIn, actor: User, request=None) -> Question:
    require_course(db, actor, data.course_id)
    if (dup := duplicate_of(db, data.course_id, data.body)) is not None:
        raise Conflict(f"This question is already in the bank (#{dup}).")
    q = _new(db, data.course_id, data.exam_type, data.exam_year, data, actor, QuestionSource.MANUAL,
             initial_status(actor))
    record(db, actor, "create", "question", q.id, after={"label": q.body[:80], "status": q.status.value},
           request=request)
    if q.status == ReviewStatus.PENDING:
        _tell_admins(db, actor, 1, data.course_id)
    return q


def update(db: Session, q: Question, data: QuestionPatch, actor: User, request=None) -> None:
    if not can_edit(actor, q):
        raise ServiceError("You can edit your own questions until they're approved.", status_code=403)
    patch = data.model_dump(exclude_unset=True)
    current = {"q_type": q.q_type, "body": q.body, "options": q.options, "answer": q.answer,
               "solution": q.solution, "marks": float(q.marks) if q.marks is not None else None,
               "difficulty": q.difficulty, "chapter": q.chapter, "topics": [t.name for t in q.tags]}
    merged = {**current, **{k: v for k, v in patch.items() if k in current}}
    try:
        fields = QuestionFields(**merged)
    except ValueError as exc:
        raise ServiceError(_first_error(exc), status_code=422) from exc
    if (dup := duplicate_of(db, q.course_id, fields.body, exclude_id=q.id)) is not None:
        raise Conflict(f"Another question in the bank has the same text (#{dup}).")
    before = {"body": q.body[:80], "status": q.status.value}
    for k in ("q_type", "body", "options", "answer", "solution", "marks", "difficulty", "chapter"):
        setattr(q, k, getattr(fields, k))
    if "exam_type" in patch and patch["exam_type"] is not None:
        q.exam_type = patch["exam_type"]
    if "exam_year" in patch:
        q.exam_year = patch["exam_year"]
    q.content_hash = content_hash(fields.body)
    set_topics(db, q, fields.topics)
    if role(actor) != RoleName.ADMIN.value and q.status == ReviewStatus.REJECTED:
        q.status, q.review_note = ReviewStatus.PENDING, None  # resubmitted after changes
    record(db, actor, "update", "question", q.id, before=before,
           after={"body": q.body[:80], "status": q.status.value}, request=request)


def delete(db: Session, q: Question, actor: User, request=None) -> None:
    if not can_edit(actor, q):
        raise ServiceError("You can delete your own questions until they're approved.", status_code=403)
    used = db.scalar(select(func.count()).select_from(QuestionPaperItem).where(QuestionPaperItem.question_id == q.id))
    if used:
        raise Conflict(f"This question is used in {used} question paper(s). Reject it instead of deleting.")
    record(db, actor, "delete", "question", q.id, before={"label": q.body[:80]}, request=request)
    db.delete(q)


def _first_error(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        e = errors()[0]
        msg = str(e.get("msg", exc)).removeprefix("Value error, ")
        loc = ".".join(str(x) for x in e.get("loc", ()) if x != "__root__")
        return f"{loc}: {msg}" if loc and "options" not in msg and "answer" not in msg else msg
    return str(exc)


# --- Review --------------------------------------------------------------------------------------------

def review(db: Session, ids: list[int], status: str, note: str | None, actor: User, request=None) -> int:
    rows = db.scalars(select(Question).where(Question.id.in_(ids))).all()
    if not rows:
        raise NotFound("No such questions.")
    new = ReviewStatus(status)
    by_uploader: dict[int, int] = Counter()
    for q in rows:
        q.status, q.reviewed_by, q.review_note = new, actor.id, note
        if q.uploaded_by and q.uploaded_by != actor.id:
            by_uploader[q.uploaded_by] += 1
    for uid, n in by_uploader.items():
        verdict = "approved" if new == ReviewStatus.APPROVED else "sent back"
        notify(db, [uid], "question_review", f"{n} of your question{'s' if n > 1 else ''} {'was' if n == 1 else 'were'} {verdict}",
               note, "/teacher/questions?status=" + new.value)
    record(db, actor, status, "question", rows[0].id if len(rows) == 1 else None, request=request,
           after={"label": f"{len(rows)} question(s)", "note": note})
    return len(rows)


def _tell_admins(db: Session, actor: User, n: int, course_id: int) -> None:
    c = db.get(Course, course_id)
    notify(db, admin_ids(db), "question_review", f"{actor.full_name} added {n} question{'s' if n > 1 else ''} to review",
           f"{c.code} {c.title}" if c else None, "/admin/questions")


# --- Search ----------------------------------------------------------------------------------------------

def search_stmt(db: Session, viewer: User, *, course_id: int | None = None, exam_type: str | None = None,
                year: int | None = None, q_type: str | None = None, difficulty: str | None = None,
                topic: str | None = None, query: str | None = None, status: str | None = None,
                mine: bool = False, bookmarked: bool = False, source: str | None = None) -> Select:
    stmt = select(Question).options(selectinload(Question.tags))
    r = role(viewer)
    if r == RoleName.STUDENT.value:
        stmt = stmt.where(Question.status == ReviewStatus.APPROVED)
    elif r == RoleName.TEACHER.value:
        stmt = stmt.where(or_(Question.status == ReviewStatus.APPROVED, Question.uploaded_by == viewer.id))
    if status:
        stmt = stmt.where(Question.status == status)
    if mine:
        stmt = stmt.where(Question.uploaded_by == viewer.id)
    if course_id:
        stmt = stmt.where(Question.course_id == course_id)
    if exam_type:
        stmt = stmt.where(Question.exam_type == exam_type)
    if year:
        stmt = stmt.where(Question.exam_year == year)
    if q_type:
        stmt = stmt.where(Question.q_type == q_type)
    if difficulty:
        stmt = stmt.where(Question.difficulty == difficulty)
    if source:
        stmt = stmt.where(Question.source == source)
    if topic:
        stmt = stmt.where(Question.id.in_(select(QuestionTag.question_id).join(Tag, Tag.id == QuestionTag.tag_id)
                                          .where(func.lower(Tag.name) == topic.lower())))
    if bookmarked:
        stmt = stmt.where(Question.id.in_(select(QuestionBookmark.question_id)
                                          .where(QuestionBookmark.user_id == viewer.id)))
    order = [Question.exam_year.desc(), Question.id.desc()]
    if query and query.strip():
        cond, score = _text_match(db, query)
        stmt = stmt.where(cond)
        if score is not None:
            order = [score, *order]
    return stmt.order_by(*order)


def _text_match(db: Session, query: str):
    """FULLTEXT on MySQL/MariaDB (words of 3+ letters, all required, prefix match); LIKE for the
    rest and on SQLite. Returns (condition, "relevance DESC" ordering or None)."""
    words = [w for w in re.findall(r"[\w'-]+", query) if w][:8]
    if not words:
        return text("1=1"), None
    long = [w for w in words if len(w) >= 3]
    short = [w for w in words if len(w) < 3]
    likes = [or_(Question.body.ilike(f"%{w}%"), Question.chapter.ilike(f"%{w}%")) for w in short]
    if db.get_bind().dialect.name in ("mysql", "mariadb") and long:
        stems = [re.sub(r"[^\w]", "", w) for w in long]
        boolean = " ".join(f"+{s}*" for s in stems if s)
        match = text("MATCH (questions.body, questions.chapter) AGAINST (:ftq IN BOOLEAN MODE)").bindparams(ftq=boolean)
        score = text("MATCH (questions.body, questions.chapter) AGAINST (:ftq2 IN BOOLEAN MODE) DESC").bindparams(ftq2=boolean)
        return and_(match, *likes), score
    likes += [or_(Question.body.ilike(f"%{w}%"), Question.chapter.ilike(f"%{w}%")) for w in long]
    return and_(*likes), None


def page(db: Session, stmt: Select, viewer: User, page_no: int, size: int) -> Page[QuestionOut]:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(db.scalars(stmt.limit(size).offset((page_no - 1) * size)).unique().all())
    return Page(items=to_out(db, rows, viewer), total=total, page=page_no, page_size=size)


def facets(db: Session, viewer: User, course_id: int | None) -> Facets:
    base = search_stmt(db, viewer, course_id=course_id).with_only_columns(Question.id).order_by(None)
    ids = select(base.subquery().c.id)
    years = sorted({y for y in db.scalars(select(Question.exam_year).where(Question.id.in_(ids))).all() if y},
                   reverse=True)
    topics = db.execute(select(Tag.name, func.count()).join(QuestionTag, QuestionTag.tag_id == Tag.id)
                        .where(QuestionTag.question_id.in_(ids)).group_by(Tag.name)
                        .order_by(func.count().desc(), Tag.name)).all()
    chapters = sorted({c for c in db.scalars(select(Question.chapter).where(Question.id.in_(ids))).all() if c})
    counts = dict(db.execute(select(Question.q_type, func.count()).where(Question.id.in_(ids))
                             .group_by(Question.q_type)).all())
    return Facets(years=years, topics=[{"name": n, "count": c} for n, c in topics[:60]], chapters=chapters,
                  counts={k.value if hasattr(k, "value") else str(k): v for k, v in counts.items()})


def toggle_bookmark(db: Session, viewer: User, q: Question) -> bool:
    row = db.get(QuestionBookmark, (viewer.id, q.id))
    if row:
        db.delete(row)
        return False
    db.add(QuestionBookmark(user_id=viewer.id, question_id=q.id))
    return True


# --- AI drafts -----------------------------------------------------------------------------------------

def _examples(db: Session, course_id: int, topic: str, q_type: QuestionType | None, limit: int = 8) -> list[Question]:
    """Approved questions of the course, topic matches first: style examples, and what to avoid repeating."""
    on_topic = select(Question).where(
        Question.course_id == course_id, Question.status == ReviewStatus.APPROVED,
        or_(Question.chapter.ilike(f"%{topic}%"), Question.body.ilike(f"%{topic}%"),
            Question.id.in_(select(QuestionTag.question_id).join(Tag, Tag.id == QuestionTag.tag_id)
                            .where(func.lower(Tag.name).like(f"%{topic.lower()}%"))))
    ).order_by(Question.id.desc()).limit(limit)
    rows = list(db.scalars(on_topic).all())
    if len(rows) < 4:
        more = db.scalars(select(Question).where(
            Question.course_id == course_id, Question.status == ReviewStatus.APPROVED,
            *([Question.q_type == q_type] if q_type else []), Question.id.notin_([r.id for r in rows] or [0]))
            .order_by(Question.id.desc()).limit(4 - len(rows))).all()
        rows += list(more)
    return rows


def _example_text(rows: list[Question]) -> str:
    if not rows:
        return "(The bank has no questions for this course yet.)"
    parts = []
    for q in rows:
        line = f"- [{q.q_type.value}, {q.difficulty.value}{f', {float(q.marks):g} marks' if q.marks else ''}] {q.body}"
        if q.options:
            line += " Options: " + " | ".join(q.options)
        parts.append(line)
    return "\n".join(parts)


def to_drafts(db: Session, course_id: int, drafts: DraftSet, *, want_type: QuestionType | None = None,
              default_marks: float | None = None) -> list[DraftOut]:
    out = []
    seen: set[str] = set()
    for d in drafts.questions:
        problems = []
        q_type = QuestionType(d.q_type)
        if want_type and q_type != want_type:
            problems.append(f"Asked for {want_type.value.upper()} but got {q_type.value.upper()}.")
        marks = d.marks if d.marks is not None else default_marks
        fields = None
        try:
            fields = QuestionFields(q_type=q_type, body=d.body or "-----", options=d.options or None,
                                    answer=d.answer, solution=d.solution, marks=marks, difficulty=d.difficulty,
                                    chapter=d.chapter, topics=d.topics)
        except ValueError as exc:
            problems.append(_first_error(exc))
        key = normalise(d.body)
        if key in seen:
            problems.append("Same as another draft above.")
        seen.add(key)
        dup = duplicate_of(db, course_id, d.body) if d.body else None
        if dup:
            problems.append(f"Already in the bank (#{dup}).")
        out.append(DraftOut(
            q_type=q_type, body=d.body.strip(), options=fields.options if fields else (d.options or None),
            answer=fields.answer if fields else (d.answer or None), solution=(d.solution or "").strip() or None,
            marks=marks, difficulty=d.difficulty, chapter=(d.chapter or "").strip() or None,
            topics=clean_topics(d.topics), problems=problems,
            similar=[] if dup else similar(db, course_id, d.body)))
    return out


def generate_drafts(db: Session, data: GenerateIn, actor: User, ai: AIClient, request=None) -> DraftsOut:
    course = require_course(db, actor, data.course_id)
    examples = _examples(db, course.id, data.topic, data.q_type)
    request_text = (
        f"Course: {course.code} {course.title}\n"
        f"Topic: {data.topic}\n"
        + (f"Chapter: {data.chapter}\n" if data.chapter else "")
        + f"Question type: {data.q_type.value.upper()}\n"
        f"Difficulty: {data.difficulty.value}\n"
        f"How many: {data.count}\n"
        + (f"Marks for each question: {data.marks:g}\n" if data.marks else "")
        + f"Language: {'Bangla (technical terms in English)' if data.language == 'bn' else 'English'}\n"
        + (f"\nThe teacher's instructions (follow them where they don't conflict with the rules):\n{data.notes}\n"
           if data.notes else "")
        + f"\nExisting questions from this course's bank (style reference; don't repeat them):\n{_example_text(examples)}"
    )
    result, usage = ai.structured(system=GENERATE_SYSTEM, content=request_text, output=DraftSet, effort="medium")
    drafts = to_drafts(db, course.id, result, want_type=data.q_type, default_marks=data.marks)[: data.count + 2]
    record(db, actor, "ai_generate", "question", None, request=request,
           after={"label": f"{course.code}: {data.topic}", "type": data.q_type.value, "drafts": len(drafts),
                  "tokens": usage.input_tokens + usage.output_tokens})
    return DraftsOut(drafts=drafts, model=usage.model, input_tokens=usage.input_tokens,
                     output_tokens=usage.output_tokens, seconds=usage.seconds)


def extract_drafts(db: Session, course_id: int, actor: User, ai: AIClient, *, text_in: str | None = None,
                   pdf: bytes | None = None, request=None) -> DraftsOut:
    course = require_course(db, actor, course_id)
    if not text_in and not pdf:
        raise ServiceError("Paste the questions or choose a PDF.", status_code=422)
    content: list[dict] = []
    if pdf is not None:
        if len(pdf) > MAX_PDF_BYTES:
            raise ServiceError("The PDF is larger than 10 MB. Split it or paste the text instead.", status_code=413)
        if not pdf.startswith(b"%PDF"):
            raise ServiceError("That file isn't a PDF.", status_code=422)
        content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                       "data": base64.b64encode(pdf).decode()}})
    if text_in:
        if len(text_in) > MAX_TEXT:
            raise ServiceError(f"The text is too long ({len(text_in):,} characters). Paste at most {MAX_TEXT:,}.",
                               status_code=413)
        content.append({"type": "text", "text": f"Exam paper text:\n\n{text_in}"})
    content.append({"type": "text", "text": f"Course: {course.code} {course.title}. Extract every question."})
    result, usage = ai.structured(system=EXTRACT_SYSTEM, content=content, output=DraftSet, effort="medium")
    drafts = to_drafts(db, course.id, result)
    record(db, actor, "ai_extract", "question", None, request=request,
           after={"label": f"{course.code} past paper", "drafts": len(drafts), "pdf": pdf is not None,
                  "tokens": usage.input_tokens + usage.output_tokens})
    return DraftsOut(drafts=drafts, model=usage.model, input_tokens=usage.input_tokens,
                     output_tokens=usage.output_tokens, seconds=usage.seconds)


def save_drafts(db: Session, data: SaveDraftsIn, actor: User, request=None) -> SavedOut:
    require_course(db, actor, data.course_id)
    source = QuestionSource.AI if data.source == "ai" else QuestionSource.UPLOAD
    status = initial_status(actor)
    ids, skipped = [], 0
    for f in data.questions:
        if duplicate_of(db, data.course_id, f.body) is not None:
            skipped += 1
            continue
        ids.append(_new(db, data.course_id, data.exam_type, data.exam_year, f, actor, source, status).id)
    if ids:
        record(db, actor, "create", "question", ids[0], request=request,
               after={"label": f"{len(ids)} {source.value} question(s)", "status": status.value})
        if status == ReviewStatus.PENDING:
            _tell_admins(db, actor, len(ids), data.course_id)
    return SavedOut(saved=len(ids), skipped_duplicates=skipped, ids=ids)


def course_choices(db: Session, viewer: User):
    """Courses for the filters: a teacher's courses, everything for admins, enrolled for students."""
    from app.schemas.questions import CourseChoice
    r = role(viewer)
    if r == RoleName.TEACHER.value:
        ids = teacher_courses(db, viewer)
        stmt = select(Course).where(Course.id.in_(ids))
    elif r == RoleName.STUDENT.value:
        from app.models import Enrollment
        stmt = select(Course).where(Course.id.in_(
            select(CourseOffering.course_id).join(Enrollment, Enrollment.offering_id == CourseOffering.id)
            .where(Enrollment.student_id == viewer.id)))
    else:
        stmt = select(Course)
    courses = db.scalars(stmt.order_by(Course.code)).all()
    counts: dict[int, Counter] = defaultdict(Counter)
    for cid, qt in db.execute(select(Question.course_id, Question.q_type).where(
            Question.status == ReviewStatus.APPROVED, Question.course_id.in_([c.id for c in courses] or [0]))).all():
        counts[cid]["all"] += 1
        if qt == QuestionType.MCQ:
            counts[cid]["mcq"] += 1
    return [CourseChoice(id=c.id, code=c.code, title=c.title, approved=counts[c.id]["all"], mcq=counts[c.id]["mcq"])
            for c in courses]

