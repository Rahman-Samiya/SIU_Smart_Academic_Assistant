"""Exam routine service: set up, check, generate, save, edit, repair, rooms, seat plans,
invigilator duties, publishing (with admit cards) and teachers' unavailable dates.
All writes happen in the caller's transaction."""
from __future__ import annotations

import secrets
from collections import Counter, defaultdict
from datetime import date, time, timedelta

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session, selectinload

from app.db.base import utcnow
from app.models import (
    AdmitCard, Course, Department, ExamEntry, ExamRoom, ExamSchedule, ExamScheduleDepartment, ExamSlot,
    InvigilatorDuty, Room, SeatPlan, Section, Semester, StudentProfile, SystemSetting, TeacherUnavailableDate, User,
)
from app.models.enums import DutyRole, PlanStatus, ReviewStatus
from app.schemas.exam import (
    ClashPair, DayOffOut, DepartmentChoice, DoorListRow, DutyOut, ExamCheckOut, ExamConfigIn, ExamDefaults,
    ExamDetail, ExamEntryOut, ExamIssueOut, ExamRoomBrief, ExamSetupOut, ExamSlotOut, ExamSummary, GroupOut,
    RoomAllocOut, SeatMapOut, SeatOut, SlotTime, TeacherLoad, UnavailableOut,
)
from app.services.audit import record
from app.services.errors import Conflict, NotFound, ServiceError
from app.services.notify import admin_ids, notify
from app.solver.exam_routine import (
    Duty, ExamProblem, ExamSlotInfo, Issue, NoSolution, allocate_all, assign_duties, build_slots, evaluate,
    find_issues, layout, order_students, precheck, seat_plan, solve,
)
from app.solver.exam_routine.problem import (
    MAX_DUTIES_PER_DAY, exam_courses, exam_rooms, exam_teachers, holidays_between, unavailable_dates,
)

EDITABLE = (PlanStatus.DRAFT, PlanStatus.APPROVED)
LIVE = (PlanStatus.DRAFT, PlanStatus.APPROVED, PlanStatus.PUBLISHED)
TYPE_LABEL = {"ct": "Class test", "mid": "Mid-term", "final": "Final"}


# --- Settings and setup ------------------------------------------------------------------------------

def setting(db: Session, key: str, default):
    row = db.get(SystemSetting, key)
    return row.setting_value if row is not None and row.setting_value is not None else default


def default_slot_times(db: Session) -> list[SlotTime]:
    raw = setting(db, "exam_default_slots", [{"start": "10:00", "end": "12:00"}, {"start": "14:00", "end": "16:00"}])
    return [SlotTime(start=time.fromisoformat(s["start"]), end=time.fromisoformat(s["end"])) for s in raw]


def setup(db: Session, sem: Semester) -> ExamSetupOut:
    depts = []
    for d in db.scalars(select(Department).order_by(Department.code)).all():
        courses, _ = exam_courses(db, sem.id, department_ids=[d.id])
        depts.append(DepartmentChoice(id=d.id, code=d.code, name=d.name, courses=len(courses),
                                      students=len({s for c in courses for s in c.students})))
    today = date.today()
    start = today + timedelta(days=14)
    start += timedelta(days=(5 - start.weekday()) % 7)  # a Saturday: the Bangladeshi week starts then
    end = start + timedelta(days=20)
    rooms = exam_rooms(db)
    holidays = holidays_between(db, sem.start_date, sem.end_date + timedelta(days=60))
    return ExamSetupOut(
        semester_id=sem.id, semester=sem.name, departments=depts,
        defaults=ExamDefaults(start_date=start, end_date=end, slot_times=default_slot_times(db),
                              weekly_off_days=list(setting(db, "weekly_off_days", [4])),
                              min_gap_days=int(setting(db, "exam_min_gap_days", 1)),
                              max_exams_per_day=int(setting(db, "exam_max_per_day", 1))),
        rooms=[_room_brief(r) for r in rooms], total_seats=sum(r.seats for r in rooms),
        teachers=len(exam_teachers(db)),
        holidays=[DayOffOut(day=d, title=t) for d, t in sorted(holidays.items())],
        pending_unavailable=db.scalar(select(func.count()).select_from(TeacherUnavailableDate)
                                      .where(TeacherUnavailableDate.status == ReviewStatus.PENDING)) or 0,
    )


def _room_brief(r) -> ExamRoomBrief:
    return ExamRoomBrief(id=r.id, code=r.code, building=r.building, floor=r.floor, seats=r.seats,
                         room_type=r.room_type)


def _off_days(db: Session, cfg_off: list[int] | None) -> set[int]:
    return set(cfg_off if cfg_off is not None else setting(db, "weekly_off_days", [4]))


def problem_from_config(db: Session, sem: Semester, cfg: ExamConfigIn) -> ExamProblem:
    holidays = holidays_between(db, cfg.start_date, cfg.end_date)
    slots = build_slots(cfg.start_date, cfg.end_date, [(s.start, s.end) for s in cfg.slot_times],
                        _off_days(db, cfg.weekly_off_days), set(holidays))
    courses, student_batch = exam_courses(db, sem.id, department_ids=cfg.department_ids or None,
                                          include_labs=cfg.include_labs)
    return ExamProblem(courses=courses, slots=slots, rooms=exam_rooms(db), teachers=exam_teachers(db),
                       min_gap_days=cfg.min_gap_days, max_per_day=cfg.max_exams_per_day,
                       allow_shared_rooms=cfg.allow_shared_rooms,
                       unavailable=unavailable_dates(db, cfg.start_date, cfg.end_date), student_batch=student_batch)


