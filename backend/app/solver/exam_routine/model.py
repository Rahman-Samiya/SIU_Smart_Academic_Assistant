"""Exam routine solver (OR-Tools CP-SAT), in three stages:

1. Times: each course gets one exam slot. Hard rules per student group: no two exams at
   once, at most `max_per_day` a day, at least `min_gap_days` free days between exam days,
   and every slot fits in the exam seats and the invigilators free that day. Soft goals:
   core courses get an extra preparation day, fewer students on the minimum gap, and
   morning slots before afternoon ones (so batches sit in parallel and the period stays short).
2. Rooms (per slot): split each course across rooms by seat count, using as few rooms
   and splits as possible. When rooms may be shared, two courses alternate by column.
   If a slot can't be seated, that combination of courses is forbidden and stage 1 re-runs.
3. Invigilators: fill every room's duty positions with teachers who are free that slot and
   haven't asked for the day off, balancing load and avoiding two duties on one day.
"""
from __future__ import annotations

import time as clock
from collections import defaultdict
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from app.solver.exam_routine.problem import MAX_DUTIES_PER_DAY, MIN_SPLIT, ExamProblem

W_TIGHT = 3  # per student sitting two exams with only the minimum gap
W_CORE = 6  # per student without an extra preparation day before a core exam
W_LATE = 1  # per student per later slot of the day
W_STAFF = 50  # per student beyond what the free invigilators can watch
# Conservative students per invigilator when checking a slot can be staffed (smallest room / 1).
STAFF_RATIO = 28


