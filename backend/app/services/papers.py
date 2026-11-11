"""Question paper builder: Set A / Set B from the approved bank.

Selection is a small CP-SAT model: every set gets exactly the requested number of questions per
section, the sets share no question, each section follows the difficulty mix as closely as the bank
allows, and each set covers as many different topics as possible (the requested topics first).
A random tie-break makes "build again" give a different paper.
"""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from datetime import timedelta

from ortools.sat.python import cp_model
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.base import utcnow
from app.models import (
    Course, CourseOffering, Department, Question, QuestionPaper, QuestionPaperItem, User,
)
from app.models.enums import Difficulty, QuestionType, ReviewStatus
from app.schemas.questions import PaperBuildIn, PaperItemOut, PaperOut, PaperSummary
from app.services.academic import current_semester
from app.services.audit import record
from app.services.errors import Conflict, NotFound, ServiceError
from app.services.questions import require_course, to_out

TYPE_ORDER = [QuestionType.MCQ, QuestionType.SHORT, QuestionType.LONG]
TYPE_NAME = {QuestionType.MCQ: "MCQ", QuestionType.SHORT: "short", QuestionType.LONG: "long"}
LEVELS = [Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD]


def _targets(count: int, mix: dict[Difficulty, int]) -> dict[Difficulty, int]:
    """Split `count` questions by percentage, largest remainders first, summing exactly to count."""
    raw = {d: count * mix[d] / 100 for d in LEVELS}
    out = {d: int(raw[d]) for d in LEVELS}
    for d in sorted(LEVELS, key=lambda d: raw[d] - out[d], reverse=True)[: count - sum(out.values())]:
        out[d] += 1
    return out


def _pool(db: Session, data: PaperBuildIn, teacher: User) -> list[Question]:
    stmt = select(Question).options(selectinload(Question.tags)).where(
        Question.course_id == data.course_id, Question.status == ReviewStatus.APPROVED,
        Question.q_type.in_([s.q_type for s in data.sections]))
    if data.exam_types:
        stmt = stmt.where(Question.exam_type.in_(data.exam_types))
    rows = list(db.scalars(stmt).all())
    if data.avoid_recent:
        recent = set(db.scalars(select(QuestionPaperItem.question_id).join(
            QuestionPaper, QuestionPaper.id == QuestionPaperItem.paper_id).where(
            QuestionPaper.created_at >= utcnow() - timedelta(days=365))).all())
        rows = [q for q in rows if q.id not in recent]
    return rows


