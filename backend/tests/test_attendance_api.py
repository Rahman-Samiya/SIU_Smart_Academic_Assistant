"""API: attendance by checklist and by QR check-in, low-attendance alerts, reports, the
student's view, and closing an expired check-in from the background jobs."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select, update

from app.db.base import utcnow
from app.models import (
    Attendance, AttendanceSession, Course, CourseOffering, Enrollment, Notification, Section, StudentProfile, TimeSlot,
    User,
)
from app.services import attendance as svc
from app.services import jobs
from helpers import STUDENT, TEACHER, auth, publish_campus

API = "/api/v1"


@pytest.fixture(scope="module", autouse=True)
def campus(session_factory):
    publish_campus(session_factory, date.today() + timedelta(days=5))


@pytest.fixture(autouse=True)
def fresh_limits():
    svc.checkin_limiter.reset()


@pytest.fixture()
def ids(session_factory):
    """The CSE-301 section the demo student is in (taught by Rahim), a student of another
    section, and the time slots."""
    with session_factory() as db:
        stu = db.scalar(select(User).where(User.email == STUDENT))
        off = db.scalar(select(CourseOffering).join(Course).join(Enrollment, Enrollment.offering_id == CourseOffering.id)
                        .where(Course.code == "CSE-301", Enrollment.student_id == stu.id))
        outsider = db.scalar(select(User).join(StudentProfile, StudentProfile.user_id == User.id)
                             .where(User.id.not_in(select(Enrollment.student_id)
                                                   .where(Enrollment.offering_id == off.id))).limit(1))
        other_off = db.scalar(select(CourseOffering.id).where(CourseOffering.teacher_id.is_not(None),
                                                              CourseOffering.teacher_id != off.teacher_id).limit(1))
        slots = db.scalars(select(TimeSlot.id).order_by(TimeSlot.sort_order)).all()
        return {"offering": off.id, "student": stu.id, "outsider": outsider.email, "other_offering": other_off,
                "slots": list(slots)}


@pytest.fixture()
def teacher(client):
    return auth(client, TEACHER)


@pytest.fixture()
def student(client):
    return auth(client, STUDENT)


def _open(client, h, offering, day, slot):
    return client.post(f"{API}/teacher/attendance/sessions", headers=h,
                       json={"offering_id": offering, "class_date": day.isoformat(), "time_slot_id": slot})


def test_teacher_day_lists_routine_classes(client, teacher):
    found = None
    for back in range(7):
        r = client.get(f"{API}/teacher/attendance/day", headers=teacher,
                       params={"day": (date.today() - timedelta(days=back)).isoformat()})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["offerings"] and body["slots"]
        if body["meetings"]:
            found = body
            break
    assert found, "Rahim should have a class in the last week"
    m = found["meetings"][0]
    assert m["kind"] in ("routine", "makeup") and m["room_code"] and m["course_code"].startswith("CSE-")
    assert m["session_id"] is None


def test_checklist_marks_and_counts(client, teacher, ids):
    day = date.today() - timedelta(days=1)
    r = _open(client, teacher, ids["offering"], day, ids["slots"][0])
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["counts"]["total"] == len(s["students"]) == s["counts"]["unmarked"] > 10
    assert s["editable"] and s["method"] == "manual"
    # Opening the same class again returns the same record.
    assert _open(client, teacher, ids["offering"], day, ids["slots"][0]).json()["id"] == s["id"]

    first, second = s["students"][0]["student_id"], s["students"][1]["student_id"]
    r = client.put(f"{API}/teacher/attendance/sessions/{s['id']}/marks", headers=teacher,
                   json={"marks": [{"student_id": first, "status": "absent"}, {"student_id": second, "status": "late"}],
                         "rest": "present"})
    assert r.status_code == 200, r.text
    c = r.json()["counts"]
    assert (c["absent"], c["late"], c["unmarked"]) == (1, 1, 0)
    assert c["present"] == c["total"] - 2
    rows = {x["student_id"]: x for x in r.json()["students"]}
    assert rows[first]["status"] == "absent" and rows[first]["percent"] == 0
    assert rows[second]["percent"] == 100  # late counts as attended

    # Correcting one mark later.
    r = client.put(f"{API}/teacher/attendance/sessions/{s['id']}/marks", headers=teacher,
                   json={"marks": [{"student_id": first, "status": "present"}]})
    assert r.json()["counts"]["absent"] == 0


def test_session_rules(client, teacher, ids):
    assert _open(client, teacher, ids["offering"], date.today() + timedelta(days=1), ids["slots"][0]).status_code == 400
    old = _open(client, teacher, ids["offering"], date.today() - timedelta(days=svc.EDIT_DAYS + 1), ids["slots"][0])
    assert old.status_code == 400 and "days" in old.json()["detail"]
    # Another teacher's section.
    assert _open(client, teacher, ids["other_offering"], date.today(), ids["slots"][0]).status_code == 404
    s = _open(client, teacher, ids["offering"], date.today() - timedelta(days=2), ids["slots"][1]).json()
    r = client.put(f"{API}/teacher/attendance/sessions/{s['id']}/marks", headers=teacher,
                   json={"marks": [{"student_id": 999999, "status": "present"}]})
    assert r.status_code == 400
    dup = client.put(f"{API}/teacher/attendance/sessions/{s['id']}/marks", headers=teacher,
                     json={"marks": [{"student_id": ids["student"], "status": "present"},
                                     {"student_id": ids["student"], "status": "absent"}]})
    assert dup.status_code == 422
    # A student can't use the teacher's endpoints.
    assert client.get(f"{API}/teacher/attendance/sessions/{s['id']}", headers=auth(client, STUDENT)).status_code == 403
    assert client.delete(f"{API}/teacher/attendance/sessions/{s['id']}", headers=teacher).status_code == 204


def test_low_attendance_alert_is_sent_once(client, teacher, ids, session_factory):
    target = ids["student"]
    sessions = []
    for i, slot in enumerate(ids["slots"][2:6]):
        s = _open(client, teacher, ids["offering"], date.today() - timedelta(days=3 + i), slot).json()
        sessions.append(s["id"])
        client.put(f"{API}/teacher/attendance/sessions/{s['id']}/marks", headers=teacher,
                   json={"marks": [{"student_id": target, "status": "absent"}], "rest": "present"})
    with session_factory() as db:
        alerts = db.scalars(select(Notification).where(Notification.user_id == target,
                                                       Notification.kind == "attendance_low")).all()
    assert len(alerts) == 1, [a.title for a in alerts]
    assert "CSE-301" in alerts[0].title and alerts[0].link == "/student/attendance"
    # Clean up so later tests start from a good record.
    for sid in sessions:
        client.delete(f"{API}/teacher/attendance/sessions/{sid}", headers=teacher)


def test_qr_check_in(client, teacher, student, ids, session_factory):
    s = _open(client, teacher, ids["offering"], date.today(), ids["slots"][-1]).json()
    r = client.post(f"{API}/teacher/attendance/sessions/{s['id']}/qr", headers=teacher, json={"minutes": 5})
    assert r.status_code == 200, r.text
    qr = r.json()
    assert qr["open"] and len(qr["code"]) == 6 and qr["svg"].startswith("<svg") and "?t=" in qr["url"]
    token = qr["url"].split("t=")[1].split("&")[0]

    # Wrong code, then the right one typed in (no token), then scanning again.
    bad = "000000" if qr["code"] != "000000" else "111111"
    assert client.post(f"{API}/student/attendance/check-in", headers=student, json={"code": bad}).status_code == 400
    r = client.post(f"{API}/student/attendance/check-in", headers=student, json={"code": qr["code"]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "present" and not r.json()["already"] and r.json()["course_code"] == "CSE-301"
    again = client.post(f"{API}/student/attendance/check-in", headers=student, json={"code": qr["code"], "token": token})
    assert again.json()["already"]

    # A code from two steps ago no longer works; a student of another section is refused.
    with session_factory() as db:
        live = db.get(AttendanceSession, s["id"])
        old_code = svc.qr_code(live.qr_token, svc._step() - 2)
    stale = client.post(f"{API}/student/attendance/check-in", headers=student, json={"code": old_code, "token": token})
    assert stale.status_code == 400 and "changed" in stale.json()["detail"]
    outsider = auth(client, ids["outsider"])
    r = client.post(f"{API}/student/attendance/check-in", headers=outsider, json={"code": qr["code"], "token": token})
    assert r.status_code == 403

    state = client.get(f"{API}/teacher/attendance/sessions/{s['id']}/qr", headers=teacher).json()
    assert state["counts"]["present"] == 1 and state["recent"]

    # Closing the check-in marks everyone else absent.
    closed = client.delete(f"{API}/teacher/attendance/sessions/{s['id']}/qr", headers=teacher).json()
    assert not closed["qr_open"] and closed["counts"]["unmarked"] == 0
    assert closed["counts"]["absent"] == closed["counts"]["total"] - 1
    mine = next(x for x in closed["students"] if x["student_id"] == ids["student"])
    assert mine["status"] == "present" and mine["source"] == "qr"
    gone = client.post(f"{API}/student/attendance/check-in", headers=student, json={"code": qr["code"], "token": token})
    assert gone.status_code == 400 and "closed" in gone.json()["detail"]


def test_qr_only_for_today(client, teacher, ids):
    s = _open(client, teacher, ids["offering"], date.today() - timedelta(days=1), ids["slots"][1]).json()
    r = client.post(f"{API}/teacher/attendance/sessions/{s['id']}/qr", headers=teacher, json={"minutes": 5})
    assert r.status_code == 400


def test_check_in_rate_limit(client, student):
    codes = [client.post(f"{API}/student/attendance/check-in", headers=student, json={"code": f"{i:06d}"}).status_code
             for i in range(11)]
    assert codes[-1] == 429


def test_expired_check_in_closed_by_jobs(client, teacher, ids, session_factory):
    s = _open(client, teacher, ids["offering"], date.today(), ids["slots"][-2]).json()
    client.post(f"{API}/teacher/attendance/sessions/{s['id']}/qr", headers=teacher, json={"minutes": 1})
    with session_factory() as db:
        db.execute(update(AttendanceSession).where(AttendanceSession.id == s["id"])
                   .values(qr_expires_at=utcnow() - timedelta(seconds=5)))
        db.commit()
        assert jobs.run_due(db)["qr_closed"] == 1
        row = db.get(AttendanceSession, s["id"])
        assert row.qr_token is None
        marks = db.scalars(select(Attendance).where(Attendance.session_id == s["id"])).all()
        assert marks and all(m.status.value == "absent" for m in marks)


def test_reports_and_student_view(client, teacher, student, ids):
    courses = client.get(f"{API}/teacher/attendance/courses", headers=teacher).json()
    mine = next(c for c in courses if c["offering_id"] == ids["offering"])
    assert mine["sessions"] >= 2 and mine["average"] is not None

    rep = client.get(f"{API}/teacher/attendance/report", headers=teacher, params={"offering_id": ids["offering"]})
    assert rep.status_code == 200
    body = rep.json()
    assert body["threshold"] == 75 and body["sessions"] and body["students"]
    assert all(s["status"] in ("ok", "warning", "low", "none") for s in body["students"])
    csv = client.get(f"{API}/teacher/attendance/report.csv", headers=teacher, params={"offering_id": ids["offering"]})
    assert csv.status_code == 200 and csv.text.startswith("﻿") and "Student ID" in csv.text
    assert "attachment" in csv.headers["content-disposition"]
    assert client.get(f"{API}/teacher/attendance/report", headers=teacher,
                      params={"offering_id": ids["other_offering"]}).status_code == 404

    me = client.get(f"{API}/student/attendance", headers=student).json()
    assert me["threshold"] == 75
    c = next(x for x in me["courses"] if x["course_code"] == "CSE-301")
    assert c["held"] >= 2 and c["percent"] is not None and c["records"]
    assert c["remaining"] > 0 and isinstance(c["can_miss"], int)
    dash = client.get(f"{API}/student/dashboard", headers=student).json()
    assert any(a["course_code"] == "CSE-301" and a["percent"] is not None for a in dash["attendance"])


def test_can_miss_math():
    # 8 of 10 attended, 10 classes left, 75% minimum: 18 + 10 - ceil(0.75 * 20) = 3 more absences allowed.
    assert svc.can_miss(8, 10, 10, 75) == 3
    assert svc.can_miss(2, 10, 2, 75) < 0  # can't reach the minimum any more
    assert svc.can_miss(0, 0, 0, 75) is None
    assert svc.status_of(None, 75) == "none" and svc.status_of(74.9, 75) == "low"
    assert svc.status_of(77, 75) == "warning" and svc.status_of(80, 75) == "ok"


def test_section_label_helper_is_present(session_factory):
    with session_factory() as db:
        s = db.scalar(select(Section))
        assert s.label.startswith(s.batch.code)


def test_admin_reports(client):
    from helpers import ADMIN
    h = auth(client, ADMIN)
    r = client.get(f"{API}/admin/reports", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["routine_name"] and body["exam_schedules"] and body["threshold"] == 75
    assert body["rooms"] and all(0 <= x["percent"] <= 100 for x in body["rooms"])
    assert any(x["used_slots"] > 0 for x in body["rooms"])
    rahim = next(t for t in body["teachers"] if t["name"].startswith("Rahim") or "Rahim" in t["name"])
    assert rahim["weekly_slots"] > 0 and rahim["courses"] > 0 and rahim["attendance_sessions"] > 0
    assert sum(t["duties"] for t in body["teachers"]) > 0
    assert any(row["sessions"] > 0 and row["average"] is not None for row in body["attendance"])
    assert body["average_attendance"] is not None
    assert client.get(f"{API}/admin/reports", headers=auth(client, TEACHER)).status_code == 403


def test_chatbot_answers_attendance(session_factory):
    """"amar attendance koto?" is answered from the student's records in all three languages."""
    import re
    from datetime import datetime

    from app.ai.chatbot.facts import Ctx, attendance
    from app.ai.chatbot.intents import Entities
    from app.models.enums import ChatLang

    with session_factory() as db:
        stu = db.scalar(select(User).where(User.email == STUDENT))
        rahim = db.scalar(select(User).where(User.email == TEACHER))
        for lang in ChatLang:
            f = attendance(Ctx(db, stu, lang, datetime.now()), Entities())
            line = next(x for x in f.lines if "CSE-301" in x)
            assert "%" in line and f.sources[0].link == "/student/attendance"
            if lang == ChatLang.BANGLISH:
                assert not re.search("[\u0980-\u09FF]", f.text())  # Banglish replies stay in Latin letters
        only = attendance(Ctx(db, stu, ChatLang.EN, datetime.now()), Entities(courses=["CSE-301"]))
        assert len(only.lines) == 1
        t = attendance(Ctx(db, rahim, ChatLang.EN, datetime.now()), Entities())
        assert any("CSE-301" in x and "average" in x for x in t.lines)

