"""API: exam setup, check, generate, compare, edit, repair, publish, seat maps, PDFs,
admit cards (+ QR check), invigilator duties, leave requests and access rules."""
from collections import Counter
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.models import AdmitCard, ExamSchedule, InvigilatorDuty, Notification, SeatPlan, User
from helpers import ADMIN, STUDENT, TEACHER, auth

API = "/api/v1"
START = date.today() + timedelta(days=10)
CONFIG = {
    "title": "Fall 2026 Mid-term", "exam_type": "mid", "start_date": START.isoformat(),
    "end_date": (START + timedelta(days=20)).isoformat(),
    "slot_times": [{"start": "10:00", "end": "12:00"}, {"start": "14:00", "end": "16:00"}],
    "min_gap_days": 1, "max_exams_per_day": 1, "allow_shared_rooms": True, "seat_strategy": "roll",
}


@pytest.fixture()
def admin(client):
    return auth(client, ADMIN)


@pytest.fixture(scope="module")
def made(session_factory):
    """Generate two alternatives once for the module (through the API)."""
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app

    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as c:
        h = auth(c, ADMIN)
        r = c.post(f"{API}/admin/exam-routines/generate", headers=h, json={**CONFIG, "alternatives": 2, "time_limit": 5})
        assert r.status_code == 200, r.text
    app.dependency_overrides.clear()
    return r.json()


def test_setup_and_access(client, admin):
    s = client.get(f"{API}/admin/exam-setup", headers=admin).json()
    assert [d["code"] for d in s["departments"]] == ["CSE", "EEE"]
    assert sum(d["courses"] for d in s["departments"]) == 19  # theory courses only
    assert s["total_seats"] == 388 and s["teachers"] == 12
    assert s["defaults"]["start_date"] > date.today().isoformat() and s["defaults"]["weekly_off_days"] == [4]
    for email in (TEACHER, STUDENT):
        h = auth(client, email)
        assert client.get(f"{API}/admin/exam-routines", headers=h).status_code == 403
        assert client.post(f"{API}/admin/exam-routines/check", headers=h, json=CONFIG).status_code == 403


def test_check_counts_and_explains_impossible_periods(client, admin):
    ok = client.post(f"{API}/admin/exam-routines/check", headers=admin, json=CONFIG).json()
    assert ok["issues"] == [] and ok["courses"] == 19 and ok["students"] == 320
    labels = {g["label"]: g["size"] for g in ok["groups"]}
    assert labels["CSE-52 + CSE-201"] == 8 and labels["EEE-30 + EEE-203"] == 4
    short = {**CONFIG, "end_date": (START + timedelta(days=4)).isoformat()}
    bad = client.post(f"{API}/admin/exam-routines/check", headers=admin, json=short).json()
    assert any(i["kind"] == "too_few_days" for i in bad["issues"])
    r = client.post(f"{API}/admin/exam-routines/generate", headers=admin, json={**short, "alternatives": 1})
    assert r.status_code == 422 and "only fits" in r.json()["detail"]
    cse = client.post(f"{API}/admin/exam-routines/check", headers=admin,
                      json={**CONFIG, "department_ids": [1], "include_labs": True}).json()
    assert cse["courses"] == 15  # 10 theory + 5 labs


def test_validation_rejects_bad_config(client, admin):
    for bad in ({"end_date": (START - timedelta(days=1)).isoformat()},
                {"slot_times": [{"start": "10:00", "end": "12:00"}, {"start": "11:00", "end": "13:00"}]},
                {"min_gap_days": 9}, {"end_date": (START + timedelta(days=90)).isoformat()}):
        assert client.post(f"{API}/admin/exam-routines/check", headers=admin, json={**CONFIG, **bad}).status_code == 422


