"""Checks any routine (generated or hand-edited) and measures its quality.

`precheck` finds problems that make a routine impossible before the solver runs.
`find_conflicts` lists every rule a set of meetings breaks.
`evaluate` computes the numbers shown when comparing alternatives.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field

from app.solver.class_routine.problem import (
    COMFORTABLE_DAILY_LOAD, DAY_NAMES, Assignment, ClassProblem,
)


@dataclass
class Issue:
    kind: str
    severity: str  # "error" blocks publishing; "warning" doesn't
    message: str
    entry_ids: list[int] = field(default_factory=list)
    offering_ids: list[int] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _cell_text(p: ClassProblem, day: int, slot: int) -> str:
    s = p.slots[slot] if 0 <= slot < len(p.slots) else None
    return f"{DAY_NAMES.get(day, day)} {s.text if s else f'slot {slot + 1}'}"


# --- Before solving -------------------------------------------------------------------------------

def precheck(p: ClassProblem) -> list[Issue]:
    issues: list[Issue] = []
    if not p.days:
        issues.append(Issue("no_days", "error", "Every day of the week is marked as an off-day."))
    if not p.slots:
        issues.append(Issue("no_slots", "error", "No class time slots are defined."))
    if not p.offerings:
        issues.append(Issue("no_offerings", "error", "This semester has no course sections to schedule."))
    if issues:
        return issues

    unassigned = [o for o in p.offerings if o.teacher_id is None]
    if unassigned:
        names = ", ".join(f"{o.course_code} ({o.section_label})" for o in unassigned[:8])
        more = f" and {len(unassigned) - 8} more" if len(unassigned) > 8 else ""
        issues.append(Issue("unassigned", "error", f"Assign a teacher first: {names}{more}.",
                            offering_ids=[o.id for o in unassigned]))

    total_cells = len(p.days) * len(p.slots)
    for o in p.offerings:
        if not p.valid_starts(o.span):
            issues.append(Issue("span", "error", f"{o.course_code} needs {o.span} continuous slots, but no part of the day has that many without a break.", offering_ids=[o.id]))
        if not p.suitable_rooms(o):
            kind = "lab" if o.course_type == "lab" else "classroom"
            issues.append(Issue("no_room", "error",
                                f"No {kind} can seat {o.students} students for {o.course_code} ({o.section_label}).",
                                offering_ids=[o.id]))
        if o.sessions > len(p.days):
            issues.append(Issue("too_many_sessions", "error",
                                f"{o.course_code} meets {o.sessions} times a week but there are only {len(p.days)} working days.",
                                offering_ids=[o.id]))

    by_section: dict[int, int] = defaultdict(int)
    by_teacher: dict[int, int] = defaultdict(int)
    for o in p.offerings:
        by_section[o.section_id] += o.sessions * o.span
        if o.teacher_id:
            by_teacher[o.teacher_id] += o.sessions * o.span
    labels = {o.section_id: o.section_label for o in p.offerings}
    for sid, need in by_section.items():
        if need > total_cells:
            issues.append(Issue("section_overload", "error",
                                f"{labels[sid]} needs {need} class slots a week but only {total_cells} exist."))
    names = {o.teacher_id: o.teacher_name for o in p.offerings}
    for tid, need in by_teacher.items():
        free = total_cells - len({c for c in p.unavailable.get(tid, set()) if c[0] in p.days})
        if need > free:
            issues.append(Issue("teacher_overload", "error",
                                f"{names[tid]} teaches {need} slots a week but is available for only {free}."))

    # Lab rooms: total lab slot demand per department vs lab capacity.
    lab_demand: dict[int, int] = defaultdict(int)
    for o in p.offerings:
        if o.course_type == "lab":
            lab_demand[o.department_id] += o.sessions * o.span
    for dept, need in lab_demand.items():
        labs = [r for r in p.rooms if r.room_type == "lab" and r.department_id in (None, dept)]
        if need > len(labs) * total_cells:
            issues.append(Issue("lab_capacity", "error",
                                f"Labs are needed for {need} slots a week but the department's labs offer only {len(labs) * total_cells}."))
    return issues


# --- After solving / after edits -------------------------------------------------------------------

def find_conflicts(p: ClassProblem, assignments: list[Assignment]) -> list[Issue]:
    issues: list[Issue] = []
    offerings = p.offering_by_id
    rooms = p.room_by_id
    n = len(p.slots)

    room_use: dict[tuple, list[Assignment]] = defaultdict(list)
    teacher_use: dict[tuple, list[Assignment]] = defaultdict(list)
    section_use: dict[tuple, list[Assignment]] = defaultdict(list)
    per_day: dict[tuple, list[Assignment]] = defaultdict(list)
    counts: dict[int, int] = defaultdict(int)

    def ids(items: list[Assignment]) -> list[int]:
        return [a.entry_id for a in items if a.entry_id is not None]

    for a in assignments:
        o = offerings.get(a.offering_id)
        r = rooms.get(a.room_id)
        if o is None:
            continue
        counts[o.id] += 1
        per_day[(o.id, a.day)].append(a)
        where = _cell_text(p, a.day, a.start)
        if a.day not in p.days:
            issues.append(Issue("off_day", "error", f"{o.course_code} ({o.section_label}) is on {DAY_NAMES.get(a.day)}, an off-day.", ids([a]), [o.id]))
        if a.start < 0 or a.start + a.span > n:
            issues.append(Issue("slot_range", "error", f"{o.course_code} ({o.section_label}) runs past the last slot.", ids([a]), [o.id]))
            continue
        if a.span != o.span:
            issues.append(Issue("span", "error", f"{o.course_code} must run {o.span} slot(s), not {a.span}.", ids([a]), [o.id]))
        if any(not p.continuous(t, t + 1) for t in range(a.start, a.start + a.span - 1)):
            issues.append(Issue("break", "error", f"{o.course_code} ({o.section_label}) on {where} runs across a break.", ids([a]), [o.id]))
        if r is None:
            issues.append(Issue("room_missing", "error", f"{o.course_code} ({o.section_label}) has no usable room.", ids([a]), [o.id]))
        else:
            if r.capacity < o.students:
                issues.append(Issue("capacity", "error",
                                    f"Room {r.code} seats {r.capacity}, but {o.course_code} ({o.section_label}) has {o.students} students.",
                                    ids([a]), [o.id]))
            if o.course_type == "lab" and r.room_type != "lab":
                issues.append(Issue("room_type", "error", f"{o.course_code} is a lab but {r.code} isn't a lab room.", ids([a]), [o.id]))
            if o.course_type == "lab" and r.room_type == "lab" and r.department_id not in (None, o.department_id):
                issues.append(Issue("room_dept", "error", f"{r.code} belongs to another department.", ids([a]), [o.id]))
            if o.course_type != "lab" and r.room_type == "lab":
                issues.append(Issue("room_type", "warning", f"{o.course_code} is a theory class in lab {r.code}.", ids([a]), [o.id]))
        if o.teacher_id and any((a.day, c) in p.unavailable.get(o.teacher_id, set()) for c in a.cells()):
            issues.append(Issue("teacher_unavailable", "error",
                                f"{o.teacher_name} marked {where} as unavailable ({o.course_code}, {o.section_label}).",
                                ids([a]), [o.id]))
        for c in a.cells():
            room_use[(a.room_id, a.day, c)].append(a)
            if o.teacher_id:
                teacher_use[(o.teacher_id, a.day, c)].append(a)
            section_use[(o.section_id, a.day, c)].append(a)

    seen: set[tuple] = set()

    def clash(kind: str, table: dict, describe) -> None:
        for (key, day, c), items in table.items():
            if len(items) < 2:
                continue
            sig = (kind, key, day, tuple(sorted(id(a) for a in items)))
            if sig in seen:
                continue
            seen.add(sig)
            courses = " and ".join(f"{offerings[a.offering_id].course_code} ({offerings[a.offering_id].section_label})" for a in items)
            issues.append(Issue(kind, "error", f"{describe(key)} has two classes on {_cell_text(p, day, c)}: {courses}.",
                                ids(items), [a.offering_id for a in items]))

    names = {o.teacher_id: o.teacher_name for o in p.offerings}
    labels = {o.section_id: o.section_label for o in p.offerings}
    clash("room_clash", room_use, lambda k: f"Room {rooms[k].code if k in rooms else k}")
    clash("teacher_clash", teacher_use, lambda k: names.get(k, "A teacher"))
    clash("section_clash", section_use, lambda k: labels.get(k, "A section"))

    for (oid, day), items in per_day.items():
        if len(items) > 1:
            o = offerings[oid]
            issues.append(Issue("same_day", "warning", f"{o.course_code} ({o.section_label}) meets twice on {DAY_NAMES[day]}.",
                                ids(items), [oid]))
    for o in p.offerings:
        if counts[o.id] != o.sessions:
            issues.append(Issue("missing_sessions", "error" if counts[o.id] < o.sessions else "warning",
                                f"{o.course_code} ({o.section_label}) has {counts[o.id]} of {o.sessions} weekly meetings.",
                                offering_ids=[o.id]))
    return issues


# --- Quality numbers -------------------------------------------------------------------------------

def evaluate(p: ClassProblem, assignments: list[Assignment]) -> dict:
    offerings = p.offering_by_id
    rooms = p.room_by_id
    n = len(p.slots)
    occ: dict[tuple[int, int], set[int]] = defaultdict(set)  # (section, day) -> slots
    tocc: dict[tuple[int, int], set[int]] = defaultdict(set)
    pref_hits = pref_slots = hall_classes = late = 0
    used_room_cells = 0
    for a in assignments:
        o = offerings.get(a.offering_id)
        if o is None:
            continue
        for c in a.cells():
            occ[(o.section_id, a.day)].add(c)
            used_room_cells += 1
            if o.teacher_id:
                tocc[(o.teacher_id, a.day)].add(c)
                if p.preferred.get(o.teacher_id):
                    pref_slots += 1
                    pref_hits += (a.day, c) in p.preferred[o.teacher_id]
            late += c == n - 1
        if rooms.get(a.room_id) and rooms[a.room_id].room_type == "hall":
            hall_classes += 1

    def gaps(cells: set[int]) -> int:
        return (max(cells) - min(cells) + 1 - len(cells)) if cells else 0

    section_gaps = sum(gaps(c) for c in occ.values())
    loads = [len(c) for c in occ.values()]
    sections = {o.section_id for o in p.offerings}
    capacity_cells = len(p.days) * n * max(1, len(p.rooms))
    return {
        "student_gaps": section_gaps,
        "gaps_per_section": round(section_gaps / max(1, len(sections)), 2),
        "teacher_gaps": sum(gaps(c) for c in tocc.values()),
        "max_daily_load": max(loads, default=0),
        "overloaded_days": sum(1 for x in loads if x > COMFORTABLE_DAILY_LOAD),
        "preferred_hit_rate": round(pref_hits / pref_slots, 3) if pref_slots else None,
        "hall_classes": hall_classes,
        "last_slot_classes": late,
        "room_utilization": round(used_room_cells / capacity_cells, 3),
        "meetings": len(assignments),
    }
