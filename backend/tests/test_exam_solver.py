"""Unit tests for the exam routine solver: times, rooms, seats, duties and the validator."""
from collections import Counter, defaultdict
from datetime import date, time, timedelta

import pytest

from app.solver.exam_routine import (
    ExamCourse, ExamProblem, ExamRoomInfo, NoSolution, TeacherInfo, allocate_slot, assign_duties, build_slots,
    evaluate, find_issues, order_students, precheck, seat_plan, seat_room, solve,
)
from app.solver.exam_routine.validator import fit_days

SAT = date(2026, 12, 5)  # a Saturday
MORNING, AFTERNOON = (time(10), time(12)), (time(14), time(16))


def students(start: int, n: int) -> frozenset[int]:
    return frozenset(range(start, start + n))


def course(cid, code, batch, members, core=False, dept=1):
    return ExamCourse(id=cid, code=code, title=code, department_id=dept, batches=(batch,), students=members,
                      is_core=core)


A = students(1, 30)  # batch A
B = students(101, 30)  # batch B
RETAKE = frozenset({1, 2, 3})  # three batch-A students retaking a batch-B course

ROOMS = [ExamRoomInfo(1, "R1", "AB1", 4, 30, "classroom"), ExamRoomInfo(2, "R2", "AB1", 4, 30, "classroom"),
         ExamRoomInfo(3, "HALL", "AB2", 1, 60, "hall")]
TEACHERS = [TeacherInfo(10, "Prof Ahmed", 1, 4), TeacherInfo(11, "Lect Bari", 1, 1), TeacherInfo(12, "Asst Chy", 1, 2),
            TeacherInfo(13, "Lect Das", 2, 1)]


def problem(days=10, gap=1, per_day=1, shared=True, **kw) -> ExamProblem:
    courses = kw.pop("courses", None) or [
        course(1, "A101", "A", A, core=True), course(2, "A102", "A", A), course(3, "A103", "A", A),
        course(4, "B201", "B", B | RETAKE), course(5, "B202", "B", B, core=True),
    ]
    slots = build_slots(SAT, SAT + timedelta(days=days - 1), [MORNING, AFTERNOON], {4}, set())
    sb = {s: "A" for s in A} | {s: "B" for s in B}
    return ExamProblem(courses=courses, slots=slots, rooms=kw.pop("rooms", list(ROOMS)),
                       teachers=kw.pop("teachers", list(TEACHERS)), min_gap_days=gap, max_per_day=per_day,
                       allow_shared_rooms=shared, student_batch=sb, **kw)


def days_of(p, assign, group_courses):
    return sorted(p.day_of(assign[c]) for c in group_courses)


# --- Problem data ---------------------------------------------------------------------------------------

def test_students_are_grouped_by_their_exact_exam_set():
    p = problem()
    labels = {g.label: (g.size, sorted(g.courses)) for g in p.groups}
    assert labels["A"] == (27, [1, 2, 3])
    assert labels["A + B201"] == (3, [1, 2, 3, 4])  # the retake students: their own group
    assert labels["B"] == (30, [4, 5])
    assert p.shared[(1, 4)] == 3 and (1, 5) not in p.shared


def test_build_slots_skips_off_days_and_holidays():
    slots = build_slots(SAT, SAT + timedelta(days=6), [AFTERNOON, MORNING], {4}, {SAT + timedelta(days=1)})
    days = sorted({s.day for s in slots})
    assert SAT + timedelta(days=1) not in days  # holiday
    assert all(d.weekday() != 4 for d in days)  # Friday off
    assert len(days) == 5 and len(slots) == 10
    assert slots[0].start == MORNING[0]  # sorted within a day


def test_fit_days_counts_calendar_gaps():
    days = [SAT + timedelta(days=i) for i in range(7)]
    assert fit_days(days, 10, gap=1, per_day=1) == 4  # day 0, 2, 4, 6
    assert fit_days(days, 10, gap=0, per_day=1) == 7
    assert fit_days(days, 3, gap=2, per_day=1) == 3


# --- Stage 1: times ----------------------------------------------------------------------------------------

