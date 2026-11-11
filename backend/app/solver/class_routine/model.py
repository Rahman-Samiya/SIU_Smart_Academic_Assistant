"""CP-SAT model for the weekly class routine, solved in two stages.

Stage 1, times: x[s, d, t] = 1 when meeting s starts on day d at slot t.
  Hard: every meeting placed once; a teacher and a section have at most one class
  per slot; an offering meets at most once a day; teacher unavailability; labs fit
  in continuous slots; locked meetings stay put; and room *capacity counting*: in
  every slot, the classes needing at least c seats never outnumber the rooms with
  at least c seats (per room kind and lab department). Because seat needs are
  nested thresholds, this guarantees stage 2 can always find rooms.
  Soft (minimised): gaps in a section's day, sections or teachers with more than 4
  classes a day, classes in the last slot; teachers' preferred slots are rewarded.

Stage 2, rooms: y[s, r] = 1 when meeting s (time now fixed) uses room r.
  Hard: one room per meeting, one class per room per slot.
  Soft: keep each section in as few rooms as possible; keep exam halls free.

Splitting time from room keeps the model ~10x smaller than one joint model and
avoids the symmetry of identical rooms.
"""
from __future__ import annotations

import time as _time
from collections import defaultdict
from dataclasses import dataclass

from ortools.sat.python import cp_model

from app.solver.class_routine.problem import COMFORTABLE_DAILY_LOAD, Assignment, ClassProblem, OfferingInfo, RoomInfo

WEIGHTS = {
    "student_gap": 10,
    "section_overload": 8,
    "teacher_overload": 4,
    "last_slot": 1,
    "preferred": 2,  # subtracted
    "hall": 3,  # stage 2
    "extra_room": 1,  # stage 2: each extra room a section uses
}

STATUS = {cp_model.OPTIMAL: "optimal", cp_model.FEASIBLE: "feasible", cp_model.INFEASIBLE: "infeasible",
          cp_model.MODEL_INVALID: "invalid", cp_model.UNKNOWN: "unknown"}