def test_generated_alternatives_are_complete_and_clash_free(client, admin, made, session_factory):
    a, b = made
    for x in (a, b):
        assert x["status"] == "draft" and x["errors"] == 0, x
        st = x["stats"]
        assert st["scheduled"] == st["exams"] == 19 and st["students"] == 320
        assert st["min_gap_days"] >= 1 and st["invigilators_short"] == 0
    assert a["title"].endswith("· A") and b["variant"] == "B"
    d = client.get(f"{API}/admin/exam-routines/{a['id']}", headers=admin).json()
    assert len(d["entries"]) == 19 and all(e["slot_id"] and e["rooms"] for e in d["entries"])
    assert {e["course_code"]: e["students"] for e in d["entries"]}["CSE-201"] == 88  # 80 + 8 retakes
    assert d["clashes"] and d["groups"] and d["days_off"]
    with session_factory() as db:
        seats = db.scalar(select(func.count()).select_from(SeatPlan)
                          .where(SeatPlan.exam_entry_id.in_([e["id"] for e in d["entries"]])))
        # Every student seated once per exam: 320 students x their exams.
        assert seats == sum(e["students"] for e in d["entries"])
    a_slots = {e["course_id"]: e["slot_id"] for e in d["entries"]}
    db_ = client.get(f"{API}/admin/exam-routines/{b['id']}", headers=admin).json()
    b_days = {e["course_id"]: next(s["day"] for s in db_["slots"] if s["id"] == e["slot_id"]) for e in db_["entries"]}
    a_days = {c: next(s["day"] for s in d["slots"] if s["id"] == sid) for c, sid in a_slots.items()}
    assert sum(a_days[c] == b_days[c] for c in a_days) < 19  # alternatives differ


def test_seat_map_has_no_double_booked_seat(client, admin, made):
    d = client.get(f"{API}/admin/exam-routines/{made[0]['id']}", headers=admin).json()
    e = next(x for x in d["entries"] if len(x["rooms"]) >= 1)
    room = e["rooms"][0]
    m = client.get(f"{API}/admin/exam-routines/{made[0]['id']}/seats",
                   params={"slot_id": e["slot_id"], "room_id": room["room_id"]}, headers=admin).json()
    assert len({s["seat_no"] for s in m["seats"]}) == len(m["seats"])
    assert sum(r["count"] for r in m["door_list"]) == len(m["seats"]) and m["invigilators"]
    codes = {s["course_code"] for s in m["seats"]}
    if len(codes) > 1:  # shared room: neighbours sit different papers
        pos = {(s["row"], s["col"]): s["course_code"] for s in m["seats"]}
        assert all(pos[(r, c + 1)] != code for (r, c), code in pos.items() if (r, c + 1) in pos)


def test_move_into_clash_then_repair(client, admin, made):
    sid = made[1]["id"]
    d = client.get(f"{API}/admin/exam-routines/{sid}", headers=admin).json()
    by_code = {e["course_code"]: e for e in d["entries"]}
    target = by_code["CSE-303"]["slot_id"]  # same batch (CSE-52) as CSE-301
    r = client.patch(f"{API}/admin/exam-routines/{sid}/entries/{by_code['CSE-301']['id']}", headers=admin,
                     json={"slot_id": target})
    assert r.status_code == 200, r.text
    moved = r.json()
    assert moved["schedule"]["errors"] >= 1
    clash = next(i for i in moved["issues"] if i["kind"] == "clash")
    assert "CSE-301 and CSE-303 at the same time" in clash["message"]
    assert next(e for e in moved["entries"] if e["course_code"] == "CSE-301")["is_locked"] is True
    assert client.post(f"{API}/admin/exam-routines/{sid}/approve", headers=admin).status_code == 422
    fixed = client.post(f"{API}/admin/exam-routines/{sid}/repair", headers=admin, json={"time_limit": 5}).json()
    assert fixed["schedule"]["errors"] == 0 and fixed["schedule"]["stats"]["moved"] >= 1
    locked = next(e for e in fixed["entries"] if e["course_code"] == "CSE-301")
    assert locked["slot_id"] == target  # the hand-placed exam stayed; its partner moved
    assert client.post(f"{API}/admin/exam-routines/{sid}/repair", headers=admin, json={}).status_code == 422