def _issue_out(i: Issue, p: ExamProblem) -> ExamIssueOut:
    sid = p.slots[i.slot_index].id if i.slot_index is not None and 0 <= i.slot_index < len(p.slots) else None
    return ExamIssueOut(kind=i.kind, severity=i.severity, message=i.message, course_ids=i.course_ids, slot_id=sid)


def _groups_out(p: ExamProblem) -> list[GroupOut]:
    return [GroupOut(label=g.label, size=g.size, course_ids=sorted(g.courses)) for g in p.groups]


def check(db: Session, sem: Semester, cfg: ExamConfigIn) -> ExamCheckOut:
    p = problem_from_config(db, sem, cfg)
    return ExamCheckOut(issues=[_issue_out(i, p) for i in precheck(p)], courses=len(p.courses),
                        students=len({s for c in p.courses for s in c.students}), slots=len(p.slots),
                        exam_days=len(p.days), seats=p.total_seats, teachers=len(p.teachers), groups=_groups_out(p))


def _blocking(issues: list[Issue]) -> None:
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        more = f" (+{len(errors) - 3} more)" if len(errors) > 3 else ""
        raise ServiceError(" ".join(i.message for i in errors[:3]) + more, status_code=422)


# --- Generate & save -----------------------------------------------------------------------------------

def generate(db: Session, sem: Semester, actor: User, cfg: ExamConfigIn, *, alternatives: int, time_limit: int,
             request=None) -> list[ExamSchedule]:
    p = problem_from_config(db, sem, cfg)
    _blocking(precheck(p))
    try:
        solutions = solve(p, alternatives=alternatives, time_limit=float(time_limit))
    except NoSolution as exc:
        raise ServiceError(exc.message, status_code=422) from exc
    existing = db.scalars(select(ExamSchedule.stats).where(ExamSchedule.semester_id == sem.id)).all()
    run = 1 + max([int((s or {}).get("run", 0)) for s in existing], default=0)
    config = {"slot_times": [[f"{s.start:%H:%M}", f"{s.end:%H:%M}"] for s in cfg.slot_times],
              "include_labs": cfg.include_labs, "department_ids": cfg.department_ids,
              "weekly_off_days": sorted(_off_days(db, cfg.weekly_off_days))}
    out = []
    for k, sol in enumerate(solutions):
        variant = "ABC"[k]
        schedule = ExamSchedule(
            semester_id=sem.id, title=f"{cfg.title} · {variant}"[:150], exam_type=cfg.exam_type,
            start_date=cfg.start_date, end_date=cfg.end_date, weekly_off_days=config["weekly_off_days"],
            min_gap_days=cfg.min_gap_days, max_exams_per_day=cfg.max_exams_per_day,
            allow_shared_rooms=cfg.allow_shared_rooms, seat_strategy=cfg.seat_strategy, variant=variant,
            status=PlanStatus.DRAFT, score=sol.objective, generated_by=actor.id,
            stats={"run": run, "config": config, "solver_status": sol.status, "seconds": sol.seconds,
                   "room_retries": sol.room_retries},
        )
        db.add(schedule)
        db.flush()
        for dept_id in sorted({c.department_id for c in p.courses}):
            db.add(ExamScheduleDepartment(schedule_id=schedule.id, department_id=dept_id))
        slot_rows = [ExamSlot(schedule_id=schedule.id, exam_date=s.day, start_time=s.start, end_time=s.end)
                     for s in p.slots]
        db.add_all(slot_rows)
        db.flush()
        slot_ids = [r.id for r in slot_rows]
        for c in p.courses:
            s = sol.assign[c.id]
            db.add(ExamEntry(schedule_id=schedule.id, course_id=c.id, exam_slot_id=slot_ids[s],
                             duration_min=_minutes(p.slots[s]), student_count=c.count, is_core=c.is_core))
        db.flush()
        sp = _with_slot_ids(p, slot_ids)
        _write_allocation(db, schedule, sp, sol.assign, sol.alloc, sol.duties)
        _refresh_stats(db, schedule, sp, sol.assign, sol.alloc, sol.duties)
        out.append(schedule)
    record(db, actor, "generate", "exam_schedule", out[0].id, request=request,
           after={"label": f"{cfg.title} run {run}", "alternatives": len(out), "exams": len(p.courses),
                  "seconds": round(sum(s.seconds for s in solutions), 1)})
    return out


def _minutes(s: ExamSlotInfo) -> int:
    return (s.end.hour * 60 + s.end.minute) - (s.start.hour * 60 + s.start.minute)


def _with_slot_ids(p: ExamProblem, slot_ids: list[int]) -> ExamProblem:
    p.slots = [ExamSlotInfo(s.index, s.day, s.start, s.end, slot_ids[s.index]) for s in p.slots]
    return p