def test_solution_respects_clash_daily_limit_and_gap():
    p = problem()
    [sol] = solve(p, time_limit=10)
    assert find_issues(p, sol.assign, sol.alloc, sol.unfilled) == []
    for g in p.groups:
        d = days_of(p, sol.assign, g.courses)
        assert len(set(d)) == len(d)  # at most one exam a day
        assert all((b - a).days >= 2 for a, b in zip(d, d[1:]))  # one free day between exam days
    # Retake students: B201 never on the same day as their own A courses.
    retake_days = {p.day_of(sol.assign[c]) for c in (1, 2, 3)}
    assert p.day_of(sol.assign[4]) not in retake_days


def test_core_exam_gets_an_extra_preparation_day_when_possible():
    p = problem(days=14)
    [sol] = solve(p, time_limit=10)
    stats = evaluate(p, sol.assign)
    assert stats["core_prep_rate"] == 1.0 and stats["min_gap_days"] >= 1


def test_two_exams_a_day_allowed_when_configured():
    p = problem(days=3, gap=0, per_day=2)
    [sol] = solve(p, time_limit=10)
    assert find_issues(p, sol.assign) == []
    per_day = Counter(p.day_of(sol.assign[c]) for c in (1, 2, 3))
    assert max(per_day.values()) <= 2


def test_precheck_explains_a_period_that_is_too_short():
    p = problem(days=3)  # Sat, Sun, Mon: retake group needs 4 exam days with a gap
    errors = [i for i in precheck(p) if i.severity == "error"]
    assert errors and errors[0].kind == "too_few_days"
    retake = next(i for i in errors if "(A + B201)" in i.message)
    assert "3 students (A + B201) sit 4 exams" in retake.message and "only fits 2" in retake.message
    with pytest.raises(NoSolution):
        solve(p, time_limit=5)


def test_precheck_flags_a_course_bigger_than_all_rooms():
    big = course(9, "BIG", "A", students(500, 200))
    p = problem(courses=[big])
    assert any(i.kind == "too_big" for i in precheck(p))


def test_alternatives_differ():
    p = problem(days=14)
    sols = solve(p, alternatives=3, time_limit=5)
    assert len(sols) == 3
    a, b = sols[0].assign, sols[1].assign
    assert sum(a[c] == b[c] for c in a) <= 3  # at least 30% of 5 exams moved


def test_fixed_exams_stay_put():
    p = problem(days=14)
    p.fixed = {1: 0, 5: 1}
    [sol] = solve(p, time_limit=5)
    assert sol.assign[1] == 0 and sol.assign[5] == 1


# --- Stage 2: rooms -----------------------------------------------------------------------------------------