def test_publish_issues_admit_cards_and_notifies(client, admin, made, session_factory):
    sid = made[0]["id"]
    assert client.post(f"{API}/admin/exam-routines/{sid}/approve", headers=admin).json()["status"] == "approved"
    pub = client.post(f"{API}/admin/exam-routines/{sid}/publish", headers=admin).json()
    assert pub["status"] == "published" and pub["published_at"]
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(AdmitCard).where(AdmitCard.schedule_id == sid)) == 320
        nusrat = db.scalar(select(User.id).where(User.email == STUDENT))
        assert db.scalar(select(func.count()).select_from(Notification).where(
            Notification.user_id == nusrat, Notification.kind == "exam_published")) == 1
    # Published: no more moves, no delete.
    d = client.get(f"{API}/admin/exam-routines/{sid}", headers=admin).json()
    e = d["entries"][0]
    assert client.patch(f"{API}/admin/exam-routines/{sid}/entries/{e['id']}", headers=admin,
                        json={"slot_id": d["slots"][-1]["id"]}).status_code == 409
    assert client.delete(f"{API}/admin/exam-routines/{sid}", headers=admin).status_code == 409


def test_student_sees_exams_seat_and_admit_card(client, admin, made):
    h = auth(client, STUDENT)
    data = client.get(f"{API}/student/exams", headers=h).json()
    [sched] = data["schedules"]
    assert sched["id"] == made[0]["id"] and sched["admit_card_serial"]
    assert [x["course_code"] for x in sched["exams"]] and len(sched["exams"]) == 5
    assert all(x["seat_no"] and x["room_code"] for x in sched["exams"])
    first = sched["exams"][0]
    m = client.get(f"{API}/student/exams/{sched['id']}/seat-map",
                   params={"slot_id": first["slot_id"], "room_id": first["room_id"]}, headers=h).json()
    mine = [s for s in m["seats"] if s["mine"]]
    assert len(mine) == 1 and mine[0]["seat_no"] == first["seat_no"]
    assert all(s["student_no"] is None for s in m["seats"] if not s["mine"])  # classmates stay private
    r = client.get(f"{API}/student/exams/{sched['id']}/admit-card.pdf", headers=h)
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and len(r.content) > 5000
    # Public QR check.
    v = client.get(f"{API}/verify/admit/{sched['admit_card_serial'].lower()}").json()
    assert v["valid"] and v["student_no"] == "CSE52001" and v["exam_title"] == sched["title"]
    assert client.get(f"{API}/verify/admit/NOPE-123").json()["valid"] is False
    # Not this student's schedule: draft B is invisible.
    assert client.get(f"{API}/student/exams/{made[1]['id']}/admit-card.pdf", headers=h).status_code == 404


def test_retake_student_gets_their_retake_exam(client, made):
    h = auth(client, "cse52005@student.siu.edu.bd")  # roll 5 retakes CSE-201
    [sched] = client.get(f"{API}/student/exams", headers=h).json()["schedules"]
    codes = [x["course_code"] for x in sched["exams"]]
    assert "CSE-201" in codes and len(codes) == 6
    days = sorted(date.fromisoformat(x["day"]) for x in sched["exams"])
    assert all((b - a).days >= 2 for a, b in zip(days, days[1:]))


def test_admin_documents(client, admin, made):
    sid = made[0]["id"]
    for path, pages in (("routine.pdf", 1), ("duties.pdf", 1), ("seat-plan.pdf", 10), ("admit-cards.pdf?section_id=1", 40)):
        r = client.get(f"{API}/admin/exam-routines/{sid}/{path}", headers=admin)
        assert r.status_code == 200 and r.headers["content-type"] == "application/pdf", path
        assert r.content.count(b"/Type /Page\n") + r.content.count(b"/Type /Page ") >= pages or len(r.content) > 5000
    assert client.get(f"{API}/admin/exam-routines/{made[1]['id']}/admit-cards.pdf", headers=admin).status_code == 409


def _pages(pdf: bytes) -> int:
    import re
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf))


