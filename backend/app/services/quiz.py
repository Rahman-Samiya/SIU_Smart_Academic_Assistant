"""Practice quizzes (MCQ) from the question bank, with AI help, and weak-topic tracking.

- Questions come from the course's approved MCQs, favouring ones the student hasn't yet got right
  and topics they are weak in. When the bank runs short, the AI writes the rest (saved to the bank
  as unreviewed practice questions, so teachers can check them later).
- After submitting, every wrong answer gets an explanation: from the AI when it's configured,
  otherwise the stored solution. Explanations never block the result.
"""
from __future__ import annotations

import logging
import random
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.ai.client import ai_enabled, get_ai
from app.ai.prompts import EXPLAIN_SYSTEM, GENERATE_SYSTEM, DraftSet, ExplanationSet
from app.db.base import utcnow
from app.models import Course, CourseOffering, Enrollment, Question, QuestionTag, QuizAnswer, QuizAttempt, Tag, User
from app.models.enums import Difficulty, QuestionExamType, QuestionSource, QuestionType, ReviewStatus
from app.schemas.questions import (
    QuestionFields, QuizAttemptOut, QuizQuestionOut, QuizResultOut, QuizStartIn, QuizSubmitIn, QuizSummary, TopicStat, WeakTopicsOut,
)
from app.services.errors import Conflict, NotFound, ServiceError
from app.services.questions import _example_text, _examples, _new, to_drafts

log = logging.getLogger("siu.quiz")
WEAK_BELOW = 0.6  # accuracy under this, with at least WEAK_MIN answers, marks a weak topic
WEAK_MIN = 3


def _topics_of(q: Question) -> list[str]:
    names = [t.name for t in q.tags]
    return names or ([q.chapter] if q.chapter else ["General"])


def enrolled_course_ids(db: Session, student: User) -> set[int]:
    return set(db.scalars(select(CourseOffering.course_id).join(Enrollment, Enrollment.offering_id == CourseOffering.id)
                          .where(Enrollment.student_id == student.id)).all())


# --- Start ----------------------------------------------------------------------------------------------

def start(db: Session, student: User, data: QuizStartIn) -> QuizAttempt:
    course = db.get(Course, data.course_id)
    if course is None or course.id not in enrolled_course_ids(db, student):
        raise NotFound("You aren't enrolled in that course.")
    wanted = {t.lower() for t in data.topics}
    stmt = select(Question).options(selectinload(Question.tags)).where(
        Question.course_id == course.id, Question.q_type == QuestionType.MCQ, Question.status == ReviewStatus.APPROVED)
    if data.difficulty:
        stmt = stmt.where(Question.difficulty == data.difficulty)
    pool = [q for q in db.scalars(stmt).all() if not wanted or {t.lower() for t in _topics_of(q)} & wanted]

    # Prefer what the student hasn't mastered: never answered correctly, weak topics first.
    right = set(db.scalars(select(QuizAnswer.question_id).join(QuizAttempt, QuizAttempt.id == QuizAnswer.attempt_id)
                           .where(QuizAttempt.student_id == student.id, QuizAnswer.is_correct.is_(True))).all())
    weak = {t.topic.lower() for t in weak_topics(db, student).topics if t.weak and t.course_id == course.id}
    rng = random.Random()
    rng.shuffle(pool)
    pool.sort(key=lambda q: (q.id in right, not ({t.lower() for t in _topics_of(q)} & weak)))
    chosen = pool[: data.count]

    ai_added = 0
    missing = data.count - len(chosen)
    if missing > 0 and data.use_ai and ai_enabled():
        try:
            chosen += _ai_questions(db, student, course, data, missing)
            ai_added = len(chosen) - (data.count - missing)
        except ServiceError as exc:
            log.warning("AI couldn't add quiz questions: %s", exc.message)
    if len(chosen) < 3:
        hint = "" if ai_enabled() else " (AI question writing isn't set up on this server)"
        raise ServiceError(f"Not enough practice questions for {course.code}"
                           f"{' on those topics' if wanted else ''} yet{hint}. Try other topics or fewer questions.",
                           status_code=422)
    rng.shuffle(chosen)
    attempt = QuizAttempt(student_id=student.id, course_id=course.id, total=len(chosen), score=0,
                          settings={"topics": data.topics, "difficulty": data.difficulty.value if data.difficulty else None,
                                    "ai_added": ai_added, "order": [q.id for q in chosen]})
    db.add(attempt)
    db.flush()
    for q in chosen:
        db.add(QuizAnswer(attempt_id=attempt.id, question_id=q.id))
    db.flush()
    return attempt