def select_questions(pool: list[Question], data: PaperBuildIn, *, seed: int | None = None,
                     time_limit: float = 5.0) -> list[list[Question]]:
    """Returns one list of questions per set, in section order."""
    sets = data.sets
    by_type: dict[QuestionType, list[Question]] = defaultdict(list)
    for q in pool:
        by_type[q.q_type].append(q)
    short = []
    for s in data.sections:
        have, need = len(by_type[s.q_type]), s.count * sets
        if have < need:
            short.append(f"{TYPE_NAME[s.q_type]} questions: {have} available, {need} needed")
    if short:
        hint = " Generate more with the AI question generator, lower the counts" + (
            ", build one set" if sets == 2 else "") + (", or allow recently used questions." if data.avoid_recent else ".")
        raise ServiceError("The bank doesn't have enough approved questions. " + "; ".join(short) + "." + hint,
                           status_code=422)

    rng = random.Random(seed)
    mix = {Difficulty.EASY: data.easy, Difficulty.MEDIUM: data.medium, Difficulty.HARD: data.hard}
    wanted = {t.lower() for t in data.topics}
    m = cp_model.CpModel()
    x = {(q.id, k): m.new_bool_var("") for q in pool if q.q_type in {s.q_type for s in data.sections}
         for k in range(sets)}
    terms = []
    for q in pool:
        if (q.id, 0) in x:
            m.add_at_most_one(x[q.id, k] for k in range(sets))
            noise = rng.randint(0, 6)
            bonus = 25 if wanted and {t.name.lower() for t in q.tags} & wanted else 0
            terms.extend((noise + bonus) * x[q.id, k] for k in range(sets))
    for s in data.sections:
        target = _targets(s.count, mix)
        qs = by_type[s.q_type]
        for k in range(sets):
            m.add(sum(x[q.id, k] for q in qs) == s.count)
            for d in LEVELS:
                got = sum(x[q.id, k] for q in qs if q.difficulty == d)
                dev = m.new_int_var(0, s.count, "")
                m.add(dev >= got - target[d])
                m.add(dev >= target[d] - got)
                terms.append(-60 * dev)
    # Topic coverage per set.
    topics: dict[str, list[Question]] = defaultdict(list)
    for q in pool:
        for t in q.tags or []:
            topics[t.name.lower()].append(q)
        if not q.tags and q.chapter:
            topics[q.chapter.lower()].append(q)
    for name, qs in topics.items():
        for k in range(sets):
            cov = m.new_bool_var("")
            m.add(cov <= sum(x[q.id, k] for q in qs if (q.id, k) in x))
            terms.append((40 if name in wanted else 15) * cov)
    m.maximize(sum(terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = 8
    solver.parameters.random_seed = seed or 0
    status = solver.solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ServiceError("No paper could be built from these settings. Lower the counts or relax the filters.",
                           status_code=422)
    out = []
    order = {d: i for i, d in enumerate(LEVELS)}
    for k in range(sets):
        chosen = [q for q in pool if (q.id, k) in x and solver.value(x[q.id, k])]
        sec = {s.q_type: i for i, s in enumerate(data.sections)}
        chosen.sort(key=lambda q: (sec[q.q_type], order[q.difficulty], q.id))
        out.append(chosen)
    return out


def _unique_title(db: Session, teacher_id: int, title: str) -> str:
    existing = set(db.scalars(select(QuestionPaper.title).where(QuestionPaper.teacher_id == teacher_id)).all())
    if title not in existing:
        return title
    n = 2
    while f"{title} ({n})" in existing:
        n += 1
    return f"{title} ({n})"


def _offering(db: Session, teacher: User, course_id: int) -> int | None:
    sem = current_semester(db)
    stmt = select(CourseOffering.id).where(CourseOffering.course_id == course_id,
                                           CourseOffering.teacher_id == teacher.id)
    if sem:
        stmt = stmt.where(CourseOffering.semester_id == sem.id)
    return db.scalar(stmt.limit(1))


def build(db: Session, data: PaperBuildIn, teacher: User, request=None) -> list[QuestionPaper]:
    require_course(db, teacher, data.course_id)
    pool = _pool(db, data, teacher)
    picked = select_questions(pool, data)
    marks = {s.q_type: s.marks_each for s in data.sections}
    title = _unique_title(db, teacher.id, data.title)
    offering = _offering(db, teacher, data.course_id)
    papers = []
    for k, qs in enumerate(picked):
        paper = QuestionPaper(teacher_id=teacher.id, offering_id=offering, title=title, set_label="AB"[k],
                              total_marks=sum(marks[q.q_type] for q in qs), duration_min=data.duration_min)
        db.add(paper)
        db.flush()
        for i, q in enumerate(qs, start=1):
            db.add(QuestionPaperItem(paper_id=paper.id, question_id=q.id, position=i, marks=marks[q.q_type]))
        papers.append(paper)
    db.flush()
    record(db, teacher, "create", "question_paper", papers[0].id, request=request,
           after={"label": title, "sets": len(papers), "questions": len(picked[0])})
    return papers


# --- Reading -----------------------------------------------------------------------------------------

def get_paper(db: Session, paper_id: int, teacher: User) -> QuestionPaper:
    p = db.get(QuestionPaper, paper_id)
    if p is None or p.teacher_id != teacher.id:
        raise NotFound("Question paper not found.")
    return p


def items(db: Session, paper: QuestionPaper) -> list[tuple[QuestionPaperItem, Question]]:
    return list(db.execute(select(QuestionPaperItem, Question).join(Question, Question.id == QuestionPaperItem.question_id)
                           .where(QuestionPaperItem.paper_id == paper.id).options(selectinload(Question.tags))
                           .order_by(QuestionPaperItem.position)).all())


def sibling(db: Session, paper: QuestionPaper) -> QuestionPaper | None:
    return db.scalar(select(QuestionPaper).where(QuestionPaper.teacher_id == paper.teacher_id,
                                                 QuestionPaper.title == paper.title, QuestionPaper.id != paper.id))


def paper_course(db: Session, rows) -> Course | None:
    return db.get(Course, rows[0][1].course_id) if rows else None


def paper_out(db: Session, paper: QuestionPaper, teacher: User) -> PaperOut:
    rows = items(db, paper)
    course = paper_course(db, rows)
    outs = {o.id: o for o in to_out(db, [q for _, q in rows], teacher)}
    sib = sibling(db, paper)
    return PaperOut(
        id=paper.id, title=paper.title, set_label=paper.set_label, course_id=course.id if course else None,
        course_code=course.code if course else "", course_title=course.title if course else "",
        total_marks=float(paper.total_marks or 0), duration_min=paper.duration_min, created_at=paper.created_at,
        sibling_id=sib.id if sib else None,
        items=[PaperItemOut(position=it.position, marks=float(it.marks or 0), question=outs[q.id]) for it, q in rows],
        difficulty=dict(Counter(q.difficulty.value for _, q in rows)),
        topics=sorted({t.name for _, q in rows for t in q.tags}),
    )


def list_papers(db: Session, teacher: User) -> list[PaperSummary]:
    papers = db.scalars(select(QuestionPaper).where(QuestionPaper.teacher_id == teacher.id)
                        .order_by(QuestionPaper.created_at.desc(), QuestionPaper.set_label)).all()
    counts = dict(db.execute(select(QuestionPaperItem.paper_id, func.count()).where(
        QuestionPaperItem.paper_id.in_([p.id for p in papers] or [0])).group_by(QuestionPaperItem.paper_id)).all())
    first_q = dict(db.execute(select(QuestionPaperItem.paper_id, func.min(QuestionPaperItem.question_id)).where(
        QuestionPaperItem.paper_id.in_([p.id for p in papers] or [0])).group_by(QuestionPaperItem.paper_id)).all())
    course_of = dict(db.execute(select(Question.id, Course.code).join(Course, Course.id == Question.course_id)
                                .where(Question.id.in_(list(first_q.values()) or [0]))).all())
    by_title = defaultdict(list)
    for p in papers:
        by_title[p.title].append(p)
    out = []
    for p in papers:
        sib = next((o for o in by_title[p.title] if o.id != p.id), None)
        out.append(PaperSummary(id=p.id, title=p.title, set_label=p.set_label,
                                course_code=course_of.get(first_q.get(p.id), ""),
                                total_marks=float(p.total_marks or 0), questions=counts.get(p.id, 0),
                                duration_min=p.duration_min, created_at=p.created_at,
                                sibling_id=sib.id if sib else None))
    return out


# --- Editing -----------------------------------------------------------------------------------------

def candidates(db: Session, paper: QuestionPaper, question_id: int) -> list[Question]:
    """Approved questions that could replace one in the paper: same course and type, not already in
    this paper or its sibling set. Same difficulty first."""
    rows = items(db, paper)
    target = next((q for _, q in rows if q.id == question_id), None)
    if target is None:
        raise NotFound("That question isn't in this paper.")
    taken = {q.id for _, q in rows}
    sib = sibling(db, paper)
    if sib:
        taken |= {q.id for _, q in items(db, sib)}
    pool = db.scalars(select(Question).options(selectinload(Question.tags)).where(
        Question.course_id == target.course_id, Question.q_type == target.q_type,
        Question.status == ReviewStatus.APPROVED, Question.id.notin_(taken))).all()
    target_topics = {t.name for t in target.tags}
    return sorted(pool, key=lambda q: (q.difficulty != target.difficulty, -len(target_topics & {t.name for t in q.tags}),
                                       -q.id))[:20]


def swap(db: Session, paper: QuestionPaper, question_id: int, with_id: int | None, teacher: User, request=None) -> None:
    options = candidates(db, paper, question_id)
    if not options:
        raise Conflict("No other approved question of this type is free to use. Add more to the bank first.")
    new = next((q for q in options if q.id == with_id), None) if with_id else options[0]
    if new is None:
        raise Conflict("That question can't be used here (it's in this paper or the other set, or not approved).")
    item = db.get(QuestionPaperItem, (paper.id, question_id))
    position, marks = item.position, item.marks
    db.delete(item)
    db.flush()
    db.add(QuestionPaperItem(paper_id=paper.id, question_id=new.id, position=position, marks=marks))
    record(db, teacher, "swap_question", "question_paper", paper.id, request=request,
           before={"label": paper.title, "question": question_id}, after={"label": paper.title, "question": new.id})


def delete_paper(db: Session, paper: QuestionPaper, teacher: User, request=None) -> None:
    record(db, teacher, "delete", "question_paper", paper.id, before={"label": f"{paper.title} set {paper.set_label}"},
           request=request)
    db.delete(paper)


def department_name(db: Session, course: Course | None) -> str:
    if course is None:
        return ""
    d = db.get(Department, course.department_id)
    return d.name if d else ""
