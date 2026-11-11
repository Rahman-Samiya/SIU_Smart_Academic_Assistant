"""Checks and metrics for exam schedules.

`precheck` explains up front why no schedule can exist (too few days, too few seats).
`find_issues` checks a schedule against every hard rule, in plain language.
`evaluate` computes the numbers shown in the comparison table.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date

from app.solver.exam_routine.problem import ExamProblem

Assign = dict[int, int | None]  # course id -> slot index (None = not scheduled)
Alloc = dict[int, list[tuple[int, int]]]  # course id -> [(room id, seats)]


@dataclass
class Issue:
    kind: str
    severity: str  # error | warning
    message: str
    course_ids: list[int] = field(default_factory=list)
    slot_index: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def _fmt(d: date) -> str:
    return f"{d:%a %d %b}"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def fit_days(days: list[date], exams: int, gap: int, per_day: int) -> int:
    """Most exams a student could sit in these days with the gap rule (greedy is optimal)."""
    fitted, last = 0, None
    for d in days:
        if last is None or (d - last).days > gap:
            fitted += per_day
            last = d
    return min(fitted, exams)


# --- Before solving ------------------------------------------------------------------------------------

def precheck(p: ExamProblem) -> list[Issue]:
    out: list[Issue] = []
    if not p.courses:
        out.append(Issue("no_courses", "error", "No courses with enrolled students match this exam. "
                                                "Check the departments and course assignments."))
    if not p.slots:
        out.append(Issue("no_slots", "error", "The exam period has no exam days. Check the dates, off-days and holidays."))
    if not p.rooms or p.total_seats == 0:
        out.append(Issue("no_rooms", "error", "No room has exam seats. Set an exam capacity on classrooms or halls."))
    if out:
        return out
    for c in p.courses:
        if c.count > p.total_seats:
            out.append(Issue("too_big", "error", f"{c.code} has {c.count} students but all exam rooms together "
                                                 f"seat {p.total_seats}.", [c.id]))
    for g in p.groups:
        n = len(g.courses)
        fits = fit_days(p.days, n, p.min_gap_days, p.max_per_day)
        if fits < n:
            gap = _plural(p.min_gap_days, "free day")
            out.append(Issue(
                "too_few_days", "error",
                f"{_plural(g.size, 'student')} ({g.label}) sit {n} exams. With {gap} between exam days the period "
                f"{_fmt(p.days[0])} – {_fmt(p.days[-1])} only fits {fits}. Extend the period, reduce the gap, "
                f"or allow more exams per day.", sorted(g.courses)))
    need = sum(c.count for c in p.courses)
    if need > p.total_seats * len(p.slots):
        out.append(Issue("too_few_seats", "error", f"{need} exam seats are needed but the period offers "
                                                   f"{p.total_seats * len(p.slots)}. Add rooms or exam days."))
    if not p.teachers:
        out.append(Issue("no_teachers", "warning", "There are no active teachers to invigilate."))
    return out


# --- After solving / editing -----------------------------------------------------------------------------

def find_issues(p: ExamProblem, assign: Assign, alloc: Alloc | None = None,
                duty_fill: dict[int, tuple[int, int]] | None = None) -> list[Issue]:
    out: list[Issue] = []
    code = {c.id: c.code for c in p.courses}
    for c in p.courses:
        s = assign.get(c.id)
        if s is None or not (0 <= s < len(p.slots)):
            out.append(Issue("unscheduled", "error", f"{c.code} has no exam slot.", [c.id]))

    def placed(cid: int) -> int | None:
        s = assign.get(cid)
        return s if s is not None and 0 <= s < len(p.slots) else None

    for g in p.groups:
        by_slot: dict[int, list[int]] = defaultdict(list)
        by_day: dict[date, list[int]] = defaultdict(list)
        for cid in g.courses:
            s = placed(cid)
            if s is not None:
                by_slot[s].append(cid)
                by_day[p.day_of(s)].append(cid)
        who = f"{_plural(g.size, 'student')} ({g.label})"
        for s, cs in by_slot.items():
            if len(cs) > 1:
                names = " and ".join(sorted(code[c] for c in cs))
                out.append(Issue("clash", "error", f"{who} have {names} at the same time, {p.slots[s].text}.",
                                 sorted(cs), s))
        for d, cs in by_day.items():
            if len({placed(c) for c in cs}) > p.max_per_day:
                names = ", ".join(sorted(code[c] for c in cs))
                out.append(Issue("daily_limit", "error",
                                 f"{who} have {len(cs)} exams on {_fmt(d)} ({names}); the limit is {p.max_per_day}.",
                                 sorted(cs)))
        days = sorted(by_day)
        for a, b in zip(days, days[1:]):
            free = p.free_days_between(a, b)
            if free < p.min_gap_days:
                cs = sorted(by_day[a] + by_day[b])
                names = " and ".join(sorted({code[c] for c in cs}))
                out.append(Issue("gap", "error",
                                 f"{who} get only {_plural(free, 'free day')} between {names} "
                                 f"({_fmt(a)} → {_fmt(b)}); at least {p.min_gap_days} needed.", cs))

    if alloc is not None:
        load: dict[tuple[int, int], int] = defaultdict(int)  # (slot, room) -> seated
        users: dict[tuple[int, int], list[int]] = defaultdict(list)
        for c in p.courses:
            s = placed(c.id)
            if s is None:
                continue
            rooms = alloc.get(c.id, [])
            seated = sum(n for _, n in rooms)
            if seated < c.count:
                out.append(Issue("no_seats", "error", f"{c.code}: only {seated} of {c.count} students have a seat "
                                                      f"on {p.slots[s].text}.", [c.id], s))
            for rid, n in rooms:
                load[(s, rid)] += n
                users[(s, rid)].append(c.id)
        for (s, rid), n in load.items():
            room = p.room_by_id.get(rid)
            if room and n > room.seats:
                out.append(Issue("room_full", "error", f"Room {room.code} has {n} students but {room.seats} exam "
                                                       f"seats on {p.slots[s].text}.", users[(s, rid)], s))
    if duty_fill:
        for s, (need, have) in sorted(duty_fill.items()):
            if have < need:
                out.append(Issue("invigilators", "warning",
                                 f"{p.slots[s].text}: {_plural(need - have, 'invigilator')} short "
                                 f"({have} of {need} placed). Approve fewer leave dates or add teachers.", [], s))
    return out


# --- Metrics ------------------------------------------------------------------------------------------------

def evaluate(p: ExamProblem, assign: Assign, alloc: Alloc | None = None,
             duties: dict[int, int] | None = None, unfilled: int = 0) -> dict:
    """duties: teacher id -> number of duties."""
    placed = {c: s for c, s in assign.items() if s is not None and 0 <= s < len(p.slots)}
    used_days = sorted({p.day_of(s) for s in placed.values()})
    weighted_gap = 0.0
    weight = 0
    tight = 0
    min_free: int | None = None
    core_total = core_ok = 0
    for g in p.groups:
        days = sorted({p.day_of(placed[c]) for c in g.courses if c in placed})
        for a, b in zip(days, days[1:]):
            free = p.free_days_between(a, b)
            weighted_gap += free * g.size
            weight += g.size
            min_free = free if min_free is None else min(min_free, free)
            if free <= p.min_gap_days:
                tight += g.size
        for cid in g.courses:
            c = p.course_by_id[cid]
            if not c.is_core or cid not in placed:
                continue
            d = p.day_of(placed[cid])
            before = [x for x in days if x < d]
            core_total += g.size
            if not before or p.free_days_between(before[-1], d) > p.min_gap_days:
                core_ok += g.size
    stats: dict = {
        "exams": len(p.courses),
        "scheduled": len(placed),
        "students": len({s for c in p.courses for s in c.students}),
        "exam_days": len(used_days),
        "first_day": used_days[0].isoformat() if used_days else None,
        "last_day": used_days[-1].isoformat() if used_days else None,
        "period_days": (used_days[-1] - used_days[0]).days + 1 if used_days else 0,
        "avg_gap_days": round(weighted_gap / weight, 2) if weight else None,
        "min_gap_days": min_free,
        "tight_gaps": tight,
        "core_prep_rate": round(core_ok / core_total, 3) if core_total else None,
        "groups": len(p.groups),
        "clash_pairs": len(p.shared),
    }
    if alloc is not None:
        per_slot: dict[int, set[int]] = defaultdict(set)
        seats_used = 0
        shared_rooms = defaultdict(set)
        for cid, rooms in alloc.items():
            s = placed.get(cid)
            if s is None:
                continue
            for rid, n in rooms:
                per_slot[s].add(rid)
                shared_rooms[(s, rid)].add(cid)
                seats_used += n
        offered = sum(p.room_by_id[r].seats for rs in per_slot.values() for r in rs if r in p.room_by_id)
        stats.update({
            "room_uses": sum(len(v) for v in per_slot.values()),
            "max_rooms_in_slot": max((len(v) for v in per_slot.values()), default=0),
            "shared_rooms": sum(len(v) > 1 for v in shared_rooms.values()),
            "split_courses": sum(len(v) > 1 for v in alloc.values()),
            "seat_fill": round(seats_used / offered, 3) if offered else None,
        })
    if duties is not None:
        loads = [duties.get(t.id, 0) for t in p.teachers]
        stats.update({
            "duties": sum(duties.values()),
            "duties_max": max(loads, default=0),
            "duties_min": min(loads, default=0),
            "invigilators_short": unfilled,
        })
    return stats