def test_rooms_split_a_course_and_respect_capacity():
    big = course(1, "BIG", "A", students(1, 80))
    small = course(2, "SMALL", "B", students(201, 20))
    p = problem(courses=[big, small])
    alloc = allocate_slot(p, [1, 2])
    assert sum(n for _, n in alloc[1]) == 80 and sum(n for _, n in alloc[2]) == 20
    assert len(alloc[1]) >= 2  # 80 students can't fit one room
    load = Counter()
    users = defaultdict(set)
    for cid, rooms in alloc.items():
        for rid, n in rooms:
            load[rid] += n
            users[rid].add(cid)
    for rid, n in load.items():
        seats = p.room_by_id[rid].seats
        assert n <= seats
        if len(users[rid]) > 1:  # shared: every course within half the room
            assert all(dict(alloc[c])[rid] <= seats // 2 for c in users[rid])


def test_rooms_without_sharing_hold_one_course():
    a = course(1, "A", "A", students(1, 25))
    b = course(2, "B", "B", students(101, 25))
    c = course(3, "C", "C", students(201, 25))
    p = problem(courses=[a, b, c], shared=False)
    alloc = allocate_slot(p, [1, 2, 3])
    rooms = [rid for rs in alloc.values() for rid, _ in rs]
    assert len(rooms) == len(set(rooms)) == 3


def test_rooms_report_failure_when_seats_run_out():
    a = course(1, "A", "A", students(1, 70))
    b = course(2, "B", "B", students(101, 70))
    p = problem(courses=[a, b])
    assert allocate_slot(p, [1, 2]) is None  # 140 students, 120 seats


# --- Seats -------------------------------------------------------------------------------------------------

def test_shared_room_alternates_courses_by_column():
    seats = seat_room(30, [(1, list(range(15))), (2, list(range(100, 115)))])
    assert len(seats) == 30 and len({s.seat_no for s in seats}) == 30
    pos = {(s.row, s.col): s.course_id for s in seats}
    for (r, c), cid in pos.items():
        for dc in (-1, 1):
            if (r, c + dc) in pos:
                assert pos[(r, c + dc)] != cid  # neighbours on either side sit another paper


def test_seat_plan_follows_roll_order_and_random_is_repeatable():
    numbers = {i: f"S{i:03d}" for i in range(40)}
    ordered = order_students(list(range(40))[::-1], numbers, "roll", seed=1)
    assert ordered == list(range(40))
    r1 = order_students(list(range(40)), numbers, "random", seed=7)
    r2 = order_students(list(range(40)), numbers, "random", seed=7)
    assert r1 == r2 and r1 != ordered
    plan = seat_plan({1: [(5, 30), (6, 10)]}, {5: 30, 6: 30}, {1: ordered})
    assert [s.student_id for s in plan[5]][:3] == [0, 1, 2] and len(plan[6]) == 10
    assert plan[5][0].seat_no == "A-1"


# --- Stage 3: duties ---------------------------------------------------------------------------------------

def test_duties_fill_rooms_and_respect_leave():
    p = problem(days=14)
    [sol] = solve(p, time_limit=5)
    leave_day = p.day_of(sol.assign[1])
    p.unavailable = {10: {leave_day}}
    duties, fill = assign_duties(p, sol.assign, sol.alloc)
    assert all(a == b for a, b in fill.values())
    for d in duties:
        assert not (d.teacher_id == 10 and p.slots[d.slot].day == leave_day)
    per_slot = Counter((d.slot, d.teacher_id) for d in duties)
    assert max(per_slot.values()) == 1  # nobody in two rooms at once
    chiefs = Counter((d.slot, d.room_id) for d in duties if d.chief)
    rooms = {(d.slot, d.room_id) for d in duties}
    assert all(chiefs[r] == 1 for r in rooms)
    loads = Counter(d.teacher_id for d in duties)
    assert max(loads.values()) - min(loads.get(t.id, 0) for t in TEACHERS) <= 1  # balanced


def test_too_few_teachers_is_a_warning_not_a_failure():
    big = course(1, "BIG", "A", students(1, 100))  # needs rooms for 4 invigilators at once
    p = problem(days=14, courses=[big], teachers=[TEACHERS[0]])
    [sol] = solve(p, time_limit=5)
    issues = find_issues(p, sol.assign, sol.alloc, sol.unfilled)
    assert issues and all(i.severity == "warning" and i.kind == "invigilators" for i in issues)


# --- Validator ---------------------------------------------------------------------------------------------

def test_validator_reports_clash_gap_and_limit_in_plain_words():
    p = problem()
    assign = {1: 0, 2: 0, 3: 2, 4: 4, 5: 6}  # A101+A102 same slot; A103 next day (gap)
    issues = find_issues(p, assign)
    kinds = Counter(i.kind for i in issues)
    assert kinds["clash"] >= 1 and kinds["gap"] >= 1
    clash = next(i for i in issues if i.kind == "clash")
    assert "A101 and A102 at the same time" in clash.message
    same_day = {1: 0, 2: 1, 3: 6, 4: 10, 5: 12}  # morning + afternoon of one day
    assert any(i.kind == "daily_limit" for i in find_issues(p, same_day))


def test_sparse_room_uses_a_checkerboard():
    seats = seat_room(30, [(1, list(range(12)))])
    pos = {(s.row, s.col) for s in seats}
    for r, c in pos:
        assert (r, c + 1) not in pos and (r + 1, c) not in pos  # nobody beside or behind a classmate


def test_leftover_students_get_a_small_room_not_a_hall():
    p = problem(courses=[course(1, "C", "A", students(1, 70))],
                rooms=[ExamRoomInfo(1, "R1", "AB1", 4, 30, "classroom"), ExamRoomInfo(2, "H1", "AB1", 1, 60, "hall"),
                       ExamRoomInfo(3, "H2", "AB1", 1, 60, "hall")])
    alloc = allocate_slot(p, [1])
    rooms = [rid for rid, _ in alloc[1]]
    assert len(rooms) == 2 and 1 in rooms  # the 10 left over go to the classroom
    assert alloc[1][0][1] == 60  # biggest share first