def _ai_questions(db: Session, student: User, course: Course, data: QuizStartIn, n: int) -> list[Question]:
    ai = get_ai(student.id)
    topic = ", ".join(data.topics) if data.topics else f"the main topics of {course.title}"
    examples = _examples(db, course.id, data.topics[0] if data.topics else course.title, QuestionType.MCQ)
    prompt = (f"Course: {course.code} {course.title}\nTopic: {topic}\nQuestion type: MCQ\n"
              f"Difficulty: {(data.difficulty or Difficulty.MEDIUM).value}\nHow many: {n}\nLanguage: English\n"
              f"These are for a student's self-practice quiz.\n\n"
              f"Existing questions (don't repeat them):\n{_example_text(examples)}")
    result, _ = ai.structured(system=GENERATE_SYSTEM, content=prompt, output=DraftSet, effort="low")
    out = []
    for d in to_drafts(db, course.id, result, want_type=QuestionType.MCQ, default_marks=1):
        if d.problems or len(out) >= n:
            continue
        f = QuestionFields(**d.model_dump(exclude={"problems", "similar"}))
        q = _new(db, course.id, QuestionExamType.PRACTICE, None, f, None, QuestionSource.AI, ReviewStatus.PENDING)
        db.refresh(q, ["tags"])
        out.append(q)
    return out


# --- Read / submit ------------------------------------------------------------------------------------

def get_attempt(db: Session, student: User, attempt_id: int) -> QuizAttempt:
    a = db.get(QuizAttempt, attempt_id)
    if a is None or a.student_id != student.id:
        raise NotFound("Quiz not found.")
    return a


def _rows(db: Session, attempt: QuizAttempt) -> list[tuple[QuizAnswer, Question]]:
    rows = db.execute(select(QuizAnswer, Question).join(Question, Question.id == QuizAnswer.question_id)
                      .where(QuizAnswer.attempt_id == attempt.id).options(selectinload(Question.tags))).all()
    order = {qid: i for i, qid in enumerate((attempt.settings or {}).get("order", []))}
    return sorted(rows, key=lambda r: order.get(r[1].id, r[0].id))


def attempt_out(db: Session, attempt: QuizAttempt) -> QuizAttemptOut:
    course = db.get(Course, attempt.course_id)
    rows = _rows(db, attempt)
    questions = []
    for _, q in rows:
        opts = list(q.options or [])
        random.Random(attempt.id * 7919 + q.id).shuffle(opts)  # stable per attempt
        questions.append(QuizQuestionOut(id=q.id, body=q.body, options=opts, topics=_topics_of(q),
                                         difficulty=q.difficulty, unreviewed=q.status != ReviewStatus.APPROVED))
    results = []
    if attempt.finished_at:
        results = [QuizResultOut(question_id=q.id, chosen=a.chosen, answer=q.answer or "", is_correct=a.is_correct,
                                 explanation=a.explanation) for a, q in rows]
    s = attempt.settings or {}
    return QuizAttemptOut(id=attempt.id, course_id=attempt.course_id, course_code=course.code if course else "",
                          course_title=course.title if course else "", total=attempt.total, score=attempt.score,
                          started_at=attempt.started_at, finished_at=attempt.finished_at,
                          topics=s.get("topics") or [], ai_added=s.get("ai_added", 0), questions=questions,
                          results=results, explained_by_ai=bool(s.get("explained_by_ai")))


def _same(a: str | None, b: str | None) -> bool:
    return bool(a and b) and " ".join(a.split()).lower() == " ".join(b.split()).lower()


def submit(db: Session, student: User, attempt: QuizAttempt, data: QuizSubmitIn) -> None:
    if attempt.finished_at:
        raise Conflict("This quiz was already submitted.")
    rows = _rows(db, attempt)
    chosen = {a.question_id: a.chosen for a in data.answers}
    unknown = set(chosen) - {q.id for _, q in rows}
    if unknown:
        raise ServiceError("Some answers are for questions that aren't in this quiz.", status_code=422)
    score = 0
    wrong: list[tuple[QuizAnswer, Question]] = []
    for a, q in rows:
        a.chosen = (chosen.get(q.id) or None)
        a.is_correct = _same(a.chosen, q.answer)
        score += a.is_correct
        if a.is_correct:
            a.explanation = q.solution
        else:
            wrong.append((a, q))
            a.explanation = q.solution or f"The correct answer is: {q.answer}"
    attempt.score = score
    attempt.finished_at = utcnow()
    settings = dict(attempt.settings or {})
    if wrong and ai_enabled():
        try:
            explained = _explain(db, student, wrong)
            for a, q in wrong:
                if q.id in explained:
                    a.explanation = explained[q.id]
            settings["explained_by_ai"] = bool(explained)
        except ServiceError as exc:  # rate limit, no key, API trouble: keep the stored solutions
            log.warning("AI explanations skipped: %s", exc.message)
    attempt.settings = settings
    db.flush()