class NoSolution(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Solution:
    assignments: list[Assignment]
    objective: int
    status: str
    seconds: float
    bound: float


@dataclass
class _Session:
    offering: OfferingInfo
    k: int
    lock: Assignment | None


def _room_pool(o: OfferingInfo) -> str:
    return f"lab:{o.department_id}" if o.course_type == "lab" else "theory"


# ------------------------------------------------------------------------------------- stage 1 ---

class _TimeModel:
    def __init__(self, p: ClassProblem):
        self.p = p
        m = self.m = cp_model.CpModel()
        n = len(p.slots)
        self.sessions: list[_Session] = []
        self.x: dict[tuple[int, int, int], cp_model.IntVar] = {}
        starts = {span: p.valid_starts(span) for span in {o.span for o in p.offerings}}

        teacher_cov: dict[tuple, list] = defaultdict(list)
        section_cov: dict[tuple, list] = defaultdict(list)
        offering_day: dict[tuple, list] = defaultdict(list)
        # (pool, day, cell) -> [(students, var)] for capacity counting
        demand: dict[tuple, list[tuple[int, cp_model.IntVar]]] = defaultdict(list)
        costs: list = []

        for o in p.offerings:
            locks = p.fixed.get(o.id, [])
            day_exprs = []
            for k in range(o.sessions):
                lock = locks[k] if k < len(locks) else None
                si = len(self.sessions)
                self.sessions.append(_Session(o, k, lock))
                options = []
                for d in p.days:
                    for t in starts.get(o.span, []):
                        cells = range(t, t + o.span)
                        if lock is not None:
                            if (lock.day, lock.start) != (d, t):
                                continue
                        elif o.teacher_id and any((d, c) in p.unavailable.get(o.teacher_id, set()) for c in cells):
                            continue
                        v = m.NewBoolVar(f"x_{o.id}_{k}_{d}_{t}")
                        self.x[(si, d, t)] = v
                        options.append(v)
                        offering_day[(o.id, d)].append(v)
                        for c in cells:
                            if o.teacher_id:
                                teacher_cov[(o.teacher_id, d, c)].append(v)
                            section_cov[(o.section_id, d, c)].append(v)
                            demand[(_room_pool(o), d, c)].append((o.students, v))
                        cost = WEIGHTS["last_slot"] if t + o.span - 1 == n - 1 else 0
                        if o.teacher_id and p.preferred.get(o.teacher_id):
                            cost -= WEIGHTS["preferred"] * sum((d, c) in p.preferred[o.teacher_id] for c in cells)
                        if cost:
                            costs.append(cost * v)
                if not options:
                    where = "its locked position" if lock is not None else "any day and time"
                    raise NoSolution("infeasible", f"{o.course_code} ({o.section_label}) can't be placed at {where}: "
                                                   f"check {o.teacher_name or 'the teacher'}'s availability.")
                m.AddExactlyOne(options)
                day_exprs.append(sum(p.days.index(d) * v for (s2, d, _t), v in self.x.items() if s2 == si))
            if not locks:  # identical meetings are interchangeable: order them by day
                for a, b in zip(day_exprs, day_exprs[1:]):
                    m.Add(a < b)

        for table in (teacher_cov, section_cov, offering_day):
            for vs in table.values():
                if len(vs) > 1:
                    m.AddAtMostOne(vs)

        self._capacity(demand)

        for sec in {o.section_id for o in p.offerings}:
            for d in p.days:
                occ = [sum(section_cov.get((sec, d, c), [])) for c in range(n)]
                over = m.NewIntVar(0, n, "")
                m.Add(over >= sum(occ) - COMFORTABLE_DAILY_LOAD)
                costs.append(WEIGHTS["section_overload"] * over)
                for c in range(1, n - 1):
                    before, after, gap = m.NewIntVar(0, 1, ""), m.NewIntVar(0, 1, ""), m.NewIntVar(0, 1, "")
                    for k in range(c):
                        m.Add(before >= occ[k])
                    for k in range(c + 1, n):
                        m.Add(after >= occ[k])
                    m.Add(gap >= before + after - occ[c] - 1)
                    costs.append(WEIGHTS["student_gap"] * gap)

        for tid in {o.teacher_id for o in p.offerings if o.teacher_id}:
            for d in p.days:
                load = sum(sum(teacher_cov.get((tid, d, c), [])) for c in range(n))
                over = m.NewIntVar(0, n, "")
                m.Add(over >= load - COMFORTABLE_DAILY_LOAD)
                costs.append(WEIGHTS["teacher_overload"] * over)

        m.Minimize(sum(costs))

    def _capacity(self, demand: dict[tuple, list[tuple[int, cp_model.IntVar]]]) -> None:
        """In each slot, classes needing >= c seats <= rooms with >= c seats (nested thresholds)."""
        p = self.p
        pools: dict[str, list[RoomInfo]] = {
            "theory": [r for r in p.rooms if r.room_type in ("classroom", "hall")],
        }
        depts = {o.department_id for o in p.offerings if o.course_type == "lab"}
        for dept in depts:
            pools[f"lab:{dept}"] = [r for r in p.rooms if r.room_type == "lab" and r.department_id in (None, dept)]
        shared_labs = [r for r in p.rooms if r.room_type == "lab" and r.department_id is None]

        lab_union: dict[tuple, list] = defaultdict(list)
        for (pool, d, c), items in demand.items():
            rooms = pools.get(pool, [])
            for th in sorted({s for s, _ in items}):
                need = [v for s, v in items if s >= th]
                have = sum(1 for r in rooms if r.capacity >= th)
                if len(need) > have:
                    self.m.Add(sum(need) <= have)
            if pool.startswith("lab:") and shared_labs:
                lab_union[(d, c)].extend(items)
        # Departments share the department-less labs: their combined demand must fit too.
        all_labs = [r for r in p.rooms if r.room_type == "lab"]
        for (d, c), items in lab_union.items():
            for th in sorted({s for s, _ in items}):
                need = [v for s, v in items if s >= th]
                have = sum(1 for r in all_labs if r.capacity >= th)
                if len(need) > have:
                    self.m.Add(sum(need) <= have)

    def hint(self) -> None:
        for si, s in enumerate(self.sessions):
            hints = self.p.hints.get(s.offering.id, [])
            if s.k < len(hints):
                v = self.x.get((si, hints[s.k].day, hints[s.k].start))
                if v is not None:
                    self.m.AddHint(v, 1)

    def chosen(self, solver: cp_model.CpSolver) -> list[tuple[int, int, int]]:
        return [(si, d, t) for (si, d, t), v in self.x.items() if solver.BooleanValue(v)]


# ------------------------------------------------------------------------------------- stage 2 ---

def _assign_rooms(p: ClassProblem, sessions: list[_Session], times: list[tuple[int, int, int]],
                  time_limit: float) -> list[Assignment] | None:
    m = cp_model.CpModel()
    y: dict[tuple[int, int], cp_model.IntVar] = {}
    room_cov: dict[tuple, list] = defaultdict(list)
    used: dict[tuple[int, int], list] = defaultdict(list)  # (section, room) -> vars
    costs = []
    rooms = p.room_by_id
    for si, d, t in times:
        s = sessions[si]
        o = s.offering
        candidates = p.suitable_rooms(o)
        if s.lock is not None:
            candidates = [r for r in candidates if r.id == s.lock.room_id] or [rooms[s.lock.room_id]]
        opts = []
        for r in candidates:
            v = m.NewBoolVar("")
            y[(si, r.id)] = v
            opts.append(v)
            used[(o.section_id, r.id)].append(v)
            for c in range(t, t + o.span):
                room_cov[(r.id, d, c)].append(v)
            if r.room_type == "hall":
                costs.append(WEIGHTS["hall"] * v)
        if not opts:
            return None
        m.AddExactlyOne(opts)
    for vs in room_cov.values():
        if len(vs) > 1:
            m.AddAtMostOne(vs)
    for vs in used.values():  # count distinct rooms per section
        flag = m.NewBoolVar("")
        for v in vs:
            m.AddImplication(v, flag)
        costs.append(WEIGHTS["extra_room"] * flag)
    m.Minimize(sum(costs))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = 8
    if solver.Solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    when = {si: (d, t) for si, d, t in times}
    out = []
    for (si, r), v in y.items():
        if solver.BooleanValue(v):
            s = sessions[si]
            d, t = when[si]
            # Keep the user's lock flag; meetings held in place only for this solve aren't locked.
            out.append(Assignment(s.offering.id, d, t, s.offering.span, r, locked=bool(s.lock and s.lock.locked)))
    return sorted(out, key=lambda a: (a.offering_id, p.days.index(a.day), a.start))


# --------------------------------------------------------------------------------------- solve ---

def solve(p: ClassProblem, *, alternatives: int = 1, time_limit: float = 15.0, workers: int = 8,
          diversity: float = 0.25, seed: int = 0) -> list[Solution]:
    """Return up to `alternatives` different routines (best first). Each later one moves at
    least `diversity` of the free meetings to another day/time."""
    tm = _TimeModel(p)
    tm.hint()
    free = [si for si, s in enumerate(tm.sessions) if s.lock is None]
    must_differ = max(1, int(len(free) * diversity))
    solutions: list[Solution] = []

    for i in range(alternatives):
        started = _time.perf_counter()
        assignments = None
        for _attempt in range(3):  # a room-stage failure (rare) cuts that timetable and retries
            solver = cp_model.CpSolver()
            solver.parameters.max_time_in_seconds = time_limit
            solver.parameters.num_search_workers = workers
            solver.parameters.random_seed = seed + i
            status = solver.Solve(tm.m)
            if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                break
            times = tm.chosen(solver)
            assignments = _assign_rooms(p, tm.sessions, times, time_limit=max(3.0, time_limit / 3))
            if assignments is not None:
                break
            tm.m.Add(sum(tm.x[k] for k in times) <= len(times) - 1)
        elapsed = round(_time.perf_counter() - started, 2)

        if assignments is None:
            if solutions:
                break  # no further distinct routine; keep the ones we have
            name = STATUS.get(status, "unknown")
            msg = ("No clash-free routine exists with the current rooms, teachers and availability."
                   if name in ("infeasible", "optimal", "feasible") else
                   f"No routine found within {time_limit:.0f} seconds. Try a longer time limit.")
            raise NoSolution(name if name != "feasible" else "infeasible", msg)

        solutions.append(Solution(assignments, int(solver.ObjectiveValue()), STATUS[status], elapsed,
                                  solver.BestObjectiveBound()))
        if i + 1 < alternatives and free:
            same = [tm.x[(si, d, t)] for si, d, t in tm.chosen(solver) if si in set(free)]
            tm.m.Add(sum(same) <= len(free) - must_differ)
            tm.m.ClearHints()
    return solutions
