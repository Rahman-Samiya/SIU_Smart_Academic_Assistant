"""API: generate, compare, edit, repair, publish, personal routines, exports,
availability-triggered repair, cancellations/reschedules and change requests."""
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select, update

from app.models import Notification, Routine, Semester
from app.models.enums import PlanStatus
from helpers import ADMIN, STUDENT, TEACHER, auth

API = "/api/v1"
TIME = 6  # seconds per alternative: plenty for the demo campus


@pytest.fixture(scope="module", autouse=True)
def semester_around_today(session_factory):
    """Cancellation rules depend on today's date: keep the current semester around it."""
    with session_factory() as db:
        db.execute(update(Semester).where(Semester.is_current.is_(True))
                   .values(start_date=date.today() - timedelta(days=30), end_date=date.today() + timedelta(days=120)))
        db.commit()


@pytest.fixture()
def admin(client):
    return auth(client, ADMIN)


@pytest.fixture(scope="module")
def published(session_factory):
    """Generate + publish once for the module (via the service, to keep tests fast)."""
    from app.services import routines as svc
    from app.services.academic import current_semester
    with session_factory() as db:
        sem = current_semester(db)
        from app.models import User
        actor = db.scalar(select(User).where(User.email == ADMIN))
        [r] = svc.generate(db, sem, actor, alternatives=1, time_limit=TIME)
        svc.publish(db, r, actor)
        db.commit()
        return r.id


def test_setup_and_access(client, admin):
    setup = client.get(f"{API}/admin/routine-setup", headers=admin).json()
    assert setup["semester"] and setup["offerings"] == 56 and setup["meetings"] == 128
    assert [d["name"] for d in setup["days"] if not d["working"]] == ["Friday"]
    assert setup["slots"][3]["break_after"] is True and setup["issues"] == []
    for email in (TEACHER, STUDENT):
        assert client.get(f"{API}/admin/routines", headers=auth(client, email)).status_code == 403


def test_generate_two_alternatives(client, admin):
    r = client.post(f"{API}/admin/routines/generate", headers=admin, json={"alternatives": 2, "time_limit": TIME})
    assert r.status_code == 200, r.text
    a, b = r.json()
    for x in (a, b):
        assert x["status"] == "draft" and x["errors"] == 0
        assert x["stats"]["meetings"] == 128 and x["stats"]["student_gaps"] == 0
    assert a["variant"] == "A" and b["variant"] == "B" and a["name"].endswith("· A")
    d = client.get(f"{API}/admin/routines/{a['id']}", headers=admin).json()
    assert len(d["entries"]) == 128 and d["issues"] == []


def test_manual_edit_creates_conflict_then_repair_fixes_it(client, admin):
    [r] = client.post(f"{API}/admin/routines/generate", headers=admin, json={"alternatives": 1, "time_limit": TIME}).json()
    d = client.get(f"{API}/admin/routines/{r['id']}", headers=admin).json()
    by_section: dict = {}
    for e in d["entries"]:
        by_section.setdefault(e["section_label"], []).append(e)
    a, b = [e for e in by_section["CSE-52 A"] if e["course_type"] == "theory"][:2]
    # Move b on top of a (same section, same time): a clash.
    moved = client.patch(f"{API}/admin/routines/{r['id']}/entries/{b['id']}", headers=admin,
                         json={"day": a["day"], "start_slot_id": a["start_slot_id"], "room_id": a["room_id"]})
    assert moved.status_code == 200
    issues = moved.json()["issues"]
    assert {"section_clash", "room_clash"} <= {i["kind"] for i in issues}
    assert next(e for e in moved.json()["entries"] if e["id"] == b["id"])["is_locked"] is True

    assert client.post(f"{API}/admin/routines/{r['id']}/approve", headers=admin).status_code == 422
    assert client.post(f"{API}/admin/routines/{r['id']}/publish", headers=admin).status_code == 422

    fixed = client.post(f"{API}/admin/routines/{r['id']}/repair", headers=admin, json={"time_limit": TIME})
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["errors"] == 0 and fixed.json()["name"].endswith("(repaired)")
    assert 1 <= fixed.json()["stats"]["moved"] <= 4  # only the clashing classes move
    repaired = client.get(f"{API}/admin/routines/{fixed.json()['id']}", headers=admin).json()
    # Classes held in place during the repair aren't turned into user locks.
    assert sum(e["is_locked"] for e in repaired["entries"]) <= 1

    pdf = client.get(f"{API}/admin/routines/{r['id']}/pdf", headers=admin, params={"view": "room"})
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"