def _explain(db: Session, student: User, wrong: list[tuple[QuizAnswer, Question]]) -> dict[int, str]:
    ai = get_ai(student.id)
    course = db.get(Course, wrong[0][1].course_id)
    lines = [f"Course: {course.code} {course.title}" if course else ""]
    for a, q in wrong:
        lines.append(f"\nQuestion id {q.id}: {q.body}\nOptions: {' | '.join(q.options or [])}\n"
                     f"Correct answer: {q.answer}\nStudent chose: {a.chosen or '(no answer)'}"
                     + (f"\nStored solution: {q.solution}" if q.solution else ""))
    result, _ = ai.structured(system=EXPLAIN_SYSTEM, content="\n".join(lines), output=ExplanationSet,
                              effort="low", max_tokens=8000)
    ids = {q.id for _, q in wrong}
    return {e.question_id: e.explanation.strip() for e in result.explanations if e.question_id in ids and e.explanation.strip()}


def history(db: Session, student: User, limit: int = 30) -> list[QuizSummary]:
    rows = db.execute(select(QuizAttempt, Course.code).join(Course, Course.id == QuizAttempt.course_id)
                      .where(QuizAttempt.student_id == student.id)
                      .order_by(QuizAttempt.started_at.desc(), QuizAttempt.id.desc()).limit(limit)).all()
    return [QuizSummary(id=a.id, course_code=code, total=a.total, score=a.score, started_at=a.started_at,
                        finished_at=a.finished_at, topics=(a.settings or {}).get("topics") or []) for a, code in rows]


# --- Weak topics --------------------------------------------------------------------------------------

def weak_topics(db: Session, student: User) -> WeakTopicsOut:
    rows = db.execute(select(QuizAnswer, Question, QuizAttempt.finished_at)
                      .join(QuizAttempt, QuizAttempt.id == QuizAnswer.attempt_id)
                      .join(Question, Question.id == QuizAnswer.question_id)
                      .where(QuizAttempt.student_id == student.id, QuizAttempt.finished_at.is_not(None))
                      .options(selectinload(Question.tags))).all()
    stats: dict[tuple[int, str], dict] = defaultdict(lambda: {"answered": 0, "correct": 0, "last": None})
    attempts = set()
    for a, q, finished in rows:
        attempts.add(a.attempt_id)
        for topic in _topics_of(q):
            s = stats[(q.course_id, topic)]
            s["answered"] += 1
            s["correct"] += int(a.is_correct)
            s["last"] = max(s["last"], finished) if s["last"] else finished
    if not stats:
        return WeakTopicsOut(topics=[], quizzes=0, answered=0, accuracy=None)
    codes = dict(db.execute(select(Course.id, Course.code).where(Course.id.in_({c for c, _ in stats}))).all())
    bank = defaultdict(int)
    for cid, name, n in db.execute(
            select(Question.course_id, Tag.name, func.count()).join(QuestionTag, QuestionTag.question_id == Question.id)
            .join(Tag, Tag.id == QuestionTag.tag_id).where(Question.status == ReviewStatus.APPROVED,
                                                           Question.course_id.in_(codes))
            .group_by(Question.course_id, Tag.name)).all():
        bank[(cid, name.lower())] += n
    topics = []
    for (cid, topic), s in stats.items():
        acc = s["correct"] / s["answered"]
        topics.append(TopicStat(topic=topic, course_id=cid, course_code=codes.get(cid, ""), answered=s["answered"],
                                correct=s["correct"], accuracy=round(acc, 3), last_seen=s["last"],
                                weak=s["answered"] >= WEAK_MIN and acc < WEAK_BELOW,
                                bank_questions=bank[(cid, topic.lower())]))
    topics.sort(key=lambda t: (not t.weak, t.accuracy, -t.answered))
    answered = sum(1 for _ in rows)
    correct = sum(int(a.is_correct) for a, _, _ in rows)
    return WeakTopicsOut(topics=topics, quizzes=len(attempts), answered=answered,
                         accuracy=round(correct / answered, 3) if answered else None)