def _student_numbers(db: Session, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    return dict(db.execute(select(StudentProfile.user_id, StudentProfile.student_no)
                           .where(StudentProfile.user_id.in_(ids))).all())


def _write_allocation(db: Session, schedule: ExamSchedule, p: ExamProblem, assign: dict[int, int | None],
                      alloc: dict[int, list[tuple[int, int]]], duties: list[Duty]) -> None:
    """Replace the schedule's room allocation, seat plan and invigilator duties."""
    entries = db.scalars(select(ExamEntry).where(ExamEntry.schedule_id == schedule.id)).all()
    entry_by_course = {e.course_id: e for e in entries}
    slot_ids = [s.id for s in p.slots]
    entry_ids = [e.id for e in entries]
    if entry_ids:
        db.execute(delete(SeatPlan).where(SeatPlan.exam_entry_id.in_(entry_ids)))
        db.execute(delete(ExamRoom).where(ExamRoom.exam_entry_id.in_(entry_ids)))
    db.execute(delete(InvigilatorDuty).where(InvigilatorDuty.exam_slot_id.in_(slot_ids)))

    # Rooms
    exam_room_id: dict[tuple[int, int], int] = {}
    rows = []
    for cid, rooms in alloc.items():
        e = entry_by_course.get(cid)
        if e is None or assign.get(cid) is None:
            continue
        for rid, n in rooms:
            if n > 0:
                rows.append(ExamRoom(exam_entry_id=e.id, room_id=rid, allocated_seats=n))
    db.add_all(rows)
    db.flush()
    for r in rows:
        exam_room_id[(r.exam_entry_id, r.room_id)] = r.id

    # Seats, slot by slot
    numbers = _student_numbers(db, {s for c in p.courses for s in c.students})
    room_seats = {r.id: r.seats for r in p.rooms}
    seat_rows = []
    by_slot: dict[int, list[int]] = defaultdict(list)
    for cid, s in assign.items():
        if s is not None and cid in alloc:
            by_slot[s].append(cid)
    for s, cids in by_slot.items():
        part = {c: [(rid, n) for rid, n in alloc[c] if n > 0] for c in cids}
        students = {c: order_students(list(p.course_by_id[c].students), numbers, schedule.seat_strategy.value,
                                      seed=schedule.id * 1000 + c) for c in cids}
        # Rooms missing from the active list (e.g. deactivated after a manual move) keep their size.
        seats_of = {rid: room_seats.get(rid, n) for c in cids for rid, n in part[c]}
        for rid, seats in _seat_safe(part, seats_of, students).items():
            for seat in seats:
                eid = entry_by_course[seat.course_id].id
                seat_rows.append({"exam_room_id": exam_room_id[(eid, rid)], "exam_entry_id": eid,
                                  "student_id": seat.student_id, "seat_no": seat.seat_no, "row_no": seat.row,
                                  "col_no": seat.col})
    if seat_rows:
        db.execute(insert(SeatPlan), seat_rows)

    # Duties
    if duties:
        db.execute(insert(InvigilatorDuty), [
            {"exam_slot_id": slot_ids[d.slot], "room_id": d.room_id, "teacher_id": d.teacher_id,
             "duty_role": (DutyRole.CHIEF if d.chief else DutyRole.ASSISTANT).value}
            for d in duties
        ])
    db.flush()


def _seat_safe(part, seats_of, students):
    """seat_plan, but rooms that are over-full (after a manual move) seat as many as fit."""
    try:
        return seat_plan(part, seats_of, students)
    except ValueError:
        out = {}
        trimmed = {}
        used: Counter[int] = Counter()
        for c, rooms in part.items():
            trimmed[c] = []
            for rid, n in rooms:
                take = max(0, min(n, seats_of[rid] - used[rid]))
                used[rid] += take
                trimmed[c].append((rid, take))
        multi = Counter(rid for rooms in trimmed.values() for rid, n in rooms if n)
        for c, rooms in trimmed.items():
            trimmed[c] = [(rid, min(n, seats_of[rid] // 2) if multi[rid] > 1 else n) for rid, n in rooms if n]
        try:
            out = seat_plan(trimmed, seats_of, students)
        except ValueError:
            out = {}
        return out


def _duty_fill(p: ExamProblem, assign, alloc, duties: list[Duty]) -> dict[int, tuple[int, int]]:
    seated: dict[tuple[int, int], int] = defaultdict(int)
    for cid, rooms in alloc.items():
        s = assign.get(cid)
        if s is None:
            continue
        for rid, n in rooms:
            seated[(s, rid)] += n
    fill: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for (s, _rid), n in seated.items():
        fill[s][0] += p.invigilators_needed(n)
    for d in duties:
        if (d.slot, d.room_id) in seated:
            fill[d.slot][1] += 1
    return {s: (a, b) for s, (a, b) in fill.items()}


def _refresh_stats(db: Session, schedule: ExamSchedule, p: ExamProblem, assign, alloc, duties: list[Duty],
                   **extra) -> None:
    loads = Counter(d.teacher_id for d in duties)
    fill = _duty_fill(p, assign, alloc, duties)
    stats = evaluate(p, assign, alloc, dict(loads), sum(max(0, a - b) for a, b in fill.values()))
    keep = {k: v for k, v in (schedule.stats or {}).items()
            if k in ("run", "config", "solver_status", "seconds", "room_retries", "edited", "repaired", "moved")}
    schedule.stats = {**keep, **stats, **extra}


# --- Loading a saved schedule ---------------------------------------------------------------------------

def get_schedule(db: Session, schedule_id: int) -> ExamSchedule:
    s = db.scalar(select(ExamSchedule).where(ExamSchedule.id == schedule_id)
                  .options(selectinload(ExamSchedule.slots), selectinload(ExamSchedule.entries)))
    if s is None:
        raise NotFound("Exam schedule not found.")
    return s


class Loaded:
    """A saved schedule as solver data: problem, assignment, allocation and duties."""

    def __init__(self, db: Session, schedule: ExamSchedule):
        self.schedule = schedule
        slots = sorted(schedule.slots, key=lambda s: (s.exam_date, s.start_time))
        self.slot_index = {s.id: i for i, s in enumerate(slots)}
        entries = list(schedule.entries)
        self.entry_by_course = {e.course_id: e for e in entries}
        courses, student_batch = exam_courses(db, schedule.semester_id, course_ids=[e.course_id for e in entries])
        known = {c.id for c in courses}
        # A course whose students all left still keeps its (empty) exam.
        missing = [e for e in entries if e.course_id not in known]
        if missing:
            from app.solver.exam_routine.problem import ExamCourse
            for c in db.scalars(select(Course).where(Course.id.in_([e.course_id for e in missing]))).all():
                courses.append(ExamCourse(c.id, c.code, c.title, c.department_id, (), frozenset(), bool(c.is_core)))
        all_rooms = {r.id: r for r in exam_rooms(db)}
        self.p = ExamProblem(
            courses=sorted(courses, key=lambda c: c.code),
            slots=[ExamSlotInfo(i, s.exam_date, s.start_time, s.end_time, s.id) for i, s in enumerate(slots)],
            rooms=list(all_rooms.values()), teachers=exam_teachers(db), min_gap_days=schedule.min_gap_days,
            max_per_day=schedule.max_exams_per_day, allow_shared_rooms=schedule.allow_shared_rooms,
            unavailable=unavailable_dates(db, schedule.start_date, schedule.end_date), student_batch=student_batch)
        self.assign: dict[int, int | None] = {
            e.course_id: self.slot_index.get(e.exam_slot_id) if e.exam_slot_id else None for e in entries}
        entry_ids = [e.id for e in entries]
        course_of_entry = {e.id: e.course_id for e in entries}
        self.alloc: dict[int, list[tuple[int, int]]] = defaultdict(list)
        self.exam_rooms = []
        if entry_ids:
            self.exam_rooms = db.scalars(select(ExamRoom).where(ExamRoom.exam_entry_id.in_(entry_ids))
                                         .order_by(ExamRoom.id)).all()
        for r in self.exam_rooms:
            self.alloc[course_of_entry[r.exam_entry_id]].append((r.room_id, r.allocated_seats))
        self.alloc = dict(self.alloc)
        self.duty_rows = db.scalars(select(InvigilatorDuty).where(
            InvigilatorDuty.exam_slot_id.in_(self.slot_index)).order_by(InvigilatorDuty.id)).all() if slots else []
        self.duties = [Duty(self.slot_index[d.exam_slot_id], d.room_id, d.teacher_id, d.duty_role == DutyRole.CHIEF)
                       for d in self.duty_rows]

    def issues(self) -> list[Issue]:
        return find_issues(self.p, self.assign, self.alloc, _duty_fill(self.p, self.assign, self.alloc, self.duties))


def summary(db: Session, schedule: ExamSchedule, issues: list[Issue] | None = None) -> ExamSummary:
    if issues is None:
        issues = Loaded(db, schedule).issues()
    author = db.get(User, schedule.generated_by) if schedule.generated_by else None
    depts = db.scalars(select(Department.code).join(ExamScheduleDepartment,
                                                    ExamScheduleDepartment.department_id == Department.id)
                       .where(ExamScheduleDepartment.schedule_id == schedule.id).order_by(Department.code)).all()
    return ExamSummary(
        id=schedule.id, semester_id=schedule.semester_id, title=schedule.title, exam_type=schedule.exam_type,
        variant=schedule.variant, status=schedule.status, start_date=schedule.start_date, end_date=schedule.end_date,
        min_gap_days=schedule.min_gap_days, max_exams_per_day=schedule.max_exams_per_day,
        allow_shared_rooms=schedule.allow_shared_rooms, seat_strategy=schedule.seat_strategy, departments=list(depts),
        score=schedule.score, stats=schedule.stats or {},
        errors=sum(i.severity == "error" for i in issues), warnings=sum(i.severity == "warning" for i in issues),
        generated_by=author.full_name if author else None, created_at=schedule.created_at,
        published_at=schedule.published_at,
    )


def days_off(db: Session, schedule: ExamSchedule) -> list[DayOffOut]:
    holidays = holidays_between(db, schedule.start_date, schedule.end_date)
    off = set(schedule.weekly_off_days or [])
    out = []
    d = schedule.start_date
    while d <= schedule.end_date:
        if d in holidays:
            out.append(DayOffOut(day=d, title=holidays[d]))
        elif d.weekday() in off:
            out.append(DayOffOut(day=d, title=f"Weekly off-day ({d:%A})"))
        d += timedelta(days=1)
    return out


def detail(db: Session, schedule: ExamSchedule, loaded: Loaded | None = None) -> ExamDetail:
    L = loaded or Loaded(db, schedule)
    p = L.p
    issues = L.issues()
    rooms = {r.id: r for r in db.scalars(select(Room)).all()}
    names = {t.id: t.name for t in p.teachers}
    entries = []
    for e in sorted(schedule.entries, key=lambda e: p.course_by_id[e.course_id].code if e.course_id in p.course_by_id else ""):
        c = p.course_by_id.get(e.course_id)
        entries.append(ExamEntryOut(
            id=e.id, course_id=e.course_id, course_code=c.code if c else "?", course_title=c.title if c else "",
            batches=list(c.batches) if c else [], department_id=c.department_id if c else 0,
            students=c.count if c else 0, is_core=e.is_core, is_locked=e.is_locked, slot_id=e.exam_slot_id,
            rooms=[RoomAllocOut(room_id=rid, room_code=rooms[rid].code if rid in rooms else "?", seats=n)
                   for rid, n in L.alloc.get(e.course_id, [])],
        ))
    loads = Counter(d.teacher_id for d in L.duties)
    return ExamDetail(
        schedule=summary(db, schedule, issues),
        slots=[ExamSlotOut(id=s.id, index=s.index, day=s.day, start=s.start, end=s.end) for s in p.slots],
        days_off=days_off(db, schedule), entries=entries, rooms=[_room_brief(r) for r in p.rooms],
        duties=[DutyOut(id=d.id, slot_id=d.exam_slot_id, room_id=d.room_id,
                        room_code=rooms[d.room_id].code if d.room_id in rooms else "?", teacher_id=d.teacher_id,
                        teacher_name=names.get(d.teacher_id, "?"), role=d.duty_role) for d in L.duty_rows],
        teachers=[TeacherLoad(id=t.id, name=t.name, duties=loads.get(t.id, 0),
                              unavailable=sorted(p.unavailable.get(t.id, set()))) for t in p.teachers],
        clashes=[ClashPair(a=a, b=b, students=n) for (a, b), n in sorted(p.shared.items())],
        groups=_groups_out(p), issues=[_issue_out(i, p) for i in issues],
    )


# --- Editing -------------------------------------------------------------------------------------------

def _editable(schedule: ExamSchedule) -> None:
    if schedule.status not in EDITABLE:
        raise Conflict("Published and archived exam schedules can't be changed. Generate a new one instead.")


def _after_change(db: Session, schedule: ExamSchedule, L: Loaded, *, reallocate: bool = True, **extra) -> None:
    if reallocate:
        alloc, _failed = allocate_all(L.p, {c: s for c, s in L.assign.items() if s is not None})
        duties, _fill = assign_duties(L.p, L.assign, alloc)
        _write_allocation(db, schedule, L.p, L.assign, alloc, duties)
        L.alloc, L.duties = alloc, duties
    _refresh_stats(db, schedule, L.p, L.assign, L.alloc, L.duties, **extra)
    if schedule.status == PlanStatus.APPROVED:
        schedule.status = PlanStatus.DRAFT  # changed after approval: needs approving again


def move_entry(db: Session, schedule: ExamSchedule, entry_id: int, *, slot_id: int | None, is_locked: bool | None,
               actor: User, request=None) -> None:
    _editable(schedule)
    entry = next((e for e in schedule.entries if e.id == entry_id), None)
    if entry is None:
        raise NotFound("Exam not found in this schedule.")
    L = Loaded(db, schedule)
    code = L.p.course_by_id[entry.course_id].code if entry.course_id in L.p.course_by_id else str(entry.course_id)
    before = {"slot": _slot_text(L, entry.exam_slot_id), "locked": entry.is_locked}
    moved = slot_id is not None and slot_id != entry.exam_slot_id
    if slot_id is not None:
        if slot_id not in L.slot_index:
            raise NotFound("That exam slot isn't part of this schedule.")
        entry.exam_slot_id = slot_id
        entry.duration_min = _minutes(L.p.slots[L.slot_index[slot_id]])
        L.assign[entry.course_id] = L.slot_index[slot_id]
    if is_locked is not None:
        entry.is_locked = is_locked
    elif moved:
        entry.is_locked = True  # a hand-placed exam is kept by later repairs
    db.flush()
    _after_change(db, schedule, L, reallocate=moved, edited=True)
    after = {"slot": _slot_text(L, entry.exam_slot_id), "locked": entry.is_locked}
    record(db, actor, "move_exam", "exam_schedule", schedule.id, request=request,
           before={"label": code, **{k: v for k, v in before.items() if before[k] != after[k]}},
           after={"label": code, **{k: v for k, v in after.items() if before[k] != after[k]}})


def _slot_text(L: Loaded, slot_id: int | None) -> str | None:
    if slot_id is None or slot_id not in L.slot_index:
        return None
    return L.p.slots[L.slot_index[slot_id]].text


def repair(db: Session, schedule: ExamSchedule, actor: User, *, time_limit: int = 10, request=None) -> int:
    """Re-place only the exams involved in a rule break; locked and untouched exams stay. Returns moves."""
    _editable(schedule)
    L = Loaded(db, schedule)
    errors = [i for i in L.issues() if i.severity == "error" and i.kind in ("clash", "daily_limit", "gap",
                                                                           "unscheduled", "no_seats", "room_full")]
    if not errors:
        raise ServiceError("This schedule has no conflicts to repair.", status_code=422)
    bad = {c for i in errors for c in i.course_ids}
    # Keep everything else, but a locked exam in a conflict stays put while its partners move.
    locked = {e.course_id for e in schedule.entries if e.is_locked}
    loose = {c for c in bad if c not in locked} or bad
    L.p.fixed = {c: s for c, s in L.assign.items() if s is not None and c not in loose}
    L.p.hints = {c: s for c, s in L.assign.items() if s is not None}
    try:
        [sol] = solve(L.p, alternatives=1, time_limit=float(time_limit))
    except NoSolution as exc:
        raise ServiceError(f"Repair failed: {exc.message} Generate a new schedule instead.", status_code=422) from exc
    moved = 0
    for e in schedule.entries:
        new = sol.assign.get(e.course_id)
        if new is not None and L.assign.get(e.course_id) != new:
            moved += 1
            e.exam_slot_id = L.p.slots[new].id
            e.duration_min = _minutes(L.p.slots[new])
    L.assign = dict(sol.assign)
    _write_allocation(db, schedule, L.p, L.assign, sol.alloc, sol.duties)
    L.alloc, L.duties = sol.alloc, sol.duties
    _refresh_stats(db, schedule, L.p, L.assign, L.alloc, L.duties, repaired=True, moved=moved)
    if schedule.status == PlanStatus.APPROVED:
        schedule.status = PlanStatus.DRAFT
    record(db, actor, "repair", "exam_schedule", schedule.id, request=request,
           after={"label": schedule.title, "moved": moved})
    return moved


def reallocate(db: Session, schedule: ExamSchedule, actor: User, request=None) -> None:
    """Rebuild rooms, seats and duties from scratch (e.g. after room or leave changes)."""
    _editable(schedule)
    L = Loaded(db, schedule)
    _after_change(db, schedule, L)
    record(db, actor, "reallocate", "exam_schedule", schedule.id, request=request, after={"label": schedule.title})


def set_duty(db: Session, schedule: ExamSchedule, duty_id: int, teacher_id: int, actor: User, request=None) -> None:
    if schedule.status not in LIVE:
        raise Conflict("Archived exam schedules can't be changed.")
    L = Loaded(db, schedule)
    duty = next((d for d in L.duty_rows if d.id == duty_id), None)
    if duty is None:
        raise NotFound("Duty not found in this schedule.")
    t = L.p.teacher_by_id.get(teacher_id)
    if t is None:
        raise NotFound("Teacher not found.")
    if teacher_id == duty.teacher_id:
        return
    day = L.p.slots[L.slot_index[duty.exam_slot_id]].day
    if day in L.p.unavailable.get(teacher_id, set()):
        raise Conflict(f"{t.name} is on approved leave on {day:%a %d %b}.")
    if any(d.teacher_id == teacher_id and d.exam_slot_id == duty.exam_slot_id for d in L.duty_rows):
        raise Conflict(f"{t.name} already has a duty in this exam slot.")
    same_day = sum(1 for d in L.duty_rows if d.teacher_id == teacher_id
                   and L.p.slots[L.slot_index[d.exam_slot_id]].day == day)
    if same_day >= MAX_DUTIES_PER_DAY:
        raise Conflict(f"{t.name} already has {MAX_DUTIES_PER_DAY} duties on {day:%a %d %b}.")
    old = duty.teacher_id
    duty.teacher_id = teacher_id
    _fix_chiefs(db, L, duty.exam_slot_id, duty.room_id)
    L.duties = [Duty(L.slot_index[d.exam_slot_id], d.room_id, d.teacher_id, d.duty_role == DutyRole.CHIEF)
                for d in L.duty_rows]
    _refresh_stats(db, schedule, L.p, L.assign, L.alloc, L.duties)
    room = db.get(Room, duty.room_id)
    when = L.p.slots[L.slot_index[duty.exam_slot_id]].text
    old_name = L.p.teacher_by_id[old].name if old in L.p.teacher_by_id else "?"
    if schedule.status == PlanStatus.PUBLISHED:
        notify(db, [teacher_id], "exam_duty", f"New invigilation duty: {when}",
               f"Room {room.code} ({schedule.title}).", "/teacher/exam-duty")
        notify(db, [old], "exam_duty", f"Invigilation duty removed: {when}",
               f"Room {room.code} ({schedule.title}) was given to {t.name}.", "/teacher/exam-duty")
    record(db, actor, "reassign_duty", "exam_schedule", schedule.id, request=request,
           before={"label": f"{room.code} {when}", "teacher": old_name},
           after={"label": f"{room.code} {when}", "teacher": t.name})


def _fix_chiefs(db: Session, L: Loaded, slot_id: int, room_id: int) -> None:
    here = [d for d in L.duty_rows if d.exam_slot_id == slot_id and d.room_id == room_id]
    here.sort(key=lambda d: (-(L.p.teacher_by_id[d.teacher_id].rank if d.teacher_id in L.p.teacher_by_id else 0),
                             L.p.teacher_by_id[d.teacher_id].name if d.teacher_id in L.p.teacher_by_id else ""))
    for i, d in enumerate(here):
        d.duty_role = DutyRole.CHIEF if i == 0 else DutyRole.ASSISTANT
    db.flush()


# --- Status ----------------------------------------------------------------------------------------------

def approve(db: Session, schedule: ExamSchedule, actor: User, request=None) -> None:
    _editable(schedule)
    _blocking(Loaded(db, schedule).issues())
    schedule.status = PlanStatus.APPROVED
    record(db, actor, "approve", "exam_schedule", schedule.id, after={"label": schedule.title}, request=request)


def publish(db: Session, schedule: ExamSchedule, actor: User, request=None) -> dict:
    if schedule.status == PlanStatus.PUBLISHED:
        raise Conflict("This exam schedule is already published.")
    if schedule.status == PlanStatus.ARCHIVED:
        raise Conflict("Archived exam schedules can't be published.")
    L = Loaded(db, schedule)
    _blocking(L.issues())
    for other in db.scalars(select(ExamSchedule).where(
            ExamSchedule.semester_id == schedule.semester_id, ExamSchedule.exam_type == schedule.exam_type,
            ExamSchedule.status == PlanStatus.PUBLISHED, ExamSchedule.id != schedule.id)).all():
        other.status = PlanStatus.ARCHIVED
    schedule.status = PlanStatus.PUBLISHED
    schedule.published_at = utcnow()
    cards = issue_admit_cards(db, schedule, L)
    students = {s for c in L.p.courses for s in c.students}
    sent = notify(db, students, "exam_published", f"{schedule.title}: exam routine and seat plan are out",
                  "See your exam dates, rooms and seats, and download your admit card.", "/student/exams")
    duty_count = Counter(d.teacher_id for d in L.duties)
    for tid, n in duty_count.items():
        sent += notify(db, [tid], "exam_duty", f"{schedule.title}: you have {n} invigilation dut{'y' if n == 1 else 'ies'}",
                       "See dates, rooms and co-invigilators.", "/teacher/exam-duty")
    record(db, actor, "publish", "exam_schedule", schedule.id, request=request,
           after={"label": schedule.title, "admit_cards": cards, "notified": sent})
    return {"admit_cards": cards, "notified": sent}


def issue_admit_cards(db: Session, schedule: ExamSchedule, L: Loaded) -> int:
    db.execute(delete(AdmitCard).where(AdmitCard.schedule_id == schedule.id))
    students = sorted({s for c in L.p.courses for s in c.students})
    now = utcnow()
    rows = [{"schedule_id": schedule.id, "student_id": sid, "issued_at": now,
             "serial_no": f"AC{schedule.id}-{secrets.token_hex(5).upper()}"} for sid in students]
    if rows:
        db.execute(insert(AdmitCard), rows)
    return len(rows)


def delete_schedule(db: Session, schedule: ExamSchedule, actor: User, request=None) -> None:
    if schedule.status == PlanStatus.PUBLISHED:
        raise Conflict("The published exam schedule can't be deleted. Publish another one first.")
    record(db, actor, "delete", "exam_schedule", schedule.id, before={"label": schedule.title}, request=request)
    entry_ids = [e.id for e in schedule.entries]
    if entry_ids:
        db.execute(delete(SeatPlan).where(SeatPlan.exam_entry_id.in_(entry_ids)))
    db.delete(schedule)


# --- Seat maps -------------------------------------------------------------------------------------------

def seat_map(db: Session, schedule: ExamSchedule, slot_id: int, room_id: int, *,
             viewer_student: int | None = None) -> SeatMapOut:
    """One room in one slot. Students see codes only, plus their own seat."""
    slot = next((s for s in schedule.slots if s.id == slot_id), None)
    room = db.get(Room, room_id)
    if slot is None or room is None:
        raise NotFound("That room or exam slot isn't in this schedule.")
    entry_ids = [e.id for e in schedule.entries if e.exam_slot_id == slot_id]
    if not entry_ids:
        raise NotFound("No exam in that slot.")
    rows = db.execute(
        select(SeatPlan, Course.code, Course.title, StudentProfile.student_no, User.full_name)
        .join(ExamEntry, ExamEntry.id == SeatPlan.exam_entry_id)
        .join(Course, Course.id == ExamEntry.course_id)
        .join(ExamRoom, ExamRoom.id == SeatPlan.exam_room_id)
        .join(StudentProfile, StudentProfile.user_id == SeatPlan.student_id)
        .join(User, User.id == SeatPlan.student_id)
        .where(SeatPlan.exam_entry_id.in_(entry_ids), ExamRoom.room_id == room_id)
        .order_by(SeatPlan.row_no, SeatPlan.col_no)).all()
    if not rows:
        raise NotFound("No students are seated in that room for this slot.")
    seats_cap = room.exam_capacity or len(rows)
    nrows, ncols = layout(seats_cap)
    nrows = max(nrows, max(r[0].row_no for r in rows) + 1)
    ncols = max(ncols, max(r[0].col_no for r in rows) + 1)
    admin_view = viewer_student is None
    seats = []
    by_course: dict[str, list[str]] = defaultdict(list)
    titles = {}
    for sp, code, title, sno, name in rows:
        mine = sp.student_id == viewer_student
        seats.append(SeatOut(row=sp.row_no, col=sp.col_no, seat_no=sp.seat_no, course_code=code,
                             student_id=sp.student_id if admin_view or mine else None,
                             student_no=sno if admin_view or mine else None,
                             name=name if admin_view or mine else None, mine=mine))
        by_course[code].append(sno)
        titles[code] = title
    door = [DoorListRow(course_code=c, course_title=titles[c], count=len(v), first=min(v), last=max(v))
            for c, v in sorted(by_course.items())]
    teachers = db.execute(select(User.full_name, InvigilatorDuty.duty_role).join(
        InvigilatorDuty, InvigilatorDuty.teacher_id == User.id).where(
        InvigilatorDuty.exam_slot_id == slot_id, InvigilatorDuty.room_id == room_id)).all()
    inv = [f"{n} (chief)" if r == DutyRole.CHIEF else n
           for n, r in sorted(teachers, key=lambda x: x[1] != DutyRole.CHIEF)]
    return SeatMapOut(
        schedule_id=schedule.id,
        slot=ExamSlotOut(id=slot.id, index=0, day=slot.exam_date, start=slot.start_time, end=slot.end_time),
        room=ExamRoomBrief(id=room.id, code=room.code, building=room.building, floor=room.floor,
                           seats=room.exam_capacity, room_type=room.room_type.value),
        rows=nrows, cols=ncols, seats=seats, door_list=door, invigilators=inv if admin_view else [],
    )


# --- Teachers' unavailable dates -----------------------------------------------------------------------

def duties_on(db: Session, teacher_id: int, day: date) -> list[InvigilatorDuty]:
    return list(db.scalars(select(InvigilatorDuty).join(ExamSlot, ExamSlot.id == InvigilatorDuty.exam_slot_id)
                           .join(ExamSchedule, ExamSchedule.id == ExamSlot.schedule_id)
                           .where(InvigilatorDuty.teacher_id == teacher_id, ExamSlot.exam_date == day,
                                  ExamSchedule.status.in_(LIVE))).all())


def unavailable_out(db: Session, row: TeacherUnavailableDate) -> UnavailableOut:
    t = db.get(User, row.teacher_id)
    return UnavailableOut(id=row.id, teacher_id=row.teacher_id, teacher_name=t.full_name if t else "?", day=row.day,
                          reason=row.reason, status=row.status, created_at=row.created_at,
                          affected_duties=len(duties_on(db, row.teacher_id, row.day))
                          if row.status != ReviewStatus.REJECTED else 0)


def release_duties(db: Session, teacher_id: int, day: date, actor: User) -> tuple[int, int]:
    """The teacher can't come on `day`: hand each of their duties that day to the least-loaded
    free teacher. Returns (reassigned, left unfilled)."""
    moved = unfilled = 0
    for duty in duties_on(db, teacher_id, day):
        slot = db.get(ExamSlot, duty.exam_slot_id)
        schedule = get_schedule(db, slot.schedule_id)
        L = Loaded(db, schedule)
        L.p.unavailable.setdefault(teacher_id, set()).add(day)
        busy_slot = {d.teacher_id for d in L.duty_rows if d.exam_slot_id == duty.exam_slot_id}
        per_day = Counter(d.teacher_id for d in L.duty_rows if L.p.slots[L.slot_index[d.exam_slot_id]].day == day)
        load = Counter(d.teacher_id for d in L.duty_rows)
        room = db.get(Room, duty.room_id)
        dept_here = {L.p.course_by_id[c].department_id for c, rooms in L.alloc.items()
                     if L.assign.get(c) == L.slot_index[duty.exam_slot_id] and any(r == duty.room_id for r, _ in rooms)}
        candidates = [t for t in L.p.teachers if t.id != teacher_id and t.id not in busy_slot
                      and day not in L.p.unavailable.get(t.id, set()) and per_day[t.id] < MAX_DUTIES_PER_DAY]
        candidates.sort(key=lambda t: (per_day[t.id], load[t.id], t.department_id not in dept_here, t.name))
        when = L.p.slots[L.slot_index[duty.exam_slot_id]].text
        if candidates:
            new = candidates[0]
            duty.teacher_id = new.id
            _fix_chiefs(db, L, duty.exam_slot_id, duty.room_id)
            moved += 1
            if schedule.status == PlanStatus.PUBLISHED:
                notify(db, [new.id], "exam_duty", f"New invigilation duty: {when}",
                       f"Room {room.code} ({schedule.title}), replacing a colleague on leave.", "/teacher/exam-duty")
        else:
            db.delete(duty)
            unfilled += 1
            notify(db, _admins(db), "exam_duty", f"No invigilator free for room {room.code}, {when}",
                   f"{schedule.title}: assign one by hand.", f"/admin/seat-plan?schedule={schedule.id}")
        db.flush()
        L2 = Loaded(db, schedule)
        _refresh_stats(db, schedule, L2.p, L2.assign, L2.alloc, L2.duties)
    return moved, unfilled


def _admins(db: Session) -> list[int]:
    return admin_ids(db)


# --- Personal views ---------------------------------------------------------------------------------------

def published_schedules(db: Session, semester_id: int | None = None) -> list[ExamSchedule]:
    stmt = select(ExamSchedule).where(ExamSchedule.status == PlanStatus.PUBLISHED)
    if semester_id:
        stmt = stmt.where(ExamSchedule.semester_id == semester_id)
    return list(db.scalars(stmt.options(selectinload(ExamSchedule.slots), selectinload(ExamSchedule.entries))
                           .order_by(ExamSchedule.start_date)).all())


def section_label(db: Session, section_id: int) -> str:
    s = db.get(Section, section_id)
    return s.label if s else ""