def test_publish_notifies_and_archives_previous(client, admin, published, session_factory):
    with session_factory() as db:
        assert db.get(Routine, published).status == PlanStatus.PUBLISHED
        n = db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == "routine_published"))
        assert n >= 332  # every student and teacher
    copy = client.post(f"{API}/admin/routines/{published}/duplicate", headers=admin).json()
    assert client.patch(f"{API}/admin/routines/{published}/entries/1", headers=admin, json={"day": 1}).status_code == 409
    assert client.delete(f"{API}/admin/routines/{published}", headers=admin).status_code == 409
    assert client.post(f"{API}/admin/routines/{copy['id']}/publish", headers=admin).json()["status"] == "published"
    with session_factory() as db:
        assert db.get(Routine, published).status == PlanStatus.ARCHIVED
        # Put the module's routine back as the published one for the next tests.
        db.get(Routine, copy["id"]).status = PlanStatus.ARCHIVED
        db.get(Routine, published).status = PlanStatus.PUBLISHED
        db.commit()


def test_student_routine_pdf_and_calendar(client, published):
    h = auth(client, STUDENT)
    r = client.get(f"{API}/student/routine", headers=h).json()
    assert r["routine_id"] == published and len(r["entries"]) == 17  # CSE-52 A meetings per week
    assert {e["section_label"] for e in r["entries"]} == {"CSE-52 A"}
    assert client.get(f"{API}/student/routine.pdf", headers=h).content[:5] == b"%PDF-"
    ics = client.get(f"{API}/student/routine.ics", headers=h)
    assert ics.headers["content-type"].startswith("text/calendar")
    text = ics.text
    assert text.count("BEGIN:VEVENT") == 17 and "RRULE:FREQ=WEEKLY" in text and "TZID=Asia/Dhaka" in text

    retake = auth(client, "cse52005@student.siu.edu.bd")
    codes = {e["course_code"] for e in client.get(f"{API}/student/routine", headers=retake).json()["entries"]}
    assert "CSE-201" in codes  # retake class from CSE-54 A


def test_teacher_cancel_and_reschedule(client, published, session_factory):
    h = auth(client, TEACHER)
    mine = client.get(f"{API}/teacher/routine", headers=h).json()
    assert mine["routine_id"] == published and len(mine["entries"]) == 2 * (3 + 3 + 1)
    entry = next(e for e in mine["entries"] if e["course_code"] == "CSE-301" and e["section_label"] == "CSE-52 A")
    on = date.today() + timedelta(days=1)
    while on.weekday() != entry["day"]:
        on += timedelta(days=1)

    wrong_day = client.post(f"{API}/teacher/classes/{entry['id']}/exceptions", headers=h,
                            json={"class_date": str(on + timedelta(days=1)), "kind": "cancel"})
    assert wrong_day.status_code == 422

    with session_factory() as db:
        before = db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == "class_cancel"))
    r = client.post(f"{API}/teacher/classes/{entry['id']}/exceptions", headers=h,
                    json={"class_date": str(on), "kind": "cancel", "reason": "Faculty meeting"})
    assert r.status_code == 201, r.text
    with session_factory() as db:
        after = db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == "class_cancel"))
    assert after - before >= 40  # the section's students (+ admins)
    again = client.post(f"{API}/teacher/classes/{entry['id']}/exceptions", headers=h,
                        json={"class_date": str(on), "kind": "cancel"})
    assert again.status_code == 409

    # Reschedule next week's class to a suggested free time.
    nxt = on + timedelta(days=7)
    target = nxt + timedelta(days=1)
    while target.weekday() == 4:  # skip Friday
        target += timedelta(days=1)
    options = client.get(f"{API}/teacher/classes/{entry['id']}/reschedule-options", headers=h,
                         params={"date": str(target)}).json()
    assert options, "expected at least one free slot"
    opt = options[0]
    moved = client.post(f"{API}/teacher/classes/{entry['id']}/exceptions", headers=h, json={
        "class_date": str(nxt), "kind": "reschedule", "new_date": str(target),
        "new_slot_id": opt["slot_id"], "new_room_id": opt["rooms"][0]["id"]})
    assert moved.status_code == 201, moved.text
    assert moved.json()["new_room_code"] == opt["rooms"][0]["code"]

    student = client.get(f"{API}/student/routine", headers=auth(client, STUDENT)).json()
    assert {x["kind"] for x in student["exceptions"]} == {"cancel", "reschedule"}
    ics = client.get(f"{API}/student/routine.ics", headers=auth(client, STUDENT)).text
    assert "EXDATE" in ics and "(rescheduled)" in ics

    # Someone else's class is invisible to this teacher.
    other = auth(client, "farhana@siu.edu.bd")
    assert client.post(f"{API}/teacher/classes/{entry['id']}/exceptions", headers=other,
                       json={"class_date": str(on), "kind": "cancel"}).status_code == 404


