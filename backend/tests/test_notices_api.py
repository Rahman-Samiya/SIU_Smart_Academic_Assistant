"""API: the notice board (audiences, who may post, drafts and scheduled notices,
notifications), course materials, email settings and email delivery."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.db.base import utcnow
from app.models import Batch, Course, CourseOffering, Enrollment, Notice, Notification, User
from app.services import email as email_svc
from app.services import jobs
from helpers import ADMIN, STUDENT, TEACHER, auth

API = "/api/v1"


@pytest.fixture()
def admin(client):
    return auth(client, ADMIN)


@pytest.fixture()
def teacher(client):
    return auth(client, TEACHER)


@pytest.fixture()
def student(client):
    return auth(client, STUDENT)


@pytest.fixture()
def refs(session_factory):
    with session_factory() as db:
        stu = db.scalar(select(User).where(User.email == STUDENT))
        rahim = db.scalar(select(User).where(User.email == TEACHER))
        mine = db.scalar(select(CourseOffering).join(Course).join(Enrollment, Enrollment.offering_id == CourseOffering.id)
                         .where(Course.code == "CSE-301", Enrollment.student_id == stu.id))
        other = db.scalar(select(CourseOffering.id).where(CourseOffering.teacher_id != rahim.id).limit(1))
        return {"student": stu.id, "teacher": rahim.id, "batch": stu.student_profile.section.batch_id,
                "other_batch": db.scalar(select(Batch.id).where(Batch.id != stu.student_profile.section.batch_id)),
                "offering": mine.id, "other_offering": other}


def _notes(session_factory, user_id, kind="notice"):
    with session_factory() as db:
        return db.scalars(select(Notification).where(Notification.user_id == user_id, Notification.kind == kind)
                          .order_by(Notification.id)).all()


def test_admin_batch_notice_reaches_the_batch_only(client, admin, student, teacher, refs, session_factory):
    before = len(_notes(session_factory, refs["student"]))
    r = client.post(f"{API}/notices", headers=admin, json={
        "title": "Lab fees deadline", "body": "Pay lab fees by Thursday at the accounts office.",
        "target_type": "batch", "target_id": refs["batch"], "is_pinned": True})
    assert r.status_code == 201, r.text
    n = r.json()
    assert n["state"] == "live" and n["target_label"].startswith("Batch ") and n["is_pinned"] and n["can_edit"]
    notes = _notes(session_factory, refs["student"])
    assert len(notes) == before + 1 and notes[-1].title == "Lab fees deadline"
    assert notes[-1].link == "/student/notices"

    seen = client.get(f"{API}/notices", headers=student).json()
    assert seen["items"][0]["id"] == n["id"]  # pinned first
    assert n["id"] not in [x["id"] for x in client.get(f"{API}/notices", headers=teacher).json()["items"]]
    assert client.get(f"{API}/notices", headers=student, params={"q": "lab fees"}).json()["total"] >= 1
    assert client.get(f"{API}/notices", headers=student, params={"q": "zzz-nothing"}).json()["total"] == 0


def test_other_batch_notice_is_hidden(client, admin, student, refs):
    r = client.post(f"{API}/notices", headers=admin, json={
        "title": "Other batch only", "body": "Not for CSE-52.", "target_type": "batch", "target_id": refs["other_batch"]})
    assert r.status_code == 201
    assert r.json()["id"] not in [x["id"] for x in client.get(f"{API}/notices", headers=student).json()["items"]]


def test_teacher_posts_to_own_sections_only(client, teacher, student, refs, session_factory):
    opts = client.get(f"{API}/notices/audiences", headers=teacher).json()
    assert opts and all(o["target_type"] == "offering" for o in opts)
    assert refs["offering"] in [o["target_id"] for o in opts]

    r = client.post(f"{API}/notices", headers=teacher, json={
        "title": "CT-2 moved", "body": "CT-2 is on Monday now.", "target_type": "offering",
        "target_id": refs["offering"], "is_pinned": True})
    assert r.status_code == 201, r.text
    assert not r.json()["is_pinned"]  # only admins pin
    assert r.json()["target_label"].startswith("CSE-301")
    assert _notes(session_factory, refs["student"])[-1].title == "CT-2 moved"
    assert r.json()["id"] in [x["id"] for x in client.get(f"{API}/notices", headers=student).json()["items"]]
    assert r.json()["id"] in [x["id"] for x in client.get(f"{API}/notices", headers=teacher).json()["items"]]

    everyone = client.post(f"{API}/notices", headers=teacher, json={"title": "Hi all", "body": "Hello everyone",
                                                                     "target_type": "all"})
    assert everyone.status_code == 403
    other = client.post(f"{API}/notices", headers=teacher, json={"title": "Not mine", "body": "Hello there",
                                                                  "target_type": "offering",
                                                                  "target_id": refs["other_offering"]})
    assert other.status_code == 403
    assert client.post(f"{API}/notices", headers=student, json={"title": "x" * 5, "body": "y" * 5}).status_code == 403


def test_validation(client, admin):
    assert client.post(f"{API}/notices", headers=admin, json={"title": "No target", "body": "Body text",
                                                               "target_type": "batch"}).status_code == 422
    start = (utcnow() + timedelta(days=2)).isoformat()
    r = client.post(f"{API}/notices", headers=admin, json={
        "title": "Bad expiry", "body": "Body text", "publish_now": False, "published_at": start,
        "expires_at": (utcnow() + timedelta(days=1)).isoformat()})
    assert r.status_code == 422


def test_draft_then_publish(client, admin, refs, session_factory):
    r = client.post(f"{API}/notices", headers=admin, json={"title": "Draft notice", "body": "Not yet",
                                                            "publish_now": False})
    n = r.json()
    assert n["state"] == "draft"
    assert not [x for x in _notes(session_factory, refs["student"]) if x.title == "Draft notice"]
    assert "draft" in [x["state"] for x in client.get(f"{API}/notices/manage", headers=admin,
                                                         params={"state": "draft"}).json()]
    r = client.patch(f"{API}/notices/{n['id']}", headers=admin, json={"publish_now": True, "body": "Now it's out"})
    assert r.json()["state"] == "live"
    assert [x for x in _notes(session_factory, refs["student"]) if x.title == "Draft notice"]


def test_scheduled_notice_is_announced_once_by_jobs(client, admin, refs, session_factory):
    later = (utcnow() + timedelta(hours=3)).isoformat()
    n = client.post(f"{API}/notices", headers=admin, json={"title": "Scheduled notice", "body": "Coming soon",
                                                            "publish_now": False, "published_at": later}).json()
    assert n["state"] == "scheduled"
    with session_factory() as db:
        assert jobs.run_due(db)["notices"] == 0
        db.execute(update(Notice).where(Notice.id == n["id"]).values(published_at=utcnow() - timedelta(minutes=1)))
        db.commit()
        assert jobs.run_due(db)["notices"] > 0
        assert jobs.run_due(db)["notices"] == 0
    got = [x for x in _notes(session_factory, refs["student"]) if x.title == "Scheduled notice"]
    assert len(got) == 1


def test_teacher_cannot_edit_admin_notice(client, admin, teacher):
    n = client.post(f"{API}/notices", headers=admin, json={"title": "Admin's notice", "body": "For all"}).json()
    assert client.patch(f"{API}/notices/{n['id']}", headers=teacher, json={"title": "Hacked"}).status_code == 404
    assert client.delete(f"{API}/notices/{n['id']}", headers=teacher).status_code == 404
    assert client.delete(f"{API}/notices/{n['id']}", headers=admin).status_code == 204


def test_materials(client, teacher, student, refs, session_factory):
    files = {"file": ("Deadlock notes.pdf", b"%PDF-1.4 demo notes", "application/pdf")}
    r = client.post(f"{API}/materials", headers=teacher, files=files,
                    data={"offering_id": refs["offering"], "title": "Deadlock notes", "description": "Chapter 7"})
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["file_name"] == "Deadlock notes.pdf" and m["file_size"] == 19 and m["can_delete"]
    assert _notes(session_factory, refs["student"], "material")[-1].title.startswith("New material for CSE-301")

    listed = client.get(f"{API}/materials", headers=student).json()
    assert m["id"] in [x["id"] for x in listed] and not next(x for x in listed if x["id"] == m["id"])["can_delete"]
    dl = client.get(f"{API}/materials/{m['id']}/download", headers=student)
    assert dl.status_code == 200 and dl.content == b"%PDF-1.4 demo notes"
    assert "Deadlock" in dl.headers["content-disposition"]

    with session_factory() as db:
        outsider = db.scalar(select(User.email).where(
            User.id.not_in(select(Enrollment.student_id).where(Enrollment.offering_id == refs["offering"])),
            User.id.in_(select(Enrollment.student_id))).limit(1))
    assert client.get(f"{API}/materials/{m['id']}/download", headers=auth(client, outsider)).status_code == 404

    link = client.post(f"{API}/materials", headers=teacher, data={
        "offering_id": refs["offering"], "title": "Lecture video", "link": "https://example.com/video"})
    assert link.status_code == 201 and link.json()["link"].startswith("https://")
    assert client.get(f"{API}/materials/{link.json()['id']}/download", headers=student).status_code == 404

    bad = [
        ({"file": ("run.exe", b"MZ", "application/octet-stream")}, {"title": "Program"}),
        (None, {"title": "Nothing attached"}),
        (None, {"title": "Bad link", "link": "javascript:alert(1)"}),
        (None, {"title": "Hi", "link": "https://example.com"}),
    ]
    for f, data in bad:
        r = client.post(f"{API}/materials", headers=teacher, files=f, data={"offering_id": refs["offering"], **data})
        assert r.status_code == 400, (data, r.text)
    other = client.post(f"{API}/materials", headers=teacher,
                        data={"offering_id": refs["other_offering"], "title": "Not mine", "link": "https://x.org"})
    assert other.status_code == 404
    assert client.post(f"{API}/materials", headers=student,
                       data={"offering_id": refs["offering"], "title": "Mine", "link": "https://x.org"}).status_code == 403

    assert client.delete(f"{API}/materials/{m['id']}", headers=student).status_code == 403
    assert client.delete(f"{API}/materials/{m['id']}", headers=teacher).status_code == 204
    assert m["id"] not in [x["id"] for x in client.get(f"{API}/materials", headers=student).json()]


def test_preferences(client, student):
    p = client.get(f"{API}/me/preferences", headers=student).json()
    assert p["email_notifications"] is True and p["email_available"] is False and p["email"] == STUDENT
    r = client.put(f"{API}/me/preferences", headers=student, json={"email_notifications": False})
    assert r.json()["email_notifications"] is False
    client.put(f"{API}/me/preferences", headers=student, json={"email_notifications": True})


def test_email_console_backend(session_factory, refs, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "email_backend", "console")
    monkeypatch.setattr(email_svc, "BACKEND", tmp_path)
    with session_factory() as db:
        db.execute(update(User).where(User.id == refs["teacher"]).values(email_notifications=False))
        from app.services.notify import notify
        notify(db, [refs["student"], refs["teacher"]], "notice", "Email test notice", "Body", "/student/notices")
        notify(db, [refs["student"]], "question_review", "Not emailed kind", None, None)
        db.commit()
        sent = 0
        while batch := email_svc.send_pending(db):  # 100 per round
            sent += batch
            db.commit()
        assert sent >= 1
        teacher_row = db.scalar(select(Notification).where(Notification.user_id == refs["teacher"],
                                                           Notification.title == "Email test notice"))
        assert teacher_row.emailed_at is None
        assert db.scalar(select(func.count()).select_from(Notification).where(
            Notification.title == "Not emailed kind", Notification.emailed_at.is_not(None))) == 0
        db.execute(update(User).where(User.id == refs["teacher"]).values(email_notifications=True))
        db.commit()
    out = (tmp_path / "data" / "outbox.log").read_text(encoding="utf-8")
    assert "Subject: Email test notice" in out and f"To: {STUDENT}" in out
    assert "/student/notices" in out