class NoSolution(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class Duty:
    slot: int
    room_id: int
    teacher_id: int
    chief: bool


@dataclass
class ExamSolution:
    assign: dict[int, int]  # course id -> slot index
    alloc: dict[int, list[tuple[int, int]]]  # course id -> [(room id, seats)]
    duties: list[Duty]
    unfilled: dict[int, tuple[int, int]]  # slot -> (needed, placed)
    status: str
    objective: int
    seconds: float
    room_retries: int = 0
    extra: dict = field(default_factory=dict)


# --- Stage 1: times -------------------------------------------------------------------------------------

class _TimeModel:
    def __init__(self, p: ExamProblem, workers: int):
        self.p = p
        self.workers = workers
        m = self.m = cp_model.CpModel()
        S = range(len(p.slots))
        self.x = {(c.id, s): m.new_bool_var(f"x_{c.id}_{s}") for c in p.courses for s in S}
        for c in p.courses:
            m.add_exactly_one(self.x[c.id, s] for s in S)
            if c.id in p.fixed:
                m.add(self.x[c.id, p.fixed[c.id]] == 1)
            if c.id in p.hints:
                for s in S:
                    m.add_hint(self.x[c.id, s], int(s == p.hints[c.id]))

        day_index = {d: i for i, d in enumerate(p.days)}
        # e[g, day] = the group has an exam that day
        self.e = {}
        penalties = []
        for gi, g in enumerate(p.groups):
            for d, slots in p.slots_on.items():
                e = self.e[gi, d] = m.new_bool_var(f"e_{gi}_{day_index[d]}")
                todays = [self.x[c, s] for c in g.courses for s in slots]
                for v in todays:
                    m.add_implication(v, e)
                m.add(sum(todays) <= p.max_per_day)
                m.add(sum(todays) >= e)
                for s in slots:  # no two exams of the group at once
                    m.add_at_most_one(self.x[c, s] for c in g.courses)
            # Gap: any min_gap + 1 consecutive calendar days hold at most one exam day.
            if p.min_gap_days > 0:
                for d in p.days:
                    window = [self.e[gi, x] for x in p.days if 0 <= (x - d).days <= p.min_gap_days]
                    if len(window) > 1:
                        m.add_at_most_one(window)
            # Soft: exam days exactly at the minimum distance.
            step = p.min_gap_days + 1
            for d in p.days:
                nxt = next((x for x in p.days if (x - d).days == step), None)
                if nxt is not None:
                    t = m.new_bool_var("")
                    m.add(t >= self.e[gi, d] + self.e[gi, nxt] - 1)
                    penalties.append(W_TIGHT * g.size * t)
            # Soft: a core exam wants one more free day before it.
            for cid in g.courses:
                if not p.course_by_id[cid].is_core:
                    continue
                for d, slots in p.slots_on.items():
                    prev = next((x for x in p.days if (d - x).days == step), None)
                    if prev is None:
                        continue
                    on_d = sum(self.x[cid, s] for s in slots)
                    q = m.new_bool_var("")
                    m.add(q >= on_d + self.e[gi, prev] - 1)
                    penalties.append(W_CORE * g.size * q)

        # Seats per slot, invigilators per slot, and (without sharing) no more courses than rooms.
        cap = p.total_seats
        for s in S:
            seated = sum(c.count * self.x[c.id, s] for c in p.courses)
            m.add(seated <= cap)
            if p.teachers:  # soft: a shortage of invigilators is a warning, not a failure
                free = sum(p.slots[s].day not in p.unavailable.get(t.id, set()) for t in p.teachers)
                over = m.new_int_var(0, cap, "")
                m.add(over >= seated - free * STAFF_RATIO)
                penalties.append(W_STAFF * over)
            if not p.allow_shared_rooms:
                m.add(sum(self.x[c.id, s] for c in p.courses) <= len(p.rooms))
        for d, slots in p.slots_on.items():
            for k, s in enumerate(sorted(slots, key=lambda i: p.slots[i].start)):
                if k:
                    penalties.extend(W_LATE * k * c.count * self.x[c.id, s] for c in p.courses)
        self.objective = sum(penalties)
        m.minimize(self.objective)

    def forbid(self, slot: int, course_ids: list[int]) -> None:
        """Rooms couldn't seat this combination in this slot: never pick it again."""
        self.m.add(sum(self.x[c, slot] for c in course_ids) <= len(course_ids) - 1)

    def differ_from(self, assign: dict[int, int], share: float) -> None:
        keep = int(len(assign) * (1 - share))
        self.m.add(sum(self.x[c, s] for c, s in assign.items()) <= keep)

    def solve(self, time_limit: float) -> tuple[dict[int, int], str, int]:
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(1.0, time_limit)
        solver.parameters.num_workers = self.workers
        solver.parameters.random_seed = 7
        status = solver.solve(self.m)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            name = "no schedule exists" if status == cp_model.INFEASIBLE else "no schedule found in time"
            raise NoSolution(name)
        assign = {c.id: next(s for s in range(len(self.p.slots)) if solver.value(self.x[c.id, s]))
                  for c in self.p.courses}
        return assign, solver.status_name(status).lower(), int(solver.objective_value)


# --- Stage 2: rooms -------------------------------------------------------------------------------------

def allocate_slot(p: ExamProblem, course_ids: list[int], time_limit: float = 3.0
                  ) -> dict[int, list[tuple[int, int]]] | None:
    """Rooms for the courses in one slot. None when they can't all be seated."""
    if not course_ids:
        return {}
    courses = [p.course_by_id[c] for c in course_ids]
    if sum(c.count for c in courses) > p.total_seats:
        return None
    m = cp_model.CpModel()
    R = p.rooms
    u, a = {}, {}
    used = {r.id: m.new_bool_var(f"used_{r.id}") for r in R}
    shared = {r.id: m.new_bool_var(f"sh_{r.id}") for r in R}
    for c in courses:
        for r in R:
            u[c.id, r.id] = m.new_bool_var("")
            a[c.id, r.id] = m.new_int_var(0, r.seats, "")
            m.add(a[c.id, r.id] <= r.seats * u[c.id, r.id])
            m.add(a[c.id, r.id] >= min(MIN_SPLIT, c.count) * u[c.id, r.id])
            m.add_implication(u[c.id, r.id], used[r.id])
            # In a shared room each course gets every other column: at most half the seats.
            half = r.seats // 2
            m.add(a[c.id, r.id] <= half + (r.seats - half) * (1 - shared[r.id]))
        m.add(sum(a[c.id, r.id] for r in R) == c.count)
    limit = 2 if p.allow_shared_rooms else 1
    for r in R:
        here = [u[c.id, r.id] for c in courses]
        m.add(sum(here) <= 1 + shared[r.id] * (limit - 1))
        m.add(sum(a[c.id, r.id] for c in courses) <= r.seats)
        m.add(used[r.id] <= sum(here))
        if limit == 1:
            m.add(shared[r.id] == 0)
    # Fewest rooms (= fewest invigilators), then fewest splits, then keep a course in one building.
    building = {r.id: r.building for r in R}
    spread = []
    for c in courses:
        for b in set(building.values()):
            in_b = m.new_bool_var("")
            for r in R:
                if building[r.id] == b:
                    m.add_implication(u[c.id, r.id], in_b)
            spread.append(in_b)
    # Sharing is a small bonus: two papers side by side make copying harder.
    # Then the smallest rooms that do the job (a 10-student remainder goes to a classroom, not a hall).
    main = (1000 * sum(used.values()) + 100 * sum(u.values()) + 30 * sum(spread)
            - 5 * sum(shared.values()) + sum(r.seats * used[r.id] for r in R))
    # Tie-break, never worth one unit of the goals above: fill the bigger rooms first, so a split
    # is always "60 + 10", not "55 + 15", whatever the solver happens to find first.
    top = max(r.seats for r in R)
    fill = sum(a[c.id, r.id] * (top - r.seats) for c in courses for r in R)
    m.minimize((top * sum(c.count for c in courses) + 1) * main + fill)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = 4
    solver.parameters.random_seed = 3
    status = solver.solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    out: dict[int, list[tuple[int, int]]] = {}
    for c in courses:
        # Biggest share first, so roll numbers start in the course's main room.
        out[c.id] = sorted(((r.id, solver.value(a[c.id, r.id])) for r in R if solver.value(a[c.id, r.id]) > 0),
                           key=lambda x: -x[1])
    return out


def allocate_greedy(p: ExamProblem, course_ids: list[int]) -> dict[int, list[tuple[int, int]]]:
    """Best effort when a slot is over capacity (after a manual move): biggest courses first,
    biggest rooms first. Students left over are reported by the validator."""
    free = {r.id: r.seats for r in sorted(p.rooms, key=lambda r: -r.seats)}
    out: dict[int, list[tuple[int, int]]] = {}
    for c in sorted((p.course_by_id[x] for x in course_ids), key=lambda c: -c.count):
        left = c.count
        out[c.id] = []
        for rid in list(free):
            if left == 0:
                break
            if free[rid] == 0:
                continue
            take = min(left, free[rid])
            out[c.id].append((rid, take))
            free[rid] -= take
            left -= take
    return out


def allocate_all(p: ExamProblem, assign: dict[int, int]) -> tuple[dict[int, list[tuple[int, int]]], list[int]]:
    """Rooms for every slot. Returns (allocation, slots that had to fall back to greedy)."""
    by_slot: dict[int, list[int]] = defaultdict(list)
    for c, s in assign.items():
        if s is not None:
            by_slot[s].append(c)
    out: dict[int, list[tuple[int, int]]] = {}
    failed = []
    for s, cs in sorted(by_slot.items()):
        got = allocate_slot(p, sorted(cs))
        if got is None:
            failed.append(s)
            got = allocate_greedy(p, cs)
        out.update(got)
    return out, failed


# --- Stage 3: invigilators -------------------------------------------------------------------------------

def assign_duties(p: ExamProblem, assign: dict[int, int], alloc: dict[int, list[tuple[int, int]]],
                  time_limit: float = 5.0, keep: list[Duty] | None = None
                  ) -> tuple[list[Duty], dict[int, tuple[int, int]]]:
    """Fill invigilator positions. `keep` = duties to preserve where still valid (used when
    re-assigning after a teacher becomes unavailable). Returns (duties, slot -> (needed, placed))."""
    seated: dict[tuple[int, int], int] = defaultdict(int)
    for cid, rooms in alloc.items():
        s = assign.get(cid)
        if s is None:
            continue
        for rid, n in rooms:
            seated[(s, rid)] += n
    positions = sorted(seated)  # (slot, room)
    need = {pos: p.invigilators_needed(seated[pos]) for pos in positions}
    if not positions or not p.teachers:
        fill = defaultdict(lambda: [0, 0])
        for (s, _r), n in need.items():
            fill[s][0] += n
        return [], {s: (a, b) for s, (a, b) in fill.items()}

    m = cp_model.CpModel()
    T = p.teachers
    y = {}
    for t in T:
        off = p.unavailable.get(t.id, set())
        for pos in positions:
            if p.slots[pos[0]].day not in off:
                y[t.id, pos] = m.new_bool_var("")
    short = []
    for pos in positions:
        here = [y[t.id, pos] for t in T if (t.id, pos) in y]
        m.add(sum(here) <= need[pos])
        gap = m.new_int_var(0, need[pos], "")
        m.add(gap == need[pos] - sum(here))
        short.append(gap)
    slots_used = sorted({s for s, _ in positions})
    days = sorted({p.slots[s].day for s in slots_used})
    loads = []
    doubles = []
    mismatch = []
    dept_of_room: dict[tuple[int, int], set[int]] = defaultdict(set)
    for cid, rooms in alloc.items():
        s = assign.get(cid)
        for rid, _ in rooms:
            dept_of_room[(s, rid)].add(p.course_by_id[cid].department_id)
    for t in T:
        mine = [(pos, v) for (tid, pos), v in y.items() if tid == t.id]
        for s in slots_used:
            m.add_at_most_one(v for pos, v in mine if pos[0] == s)
        for d in days:
            today = [v for pos, v in mine if p.slots[pos[0]].day == d]
            if len(today) > 1:
                m.add(sum(today) <= MAX_DUTIES_PER_DAY)
                two = m.new_bool_var("")
                m.add(sum(today) <= 1 + two)
                doubles.append(two)
        load = m.new_int_var(0, len(positions), "")
        m.add(load == sum(v for _, v in mine))
        loads.append(load)
        mismatch.extend(v for pos, v in mine if t.department_id not in dept_of_room[pos])
        if keep:
            for k in keep:
                if k.teacher_id == t.id and (t.id, (k.slot, k.room_id)) in y:
                    m.add_hint(y[t.id, (k.slot, k.room_id)], 1)
    top = m.new_int_var(0, len(positions), "top")
    low = m.new_int_var(0, len(positions), "low")
    m.add_max_equality(top, loads)
    m.add_min_equality(low, loads)
    kept = []
    if keep:
        for k in keep:
            v = y.get((k.teacher_id, (k.slot, k.room_id)))
            if v is not None:
                kept.append(v)
    m.minimize(10_000 * sum(short) + 200 * (top - low) + 40 * sum(doubles) + 2 * sum(mismatch)
               - 500 * sum(kept))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = 8
    solver.parameters.random_seed = 5
    status = solver.solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):  # pragma: no cover - always feasible (<= need)
        return [], {}
    duties: list[Duty] = []
    for pos in positions:
        here = [t for t in T if (t.id, pos) in y and solver.value(y[t.id, pos])]
        here.sort(key=lambda t: (-t.rank, t.name))
        duties.extend(Duty(pos[0], pos[1], t.id, i == 0) for i, t in enumerate(here))
    fill: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for pos in positions:
        fill[pos[0]][0] += need[pos]
    for d in duties:
        fill[d.slot][1] += 1
    return duties, {s: (a, b) for s, (a, b) in fill.items()}


