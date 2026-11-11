"""Class routine service: generate, save, check, edit, repair, publish, personal views and
one-off class cancellations/reschedules. All writes happen in the caller's transaction."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.base import utcnow
from app.models import (
    CalendarDayOff, CourseOffering, Enrollment, Room, Routine, RoutineEntry, RoutineException, Semester, TimeSlot, User,
)
from app.models.enums import ExceptionKind, PlanStatus, RoleName
from app.schemas.routine import (
    DayOut, EntryOut, ExceptionIn, ExceptionOut, IssueOut, RescheduleOption, RoomBrief, RoutineDetail,
    RoutineSummary, SlotOut,
)
from app.services.audit import record
from app.services.errors import Conflict, NotFound, ServiceError
from app.services.notify import admin_ids, enrolled_student_ids, notify, role_ids
from app.solver.class_routine import (
    Assignment, ClassProblem, Issue, NoSolution, evaluate, find_conflicts, load_problem, precheck, solve,
)
from app.solver.class_routine.problem import DAY_NAMES, WEEK_ORDER, working_days

EDITABLE = (PlanStatus.DRAFT, PlanStatus.APPROVED)


# --- Small helpers -----------------------------------------------------------------------------------

def days_out(db: Session) -> list[DayOut]:
    work = set(working_days(db))
    return [DayOut(day=d, name=DAY_NAMES[d], working=d in work) for d in WEEK_ORDER]


def slots_out(p: ClassProblem) -> list[SlotOut]:
    n = len(p.slots)
    return [SlotOut(id=s.id, index=s.index, label=s.label, start=s.start, end=s.end,
                    break_after=i < n - 1 and not p.continuous(i, i + 1)) for i, s in enumerate(p.slots)]


def issue_out(i: Issue) -> IssueOut:
    return IssueOut(**i.as_dict())


def to_assignments(routine: Routine, p: ClassProblem) -> list[Assignment]:
    idx = {s.id: s.index for s in p.slots}
    return [Assignment(e.offering_id, e.day_of_week, idx.get(e.start_slot_id, -1), e.slot_span, e.room_id,
                       e.is_locked, e.id) for e in routine.entries]


def get_routine(db: Session, routine_id: int) -> Routine:
    r = db.scalar(select(Routine).where(Routine.id == routine_id).options(selectinload(Routine.entries)))
    if r is None:
        raise NotFound("Routine not found.")
    return r


def published_routine(db: Session, semester_id: int) -> Routine | None:
    return db.scalar(select(Routine).where(Routine.semester_id == semester_id, Routine.status == PlanStatus.PUBLISHED)
                     .options(selectinload(Routine.entries)).order_by(Routine.published_at.desc()))


def check(db: Session, routine: Routine, p: ClassProblem | None = None) -> tuple[ClassProblem, list[Issue]]:
    p = p or load_problem(db, routine.semester_id)
    return p, find_conflicts(p, to_assignments(routine, p))


def summary(db: Session, routine: Routine, issues: list[Issue] | None = None) -> RoutineSummary:
    if issues is None:
        _, issues = check(db, routine)
    author = db.get(User, routine.generated_by) if routine.generated_by else None
    return RoutineSummary(
        id=routine.id, semester_id=routine.semester_id, name=routine.name, variant=routine.variant,
        status=routine.status, score=routine.score, stats=routine.solver_stats or {},
        errors=sum(i.severity == "error" for i in issues), warnings=sum(i.severity == "warning" for i in issues),
        generated_by=author.full_name if author else None, created_at=routine.created_at,
        published_at=routine.published_at,
    )


def entry_out(e: RoutineEntry | Assignment, p: ClassProblem, entry_id: int | None = None) -> EntryOut:
    if isinstance(e, RoutineEntry):
        a = Assignment(e.offering_id, e.day_of_week, {s.id: s.index for s in p.slots}.get(e.start_slot_id, 0),
                       e.slot_span, e.room_id, e.is_locked, e.id)
    else:
        a = e
    o = p.offering_by_id.get(a.offering_id)
    room = p.room_by_id.get(a.room_id)
    return EntryOut(
        id=entry_id or a.entry_id or 0, offering_id=a.offering_id, course_code=o.course_code if o else "?",
        course_title=o.course_title if o else "", course_type=o.course_type if o else "theory",
        section_id=o.section_id if o else 0, section_label=o.section_label if o else "",
        teacher_id=o.teacher_id if o else None, teacher_name=o.teacher_name if o else None,
        room_id=a.room_id, room_code=room.code if room else "?", day=a.day,
        start_slot_id=p.slots[a.start].id if 0 <= a.start < len(p.slots) else 0, start_index=a.start,
        span=a.span, students=o.students if o else 0, is_locked=a.locked,
    )


def detail(db: Session, routine: Routine) -> RoutineDetail:
    p, issues = check(db, routine)
    return RoutineDetail(
        routine=summary(db, routine, issues), days=days_out(db), slots=slots_out(p),
        rooms=[RoomBrief(id=r.id, code=r.code, room_type=r.room_type, capacity=r.capacity) for r in p.rooms],
        entries=[entry_out(e, p) for e in sorted(routine.entries, key=lambda e: (e.day_of_week, e.start_slot_id))],
        issues=[issue_out(i) for i in issues],
    )


def _stats(p: ClassProblem, assignments: list[Assignment], **extra) -> dict:
    return {**evaluate(p, assignments), **extra}


def _save(db: Session, semester_id: int, p: ClassProblem, assignments: list[Assignment], *, name: str,
          variant: str, score: int | None, stats: dict, actor: User | None) -> Routine:
    routine = Routine(semester_id=semester_id, name=name[:100], variant=variant, status=PlanStatus.DRAFT,
                      score=score, solver_stats=stats, generated_by=actor.id if actor else None)
    routine.entries = [
        RoutineEntry(offering_id=a.offering_id, room_id=a.room_id, day_of_week=a.day,
                     start_slot_id=p.slots[a.start].id, slot_span=a.span, is_locked=a.locked)
        for a in assignments
    ]
    db.add(routine)
    db.flush()
    return routine


def _blocking(issues: list[Issue]) -> None:
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        more = f" (+{len(errors) - 3} more)" if len(errors) > 3 else ""
        raise ServiceError(" ".join(i.message for i in errors[:3]) + more, status_code=422)


# --- Generate / repair / duplicate ------------------------------------------------------------------

def generate(db: Session, semester: Semester, actor: User, *, alternatives: int, time_limit: int,
             request=None) -> list[Routine]:
    p = load_problem(db, semester.id)
    _blocking(precheck(p))
    try:
        solutions = solve(p, alternatives=alternatives, time_limit=float(time_limit))
    except NoSolution as exc:
        raise ServiceError(exc.message, status_code=422) from exc
    existing = db.scalars(select(Routine.solver_stats).where(Routine.semester_id == semester.id)).all()
    run = 1 + max([int((s or {}).get("run", 0)) for s in existing], default=0)
    out = []
    for i, sol in enumerate(solutions):
        variant = "ABC"[i]
        stats = _stats(p, sol.assignments, run=run, solver_status=sol.status, seconds=sol.seconds,
                       objective=sol.objective, bound=round(sol.bound, 1))
        out.append(_save(db, semester.id, p, sol.assignments, name=f"{semester.name} · Run {run} · {variant}",
                         variant=variant, score=sol.objective, stats=stats, actor=actor))
    record(db, actor, "generate", "routine", out[0].id, request=request,
           after={"label": f"{semester.name} run {run}", "alternatives": len(out),
                  "seconds": round(sum(s.seconds for s in solutions), 1)})
    return out


def repair(db: Session, routine: Routine, actor: User | None, *, time_limit: int = 10, reason: str = "",
           request=None) -> tuple[Routine, int]:
    """Re-solve only the meetings that break a rule; everything else stays where it is.
    Returns (new draft routine, number of meetings moved)."""
    p, issues = check(db, routine)
    errors = [i for i in issues if i.severity == "error"]
    if not errors:
        raise ServiceError("This routine has no conflicts to repair.", status_code=422)
    bad = {eid for i in errors for eid in i.entry_ids}
    current = [a for a in to_assignments(routine, p) if a.offering_id in p.offering_by_id]
    fixed: dict[int, list[Assignment]] = defaultdict(list)
    loose: dict[int, list[Assignment]] = defaultdict(list)
    for a in current:
        (loose if a.entry_id in bad else fixed)[a.offering_id].append(a)
    for oid, items in fixed.items():
        fixed[oid] = items[: p.offering_by_id[oid].sessions]
    p.fixed = dict(fixed)
    p.hints = {oid: fixed.get(oid, []) + loose.get(oid, []) for oid in p.offering_by_id}
    try:
        solution = solve(p, alternatives=1, time_limit=float(time_limit))[0]
    except NoSolution as exc:
        raise ServiceError(f"Repair failed: {exc.message} Generate a new routine instead.", status_code=422) from exc
    before = {(a.offering_id, a.day, a.start, a.room_id) for a in current}
    moved = sum((a.offering_id, a.day, a.start, a.room_id) not in before for a in solution.assignments)
    base = routine.name.removesuffix(" (repaired)")
    new = _save(db, routine.semester_id, p, solution.assignments, name=f"{base} (repaired)", variant=routine.variant,
                score=solution.objective, actor=actor,
                stats=_stats(p, solution.assignments, run=(routine.solver_stats or {}).get("run"),
                             repaired_from=routine.id, moved=moved, reason=reason or None,
                             solver_status=solution.status, seconds=solution.seconds, objective=solution.objective))
    record(db, actor, "repair", "routine", new.id, request=request,
           after={"label": new.name, "from_routine": routine.id, "moved": moved, "reason": reason or None})
    return new, moved


def duplicate(db: Session, routine: Routine, actor: User, request=None) -> Routine:
    p = load_problem(db, routine.semester_id)
    copy = _save(db, routine.semester_id, p, to_assignments(routine, p),
                 name=f"{routine.name.removesuffix(' (copy)')} (copy)", variant=routine.variant, score=routine.score,
                 stats={**(routine.solver_stats or {}), "copied_from": routine.id}, actor=actor)
    record(db, actor, "duplicate", "routine", copy.id, after={"label": copy.name, "from_routine": routine.id},
           request=request)
    return copy


# --- Manual edits --------------------------------------------------------------------------------------

def edit_entry(db: Session, routine: Routine, entry_id: int, *, day: int | None, start_slot_id: int | None,
               room_id: int | None, is_locked: bool | None, actor: User, request=None) -> None:
    if routine.status not in EDITABLE:
        raise Conflict("Published and archived routines can't be edited. Duplicate it as a draft first.")
    entry = next((e for e in routine.entries if e.id == entry_id), None)
    if entry is None:
        raise NotFound("Class not found in this routine.")
    if start_slot_id is not None and db.get(TimeSlot, start_slot_id) is None:
        raise NotFound("Time slot not found.")
    if room_id is not None and db.get(Room, room_id) is None:
        raise NotFound("Room not found.")
    before = {"day": entry.day_of_week, "start_slot_id": entry.start_slot_id, "room_id": entry.room_id,
              "is_locked": entry.is_locked}
    if day is not None:
        entry.day_of_week = day
    if start_slot_id is not None:
        entry.start_slot_id = start_slot_id
    if room_id is not None:
        entry.room_id = room_id
    if is_locked is not None:
        entry.is_locked = is_locked
    elif day is not None or start_slot_id is not None or room_id is not None:
        entry.is_locked = True  # a hand-placed class is kept by later repairs
    if routine.status == PlanStatus.APPROVED:
        routine.status = PlanStatus.DRAFT  # changed after approval: needs approving again
    db.flush()
    p = load_problem(db, routine.semester_id)
    routine.solver_stats = {**(routine.solver_stats or {}), **evaluate(p, to_assignments(routine, p)), "edited": True}
    after = {"day": entry.day_of_week, "start_slot_id": entry.start_slot_id, "room_id": entry.room_id,
             "is_locked": entry.is_locked}
    o = p.offering_by_id.get(entry.offering_id)
    label = f"{o.course_code} {o.section_label}" if o else str(entry.offering_id)
    record(db, actor, "move_class", "routine", routine.id, request=request,
           before={"label": label, **{k: v for k, v in before.items() if before[k] != after[k]}},
           after={"label": label, **{k: v for k, v in after.items() if before[k] != after[k]}})


# --- Status ------------------------------------------------------------------------------------------

def approve(db: Session, routine: Routine, actor: User, request=None) -> None:
    if routine.status not in EDITABLE:
        raise Conflict("Only draft routines can be approved.")
    _, issues = check(db, routine)
    _blocking(issues)
    routine.status = PlanStatus.APPROVED
    record(db, actor, "approve", "routine", routine.id, after={"label": routine.name}, request=request)


def publish(db: Session, routine: Routine, actor: User, request=None) -> int:
    if routine.status == PlanStatus.PUBLISHED:
        raise Conflict("This routine is already published.")
    if routine.status == PlanStatus.ARCHIVED:
        raise Conflict("Archived routines can't be published. Duplicate it first.")
    _, issues = check(db, routine)
    _blocking(issues)
    for other in db.scalars(select(Routine).where(Routine.semester_id == routine.semester_id,
                                                  Routine.status == PlanStatus.PUBLISHED)).all():
        other.status = PlanStatus.ARCHIVED
    routine.status = PlanStatus.PUBLISHED
    routine.published_at = utcnow()
    sem = db.get(Semester, routine.semester_id)
    sent = notify(db, role_ids(db, RoleName.STUDENT), "routine_published", f"{sem.name} class routine is published",
                  "Your weekly classes, rooms and times are ready.", "/student/routine")
    sent += notify(db, role_ids(db, RoleName.TEACHER), "routine_published", f"{sem.name} class routine is published",
                   "Your teaching schedule is ready.", "/teacher/routine")
    record(db, actor, "publish", "routine", routine.id, after={"label": routine.name, "notified": sent},
           request=request)
    return sent


def delete(db: Session, routine: Routine, actor: User, request=None) -> None:
    if routine.status == PlanStatus.PUBLISHED:
        raise Conflict("The published routine can't be deleted. Publish another one first.")
    record(db, actor, "delete", "routine", routine.id, before={"label": routine.name}, request=request)
    db.delete(routine)


# --- Personal routines ---------------------------------------------------------------------------------

def personal_entries(db: Session, routine: Routine | None, p: ClassProblem, offering_ids: set[int]) -> list[EntryOut]:
    if routine is None:
        return []
    return [entry_out(e, p) for e in routine.entries if e.offering_id in offering_ids]


def student_offering_ids(db: Session, student_id: int, semester_id: int) -> set[int]:
    return set(db.scalars(select(Enrollment.offering_id).join(CourseOffering).where(
        Enrollment.student_id == student_id, CourseOffering.semester_id == semester_id)).all())


def teacher_offering_ids(db: Session, teacher_id: int, semester_id: int) -> set[int]:
    return set(db.scalars(select(CourseOffering.id).where(
        CourseOffering.teacher_id == teacher_id, CourseOffering.semester_id == semester_id)).all())


def exceptions_for(db: Session, entry_ids: set[int], start: date, end: date, p: ClassProblem,
                   routine: Routine) -> list[ExceptionOut]:
    if not entry_ids:
        return []
    rows = db.scalars(select(RoutineException).where(
        RoutineException.routine_entry_id.in_(entry_ids),
        ((RoutineException.class_date >= start) & (RoutineException.class_date <= end))
        | ((RoutineException.new_date >= start) & (RoutineException.new_date <= end)),
    ).order_by(RoutineException.class_date)).all()
    entries = {e.id: e for e in routine.entries}
    rooms = p.room_by_id
    out = []
    for x in rows:
        e = entries.get(x.routine_entry_id)
        o = p.offering_by_id.get(e.offering_id) if e else None
        out.append(ExceptionOut(id=x.id, entry_id=x.routine_entry_id, course_code=o.course_code if o else "?",
                                section_label=o.section_label if o else "", class_date=x.class_date, kind=x.kind,
                                new_date=x.new_date, new_slot_id=x.new_slot_id,
                                new_room_code=rooms[x.new_room_id].code if x.new_room_id in rooms else None,
                                reason=x.reason))
    return out


# --- One-off cancellations and reschedules ----------------------------------------------------------------

def _holidays(db: Session) -> set[date]:
    return set(db.scalars(select(CalendarDayOff.day)).all())


def _busy_on(db: Session, routine: Routine, p: ClassProblem, on: date) -> list[tuple[Assignment, int]]:
    """Meetings actually happening on a date: the weekly routine, minus cancellations/moves away,
    plus classes rescheduled onto it. Returns (assignment, entry_id)."""
    idx = {s.id: s.index for s in p.slots}
    entries = {e.id: e for e in routine.entries}
    moved = db.scalars(select(RoutineException).where(
        RoutineException.routine_entry_id.in_(entries),
        (RoutineException.class_date == on) | (RoutineException.new_date == on))).all()
    away = {x.routine_entry_id for x in moved if x.class_date == on}
    out = [(a, a.entry_id) for a in to_assignments(routine, p) if a.day == on.weekday() and a.entry_id not in away]
    for x in moved:
        if x.kind == ExceptionKind.RESCHEDULE and x.new_date == on and x.routine_entry_id in entries:
            e = entries[x.routine_entry_id]
            out.append((Assignment(e.offering_id, on.weekday(), idx.get(x.new_slot_id, -1), e.slot_span,
                                   x.new_room_id, entry_id=e.id), e.id))
    return out


def reschedule_options(db: Session, routine: Routine, entry: RoutineEntry, on: date) -> list[RescheduleOption]:
    p = load_problem(db, routine.semester_id)
    sem = db.get(Semester, routine.semester_id)
    if on.weekday() not in p.days or on in _holidays(db) or not (sem.start_date <= on <= sem.end_date):
        return []
    o = p.offering_by_id[entry.offering_id]
    busy = [(a, p.offering_by_id.get(a.offering_id)) for a, eid in _busy_on(db, routine, p, on) if eid != entry.id]
    out = []
    for t in p.valid_starts(entry.slot_span):
        cells = set(range(t, t + entry.slot_span))
        if o.teacher_id and any((on.weekday(), c) in p.unavailable.get(o.teacher_id, set()) for c in cells):
            continue
        clash = [(a, bo) for a, bo in busy if cells & set(a.cells())]
        if any(bo and (bo.section_id == o.section_id or (o.teacher_id and bo.teacher_id == o.teacher_id))
               for _, bo in clash):
            continue
        taken = {a.room_id for a, _ in clash}
        rooms = [RoomBrief(id=r.id, code=r.code, room_type=r.room_type, capacity=r.capacity)
                 for r in p.suitable_rooms(o) if r.id not in taken]
        if rooms:
            out.append(RescheduleOption(slot_id=p.slots[t].id, slot_text=p.slots[t].text, rooms=rooms))
    return out


def create_exception(db: Session, routine: Routine, entry: RoutineEntry, data: ExceptionIn, actor: User,
                     request=None) -> RoutineException:
    if routine.status != PlanStatus.PUBLISHED:
        raise Conflict("Only classes in the published routine can be cancelled or moved.")
    sem = db.get(Semester, routine.semester_id)
    p = load_problem(db, routine.semester_id)
    o = p.offering_by_id.get(entry.offering_id)
    when = f"{data.class_date:%A %d %b}"
    if data.class_date.weekday() != entry.day_of_week:
        raise ServiceError(f"{o.course_code} doesn't meet on {data.class_date:%A}s.", status_code=422)
    if not (sem.start_date <= data.class_date <= sem.end_date):
        raise ServiceError("That date is outside the semester.", status_code=422)
    if data.class_date < date.today() - timedelta(days=1):
        raise ServiceError("That class is already in the past.", status_code=422)
    if db.scalar(select(RoutineException.id).where(RoutineException.routine_entry_id == entry.id,
                                                   RoutineException.class_date == data.class_date)):
        raise Conflict(f"The {when} class was already cancelled or moved.")

    if data.kind == ExceptionKind.RESCHEDULE:
        options = reschedule_options(db, routine, entry, data.new_date)
        ok = any(opt.slot_id == data.new_slot_id and any(r.id == data.new_room_id for r in opt.rooms)
                 for opt in options)
        if not ok:
            raise Conflict("That time or room isn't free for this class. Pick one of the suggested options.")

    x = RoutineException(routine_entry_id=entry.id, class_date=data.class_date, kind=data.kind,
                         new_date=data.new_date if data.kind == ExceptionKind.RESCHEDULE else None,
                         new_slot_id=data.new_slot_id if data.kind == ExceptionKind.RESCHEDULE else None,
                         new_room_id=data.new_room_id if data.kind == ExceptionKind.RESCHEDULE else None,
                         reason=data.reason, created_by=actor.id)
    db.add(x)
    db.flush()

    slot_text = p.slots[{s.id: s.index for s in p.slots}[entry.start_slot_id]].text
    if data.kind == ExceptionKind.CANCEL:
        title = f"{o.course_code} on {when} is cancelled"
        body = f"The {slot_text} class ({o.section_label}) won't take place." + (f" Reason: {data.reason}" if data.reason else "")
    else:
        new_slot = next(s for s in p.slots if s.id == data.new_slot_id)
        room = p.room_by_id[data.new_room_id].code
        title = f"{o.course_code} moved from {when} to {data.new_date:%A %d %b}"
        body = f"New time {new_slot.text} in room {room} ({o.section_label})." + (f" Reason: {data.reason}" if data.reason else "")
    recipients = set(enrolled_student_ids(db, entry.offering_id))
    if o.teacher_id and o.teacher_id != actor.id:
        recipients.add(o.teacher_id)
    if actor.role_name == RoleName.TEACHER.value:
        recipients |= set(admin_ids(db))
    notify(db, recipients, f"class_{data.kind.value}", title, body, None)
    record(db, actor, data.kind.value, "class", entry.id, request=request,
           after={"label": f"{o.course_code} {o.section_label}", "date": data.class_date,
                  "new_date": data.new_date, "notified": len(recipients)})
    return x
