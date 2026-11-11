"""The study planner (the plan builder itself and the API), and the exam and plan
reminders sent by the background jobs."""
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import func, select

from app.models import Course, ExamEntry, ExamSlot, Notification, User
from app.schemas.engagement import PlanExam
from app.services import jobs
from app.services.planner import build
from helpers import STUDENT, auth, publish_campus

API = "/api/v1"
EXAM_START = date.today() + timedelta(days=6)
START = date(2026, 11, 2)  # a Monday


def exam(cid, code, day, start=time(10)):
    return PlanExam(course_id=cid, course_code=code, course_title=f"{code} title", day=day, start=start,
                    room="401", seat="B-12")


# --- The plan builder ------------------------------------------------------------------------------------------

def test_plan_covers_every_day_until_the_last_exam():
    exams = [exam(1, "CSE-301", START + timedelta(days=6)), exam(2, "CSE-303", START + timedelta(days=9))]
    days, _ = build(exams, {}, {1: ["Deadlock", "Paging"], 2: ["Sorting"]}, {1, 2}, hours_per_day=3, rest_days=[],
                    start=START, from_routine=True)
    assert [d.date for d in days] == [START + timedelta(days=i) for i in range(10)]
    first_exam = days[6]
    assert first_exam.exams == ["CSE-301"]
    assert first_exam.tasks[0].kind == "exam" and "Room 401" in first_exam.tasks[0].detail
    assert "Seat B-12" in first_exam.tasks[0].detail
    # The rest of an exam day goes to the next exam: half a day, in whole one-hour blocks.
    rest_of_day = [t for t in first_exam.tasks if t.kind != "exam"]
    assert rest_of_day and all(t.course_code == "CSE-303" for t in rest_of_day)
    assert sum(t.minutes for t in rest_of_day) == 60


def test_day_before_an_exam_is_revision_for_that_course():
    exams = [exam(1, "CSE-301", START + timedelta(days=4)), exam(2, "CSE-303", START + timedelta(days=8))]
    days, _ = build(exams, {1: ["Deadlock"]}, {1: ["Deadlock", "Paging"], 2: ["Sorting"]}, {1}, hours_per_day=4,
                    rest_days=[], start=START, from_routine=True)
    eve = days[3]
    assert {t.course_code for t in eve.tasks} == {"CSE-301"}
    kinds = [t.kind for t in eve.tasks]
    assert "paper" in kinds and "revise" in kinds and "check" in kinds
    assert any("Deadlock" in (t.detail or "") for t in eve.tasks if t.kind == "revise")
    assert sum(t.minutes for t in eve.tasks if t.kind != "check") == 240


def test_weak_topics_come_first_and_nearer_exam_gets_more_time():
    exams = [exam(1, "CSE-301", START + timedelta(days=5)), exam(2, "CSE-303", START + timedelta(days=12))]
    days, _ = build(exams, {1: ["Deadlock"]}, {1: ["Paging", "Deadlock"], 2: ["Sorting", "Graphs"]}, set(),
                    hours_per_day=2, rest_days=[], start=START, from_routine=False)
    first_301 = [t for d in days for t in d.tasks if t.course_code == "CSE-301"]
    assert first_301[0].topic == "Deadlock" and first_301[0].kind == "study"
    assert "weak topic" in first_301[0].detail
    assert first_301[1].kind == "practice" and first_301[1].link == "/student/quiz"
    before = [t for d in days[:5] for t in d.tasks]
    m301 = sum(t.minutes for t in before if t.course_code == "CSE-301")
    m303 = sum(t.minutes for t in before if t.course_code == "CSE-303")
    assert m301 > m303
    assert all(t.kind != "check" for d in days for t in d.tasks)  # own dates: no seat to check


def test_rest_days_are_free_unless_an_exam_is_next():
    sunday = START + timedelta(days=6)
    exams = [exam(1, "CSE-301", START + timedelta(days=8)), exam(2, "CSE-303", sunday + timedelta(days=1))]
    days, _ = build(exams, {}, {}, set(), hours_per_day=3, rest_days=[sunday.weekday(), START.weekday()],
                    start=START, from_routine=False)
    by_day = {d.date: d for d in days}
    assert by_day[START].rest and not by_day[START].tasks
    assert not by_day[sunday].rest and by_day[sunday].tasks  # CSE-303 is on Monday
    assert all(t.course_code == "CSE-303" for t in by_day[sunday].tasks)
    generic = [t.topic for d in days for t in d.tasks if t.kind == "study"]
    assert "Lecture notes and slides" in generic  # no bank topics: generic ones