# --- Whole pipeline ------------------------------------------------------------------------------------

def solve(p: ExamProblem, *, alternatives: int = 1, time_limit: float = 10.0, workers: int = 8,
          diversity: float = 0.3, max_room_retries: int = 8) -> list[ExamSolution]:
    out: list[ExamSolution] = []
    model = _TimeModel(p, workers)
    for k in range(alternatives):
        started = clock.perf_counter()
        retries = 0
        while True:
            try:
                assign, status, objective = model.solve(time_limit)
            except NoSolution as exc:
                if k == 0:
                    raise NoSolution(_explain(p, exc.message)) from exc
                return out  # no further distinct alternative: return what we have
            by_slot: dict[int, list[int]] = defaultdict(list)
            for c, s in assign.items():
                by_slot[s].append(c)
            alloc: dict[int, list[tuple[int, int]]] = {}
            bad = None
            for s, cs in sorted(by_slot.items()):
                got = allocate_slot(p, sorted(cs))
                if got is None:
                    bad = (s, cs)
                    break
                alloc.update(got)
            if bad is None:
                break
            retries += 1
            if retries > max_room_retries:
                raise NoSolution("The rooms can't seat the exams that must run together. Add exam rooms or days.")
            model.forbid(*bad)
        duties, fill = assign_duties(p, assign, alloc)
        out.append(ExamSolution(assign=assign, alloc=alloc, duties=duties, unfilled=fill, status=status,
                                objective=objective, seconds=round(clock.perf_counter() - started, 2),
                                room_retries=retries))
        if k + 1 < alternatives:
            model.differ_from(assign, diversity)
    return out


def _explain(p: ExamProblem, base: str) -> str:
    if base == "no schedule found in time":
        return "No exam schedule was found in the time allowed. Give the solver more time or a longer period."
    biggest = max(p.groups, key=lambda g: len(g.courses), default=None)
    hint = (f" The busiest students ({biggest.label}) sit {len(biggest.courses)} exams." if biggest else "")
    return ("No exam schedule satisfies every rule." + hint +
            " Try a longer period, a smaller gap, more exams per day or more exam slots per day.")