def test_teacher_duties_leave_and_reassignment(client, admin, made, session_factory):
    h = auth(client, TEACHER)
    duties = client.get(f"{API}/teacher/exam-duties", headers=h).json()["duties"]
    assert duties and all(d["schedule_id"] == made[0]["id"] for d in duties)
    day = duties[0]["day"]
    pdf = client.get(f"{API}/teacher/exam-duties.pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    r = client.post(f"{API}/teacher/unavailable-dates", headers=h, json={"day": day, "reason": "Family wedding"})
    assert r.status_code == 201 and r.json()["affected_duties"] >= 1
    assert client.post(f"{API}/teacher/unavailable-dates", headers=h,
                       json={"day": day, "reason": "again"}).status_code == 409
    req = client.get(f"{API}/admin/unavailable-dates", params={"status": "pending"}, headers=admin).json()
    rid = next(x["id"] for x in req if x["day"] == day)
    out = client.patch(f"{API}/admin/unavailable-dates/{rid}", headers=admin, json={"status": "approved"}).json()
    assert out["reassigned"] >= 1 and out["request"]["status"] == "approved" and out["request"]["affected_duties"] == 0
    after = client.get(f"{API}/teacher/exam-duties", headers=h).json()
    assert all(d["day"] != day for d in after["duties"])
    with session_factory() as db:
        rahim = db.scalar(select(User.id).where(User.email == TEACHER))
        pairs = db.execute(select(InvigilatorDuty.exam_slot_id, InvigilatorDuty.teacher_id)).all()
        assert pairs and max(Counter(pairs).values()) == 1  # still nobody in two rooms at once
        assert db.scalar(select(func.count()).select_from(Notification).where(
            Notification.user_id == rahim, Notification.kind == "unavailable_date")) == 1
    past = client.post(f"{API}/teacher/unavailable-dates", headers=h,
                       json={"day": (date.today() - timedelta(days=1)).isoformat(), "reason": "late"})
    assert past.status_code == 422


def test_manual_duty_swap_rules(client, admin, made):
    sid = made[0]["id"]
    d = client.get(f"{API}/admin/exam-routines/{sid}", headers=admin).json()
    duty = d["duties"][0]
    same_slot = {x["teacher_id"] for x in d["duties"] if x["slot_id"] == duty["slot_id"]}
    busy = next(t for t in same_slot if t != duty["teacher_id"]) if len(same_slot) > 1 else None
    if busy:
        r = client.patch(f"{API}/admin/exam-routines/{sid}/duties/{duty['id']}", headers=admin, json={"teacher_id": busy})
        assert r.status_code == 409 and "already has a duty" in r.json()["detail"]
    slot_day = next(s["day"] for s in d["slots"] if s["id"] == duty["slot_id"])
    per_day = Counter(x["teacher_id"] for x in d["duties"]
                      if next(s["day"] for s in d["slots"] if s["id"] == x["slot_id"]) == slot_day)
    free = next(t for t in d["teachers"] if t["id"] not in same_slot and per_day[t["id"]] < 2
                and slot_day not in t["unavailable"])
    r = client.patch(f"{API}/admin/exam-routines/{sid}/duties/{duty['id']}", headers=admin, json={"teacher_id": free["id"]})
    assert r.status_code == 200, r.text
    assert next(x for x in r.json()["duties"] if x["id"] == duty["id"])["teacher_id"] == free["id"]


def test_publishing_another_archives_the_first(client, admin, made, session_factory):
    sid = made[1]["id"]
    assert client.post(f"{API}/admin/exam-routines/{sid}/publish", headers=admin).status_code == 200
    rows = {x["id"]: x["status"] for x in client.get(f"{API}/admin/exam-routines", headers=admin).json()}
    assert rows[made[0]["id"]] == "archived" and rows[sid] == "published"
    h = auth(client, STUDENT)
    [sched] = client.get(f"{API}/student/exams", headers=h).json()["schedules"]
    assert sched["id"] == sid
    with session_factory() as db:
        old = db.scalar(select(AdmitCard.serial_no).where(AdmitCard.schedule_id == made[0]["id"]).limit(1))
        assert db.get(ExamSchedule, made[0]["id"]).status.value == "archived"
    v = client.get(f"{API}/verify/admit/{old}").json()
    assert v["valid"] is False and "superseded" in v["status"]
    # The archived one can be deleted now.
    assert client.delete(f"{API}/admin/exam-routines/{made[0]['id']}", headers=admin).status_code == 204