def test_merges_blocks_and_warns_when_time_is_short():
    exams = [exam(1, "CSE-301", START + timedelta(days=1))]
    days, warnings = build(exams, {}, {1: ["Deadlock"]}, set(), hours_per_day=1, rest_days=[], start=START,
                           from_routine=False)
    assert any("CSE-301" in w for w in warnings)
    ids = [t.id for d in days for t in d.tasks]
    assert len(ids) == len(set(ids))


# --- API -------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module", autouse=True)
def campus(session_factory):
    publish_campus(session_factory, EXAM_START)


@pytest.fixture()
def student(client):
    return auth(client, STUDENT)


def test_planner_from_the_exam_routine(client, student):
    o = client.get(f"{API}/student/planner", headers=student).json()
    assert o["plan"] is None and o["schedule_id"] and o["upcoming"] and o["courses"]
    assert all(e["day"] >= date.today().isoformat() and e["seat"] for e in o["upcoming"])

    r = client.post(f"{API}/student/planner", headers=student, json={"hours_per_day": 3, "rest_days": [4]})
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["source"] == "routine" and plan["exams"] and plan["total_tasks"] > 5 and not plan["stale"]
    assert plan["days"][0]["date"] == date.today().isoformat()
    assert plan["days"][-1]["date"] == max(e["day"] for e in plan["exams"])
    task = next(t for d in plan["days"] for t in d["tasks"] if t["kind"] != "exam")

    r = client.patch(f"{API}/student/planner/tasks/{task['id']}", headers=student, json={"done": True})
    assert r.status_code == 200 and r.json()["done_tasks"] == 1
    assert client.patch(f"{API}/student/planner/tasks/nope", headers=student, json={"done": True}).status_code == 404
    again = client.get(f"{API}/student/planner", headers=student).json()["plan"]
    assert again["done_tasks"] == 1 and again["id"] == plan["id"]

    dash = client.get(f"{API}/student/dashboard", headers=student).json()
    assert dash["plan_today"] and dash["plan_today"]["next_exam"]


def test_planner_with_own_dates(client, student, session_factory):
    courses = client.get(f"{API}/student/planner", headers=student).json()["courses"]
    day = (date.today() + timedelta(days=10)).isoformat()
    r = client.post(f"{API}/student/planner", headers=student, json={
        "hours_per_day": 2, "exams": [{"course_id": courses[0]["course_id"], "day": day}]})
    assert r.status_code == 201, r.text
    assert r.json()["source"] == "custom" and len(r.json()["exams"]) == 1

    with session_factory() as db:
        not_mine = db.scalar(select(Course.id).where(Course.id.not_in([c["course_id"] for c in courses])))
    bad = client.post(f"{API}/student/planner", headers=student, json={"exams": [{"course_id": not_mine, "day": day}]})
    assert bad.status_code == 400
    past = client.post(f"{API}/student/planner", headers=student, json={
        "exams": [{"course_id": courses[0]["course_id"], "day": (date.today() - timedelta(days=1)).isoformat()}]})
    assert past.status_code == 400
    dup = client.post(f"{API}/student/planner", headers=student, json={
        "exams": [{"course_id": courses[0]["course_id"], "day": day}] * 2})
    assert dup.status_code == 422
    assert client.post(f"{API}/student/planner", headers=student, json={"rest_days": [9]}).status_code == 422
    assert client.delete(f"{API}/student/planner", headers=student).status_code == 204
    assert client.get(f"{API}/student/planner", headers=student).json()["plan"] is None


def test_exam_reminders_once(session_factory):
    with session_factory() as db:
        first = db.scalar(select(func.min(ExamSlot.exam_date)).join(ExamEntry, ExamEntry.exam_slot_id == ExamSlot.id))
        sent = jobs.exam_reminders(db, first - timedelta(days=1))
        db.commit()
        assert sent > 0
        assert jobs.exam_reminders(db, first - timedelta(days=1)) == 0
        rows = db.scalars(select(Notification).where(Notification.kind == "exam_reminder")).all()
        assert any(r.title.startswith("Exam tomorrow") and "seat" in (r.body or "") for r in rows)
        assert any(r.title.startswith("Invigilation tomorrow") for r in rows)


def test_plan_reminder_after_seven(client, student, session_factory):
    client.post(f"{API}/student/planner", headers=student, json={"hours_per_day": 2})
    with session_factory() as db:
        early = datetime.combine(date.today(), time(6, 30))
        assert jobs.plan_reminders(db, early) == 0
        now = datetime.combine(date.today(), time(8))
        sent = jobs.plan_reminders(db, now)
        db.commit()
        assert sent == 1
        assert jobs.plan_reminders(db, now) == 0
        stu = db.scalar(select(User).where(User.email == STUDENT))
        n = db.scalar(select(Notification).where(Notification.user_id == stu.id, Notification.kind == "study_plan"))
        assert n.title.startswith("Today's study plan") and n.link == "/student/planner"
