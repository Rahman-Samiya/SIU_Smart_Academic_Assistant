"""Unit tests for the class routine solver and validator on small hand-built problems."""
from datetime import time

import pytest

from app.solver.class_routine import (
    Assignment, ClassProblem, NoSolution, evaluate, find_conflicts, precheck, solve,
)
from app.solver.class_routine.problem import OfferingInfo, RoomInfo, Slot

SAT, SUN, MON = 5, 6, 0


def slots() -> list[Slot]:
    # 09:00, 10:00 | lunch | 14:00, 15:00  -> a lab can't span slot 1 -> 2
    times = [(time(9), time(9, 50)), (time(10), time(10, 50)), (time(14), time(14, 50)), (time(15), time(15, 50))]
    return [Slot(id=i + 1, index=i, label=f"S{i + 1}", start=a, end=b) for i, (a, b) in enumerate(times)]


ROOMS = [
    RoomInfo(1, "R40", 40, "classroom", None),
    RoomInfo(2, "R30", 30, "classroom", None),
    RoomInfo(3, "LAB", 40, "lab", 1),
    RoomInfo(4, "HALL", 100, "hall", None),
]


def offering(oid, code, section, teacher, students=30, sessions=2, lab=False, span=1, dept=1):
    return OfferingInfo(id=oid, course_code=code, course_title=code, course_type="lab" if lab else "theory",
                        department_id=dept, section_id=section, section_label=f"SEC-{section}", teacher_id=teacher,
                        teacher_name=f"T{teacher}", students=students, sessions=sessions, span=span if lab else 1)


def problem(**kw) -> ClassProblem:
    base = dict(semester_id=1, days=[SAT, SUN, MON], slots=slots(), rooms=list(ROOMS), offerings=[
        offering(1, "A101", 1, 10, students=35),
        offering(2, "A102", 1, 11),
        offering(3, "A103L", 1, 10, lab=True, span=2, sessions=1),
        offering(4, "B101", 2, 10),
        offering(5, "B102", 2, 11, sessions=3),
    ])
    base.update(kw)
    return ClassProblem(**base)


def errors(p, assignments):
    return [i for i in find_conflicts(p, assignments) if i.severity == "error"]


def test_solution_satisfies_every_hard_constraint():
    p = problem()
    [sol] = solve(p, time_limit=5)
    assert errors(p, sol.assignments) == []
    assert len(sol.assignments) == sum(o.sessions for o in p.offerings)
    # An offering meets at most once a day.
    seen = {(a.offering_id, a.day) for a in sol.assignments}
    assert len(seen) == len(sol.assignments)


def test_lab_uses_continuous_slots_in_a_lab_room():
    p = problem()
    [sol] = solve(p, time_limit=5)
    lab = next(a for a in sol.assignments if a.offering_id == 3)
    assert lab.span == 2 and lab.room_id == 3
    assert lab.start in (0, 2)  # never 1 -> 2 across lunch


def test_capacity_and_room_kind():
    p = problem()
    [sol] = solve(p, time_limit=5)
    for a in sol.assignments:
        if a.offering_id == 1:  # 35 students
            assert a.room_id in (1, 4)  # R40 or HALL, never R30 or the lab
    assert all(a.room_id != 3 for a in sol.assignments if a.offering_id != 3)


def test_teacher_unavailability_is_respected():
    blocked = {(d, s) for d in (SAT, SUN) for s in range(4)}
    p = problem(unavailable={10: blocked})
    with pytest.raises(NoSolution):  # T10 has 5 meetings but only Monday free, max 1/day per offering
        solve(p, time_limit=5)
    p = problem(unavailable={11: {(SAT, 0), (SAT, 1), (SUN, 0)}})
    [sol] = solve(p, time_limit=5)
    for a in sol.assignments:
        if a.offering_id in (2, 5):
            assert all((a.day, c) not in p.unavailable[11] for c in a.cells())


def test_locked_meeting_stays_put():
    lock = Assignment(1, MON, 3, 1, 4, locked=True)
    p = problem(fixed={1: [lock]})
    [sol] = solve(p, time_limit=5)
    assert any((a.offering_id, a.day, a.start, a.room_id) == (1, MON, 3, 4) for a in sol.assignments)
    assert errors(p, sol.assignments) == []


def test_prefers_regular_classrooms_and_preferred_slots():
    p = problem(preferred={11: {(SUN, 0), (MON, 0), (SAT, 0)}})
    [sol] = solve(p, time_limit=5)
    stats = evaluate(p, sol.assignments)
    assert stats["hall_classes"] == 0  # hall only when needed
    assert stats["preferred_hit_rate"] >= 0.6
    assert stats["student_gaps"] == 0


def test_alternatives_are_different():
    p = problem()
    sols = solve(p, alternatives=2, time_limit=5, diversity=0.3)
    assert len(sols) == 2
    a = {(x.offering_id, x.day, x.start) for x in sols[0].assignments}
    b = {(x.offering_id, x.day, x.start) for x in sols[1].assignments}
    assert a != b


def test_precheck_finds_impossible_inputs():
    p = problem(offerings=[offering(1, "X", 1, None), offering(2, "BIG", 2, 12, students=500),
                           offering(3, "L3", 3, 13, lab=True, span=3, sessions=1)])
    kinds = {i.kind for i in precheck(p)}
    assert {"unassigned", "no_room", "span"} <= kinds  # 3-slot lab can't fit 2+2 day


def test_validator_reports_hand_made_mistakes():
    p = problem()
    bad = [
        Assignment(1, SAT, 0, 1, 2, entry_id=1),  # 35 students in R30
        Assignment(2, SAT, 0, 1, 2, entry_id=2),  # same room, same slot; same section
        Assignment(4, SAT, 0, 1, 1, entry_id=3),  # T10 also teaches offering 1 at SAT 0
        Assignment(3, SUN, 1, 2, 3, entry_id=4),  # lab across lunch
        Assignment(5, 4, 0, 1, 1, entry_id=5),  # Friday is an off-day here
    ]
    kinds = {i.kind for i in find_conflicts(p, bad)}
    assert {"capacity", "room_clash", "section_clash", "teacher_clash", "break", "off_day", "missing_sessions"} <= kinds
    clash = next(i for i in find_conflicts(p, bad) if i.kind == "room_clash")
    assert set(clash.entry_ids) == {1, 2}


def test_gap_metric():
    p = problem(offerings=[offering(1, "A", 1, 10, sessions=1), offering(2, "B", 1, 11, sessions=1)])
    gappy = [Assignment(1, SAT, 0, 1, 1), Assignment(2, SAT, 3, 1, 1)]
    assert evaluate(p, gappy)["student_gaps"] == 2