def test_availability_clash_triggers_automatic_repair(client, published, session_factory):
    h = auth(client, "mahmud@siu.edu.bd")
    mine = client.get(f"{API}/teacher/routine", headers=h).json()["entries"]
    e = mine[0]
    grid = client.get(f"{API}/teacher/availability", headers=h).json()
    assert len(grid["slots"]) == 6
    r = client.put(f"{API}/teacher/availability", headers=h, json={"cells": [
        {"day": e["day"], "slot_id": e["start_slot_id"], "status": "unavailable"},
        {"day": 2, "slot_id": grid["slots"][0]["id"], "status": "preferred"},
    ]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["saved"] == 2 and len(body["clashes"]) == 1 and body["repaired_routine_id"]
    repaired = client.get(f"{API}/admin/routines/{body['repaired_routine_id']}", headers=auth(client, ADMIN)).json()
    assert repaired["routine"]["status"] == "draft" and repaired["routine"]["errors"] == 0
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == "routine_repair")) >= 1
    admin_bell = client.get(f"{API}/me/notifications", headers=auth(client, ADMIN)).json()
    assert admin_bell["unread"] >= 1 and "availability" in admin_bell["items"][0]["title"]
    # Back to normal so other tests see the original availability.
    client.put(f"{API}/teacher/availability", headers=h, json={"cells": []})


def test_change_request_flow(client, published):
    h = auth(client, "tasnim@siu.edu.bd")
    entry = client.get(f"{API}/teacher/routine", headers=h).json()["entries"][0]
    r = client.post(f"{API}/teacher/change-requests", headers=h,
                    json={"routine_entry_id": entry["id"], "requested_day": 0, "reason": "I teach at the BUET campus then."})
    assert r.status_code == 201 and r.json()["status"] == "pending" and entry["course_code"] in r.json()["class_text"]
    assert client.post(f"{API}/teacher/change-requests", headers=h, json={
        "routine_entry_id": entry["id"], "reason": "Second request"}).status_code == 409
    admin = auth(client, ADMIN)
    pending = client.get(f"{API}/admin/change-requests", headers=admin, params={"status": "pending"}).json()
    rid = next(x["id"] for x in pending if x["teacher_name"] == "Tasnim Chowdhury")
    done = client.patch(f"{API}/admin/change-requests/{rid}", headers=admin,
                        json={"status": "approved", "review_note": "Moved to Monday."})
    assert done.json()["status"] == "approved"
    bell = client.get(f"{API}/me/notifications", headers=h).json()
    assert "approved" in bell["items"][0]["title"]
    read = client.post(f"{API}/me/notifications/read", headers=h, json={}).json()
    assert read["unread"] == 0


def test_time_slots_and_days_validation(client, admin):
    overlap = client.put(f"{API}/admin/time-slots", headers=admin, json={"slots": [
        {"label": "A", "start": "09:00", "end": "10:00"}, {"label": "B", "start": "09:30", "end": "10:30"}]})
    assert overlap.status_code == 422
    shrink = client.put(f"{API}/admin/time-slots", headers=admin, json={"slots": [
        {"label": "Slot 1", "start": "09:00", "end": "09:50"}]})
    assert shrink.status_code == 409  # later slots are used by routines
    days = client.put(f"{API}/admin/routine-setup/days", headers=admin, json={"working_days": [5, 6, 0, 1, 2, 3]})
    assert [d["name"] for d in days.json()["days"] if not d["working"]] == ["Friday"]
