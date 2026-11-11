"""Auth flow + role-based access, against a seeded SQLite database."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.core.security import create_token
from app.db.base import utcnow
from app.main import app
from app.models import RefreshToken, User
from helpers import PASSWORD, bearer, login

COOKIE = "siu_refresh"


# --- login -----------------------------------------------------------------

def test_login_returns_access_token_user_and_httponly_cookie(client):
    r = login(client, "student@siu.edu.bd")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token_type"] == "bearer" and body["access_token"]
    assert body["user"]["role"] == "student"
    assert body["user"]["student"] == {
        "student_no": "CSE52001", "roll_no": 1, "section": "A", "batch": "CSE-52", "department_code": "CSE",
        "department_name": "Computer Science and Engineering", "is_irregular": False,
    }
    set_cookie = r.headers["set-cookie"]
    assert f"{COOKIE}=" in set_cookie and "HttpOnly" in set_cookie and "Path=/api/v1/auth" in set_cookie
    assert "refresh" not in body  # refresh token never in the JSON body


def test_login_email_is_case_insensitive(client):
    assert login(client, "  Rahim@SIU.edu.bd ").status_code == 200


@pytest.mark.parametrize("email,password", [("student@siu.edu.bd", "wrong"), ("nobody@siu.edu.bd", PASSWORD)])
def test_login_failure_is_generic(client, email, password):
    r = login(client, email, password)
    assert r.status_code == 401
    assert r.json()["detail"] == "Email or password is incorrect."


def test_disabled_account_cannot_log_in(client, session_factory):
    with session_factory() as db:
        db.execute(update(User).where(User.email == "cse52040@student.siu.edu.bd").values(is_active=False))
        db.commit()
    r = login(client, "cse52040@student.siu.edu.bd")
    assert r.status_code == 403


def test_login_is_rate_limited(client):
    for _ in range(10):
        assert login(client, "admin@siu.edu.bd", "wrong").status_code == 401
    r = login(client, "admin@siu.edu.bd", "wrong")
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_validation_error_is_readable(client):
    r = client.post("/api/v1/auth/login", json={"email": "a@b.c"})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("password:")


# --- tokens ----------------------------------------------------------------

def test_me_requires_valid_access_token(client):
    token = login(client, "admin@siu.edu.bd").json()["access_token"]
    assert client.get("/api/v1/auth/me", headers=bearer(token)).json()["role"] == "admin"
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers=bearer("not-a-jwt")).status_code == 401


def test_refresh_token_cannot_be_used_as_access_token(client):
    refresh, _, _ = create_token(1, "refresh")
    assert client.get("/api/v1/auth/me", headers=bearer(refresh)).status_code == 401


def _rotate_once(client, email):
    first = login(client, email).cookies[COOKIE]
    r = client.post("/api/v1/auth/refresh")  # cookie jar sends `first`
    assert r.status_code == 200
    second = r.cookies[COOKIE]
    assert second != first
    return first, second, r.json()


def test_refresh_rotates(client):
    _, _, body = _rotate_once(client, "rahim@siu.edu.bd")
    assert body["user"]["role"] == "teacher" and body["access_token"]


def test_concurrent_tab_refresh_is_not_treated_as_theft(client):
    """Second tab replays the old cookie within the grace window: rejected, but the session survives."""
    first, second, _ = _rotate_once(client, "farhana@siu.edu.bd")
    with TestClient(app) as other_tab:
        assert other_tab.post("/api/v1/auth/refresh", headers={"Cookie": f"{COOKIE}={first}"}).status_code == 401
        assert other_tab.post("/api/v1/auth/refresh", headers={"Cookie": f"{COOKIE}={second}"}).status_code == 200


def test_late_refresh_token_reuse_revokes_every_session(client, session_factory):
    first, second, _ = _rotate_once(client, "mahmud@siu.edu.bd")
    # Pretend the first token was used a minute ago (outside the grace window).
    with session_factory() as db:
        db.execute(update(RefreshToken).where(RefreshToken.revoked_at.is_not(None))
                   .values(revoked_at=utcnow() - timedelta(minutes=1)))
        db.commit()
    with TestClient(app) as attacker:
        replay = attacker.post("/api/v1/auth/refresh", headers={"Cookie": f"{COOKIE}={first}"})
        assert replay.status_code == 401
        assert f'{COOKIE}=""' in replay.headers["set-cookie"]  # cookie cleared
        legit = attacker.post("/api/v1/auth/refresh", headers={"Cookie": f"{COOKIE}={second}"})
        assert legit.status_code == 401


def test_refresh_without_cookie_is_401(client):
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_revokes_refresh_token(client):
    token = login(client, "admin@siu.edu.bd").cookies[COOKIE]
    assert client.post("/api/v1/auth/logout").status_code == 204
    with TestClient(app) as other:
        assert other.post("/api/v1/auth/refresh", headers={"Cookie": f"{COOKIE}={token}"}).status_code == 401


# --- role-based access -----------------------------------------------------

@pytest.mark.parametrize("email,allowed", [
    ("admin@siu.edu.bd", "/api/v1/admin/dashboard"),
    ("rahim@siu.edu.bd", "/api/v1/teacher/dashboard"),
    ("student@siu.edu.bd", "/api/v1/student/dashboard"),
])
def test_each_role_reaches_only_its_own_panel(client, email, allowed):
    token = login(client, email).json()["access_token"]
    for path in ("/api/v1/admin/dashboard", "/api/v1/teacher/dashboard", "/api/v1/student/dashboard"):
        expected = 200 if path == allowed else 403
        assert client.get(path, headers=bearer(token)).status_code == expected, path


def test_admin_dashboard_counts(client):
    token = login(client, "admin@siu.edu.bd").json()["access_token"]
    d = client.get("/api/v1/admin/dashboard", headers=bearer(token)).json()
    assert d["semester"] == "Fall 2026"
    assert (d["students"], d["teachers"], d["courses"], d["lab_courses"], d["rooms"]) == (320, 12, 28, 9, 14)
    assert d["offerings"] == 56 and d["unassigned_offerings"] == 0
    assert d["questions_approved"] == 55 and d["questions_pending"] == 0
    assert len(d["notices"]) == 2


def test_teacher_dashboard_lists_assigned_courses(client):
    token = login(client, "rahim@siu.edu.bd").json()["access_token"]
    d = client.get("/api/v1/teacher/dashboard", headers=bearer(token)).json()
    sections = {(c["course_code"], c["section"]): c for c in d["courses"]}
    assert set(sections) == {
        ("CSE-201", "CSE-54 A"), ("CSE-201", "CSE-54 B"), ("CSE-301", "CSE-52 A"),
        ("CSE-301", "CSE-52 B"), ("CSE-302", "CSE-52 A"), ("CSE-302", "CSE-52 B"),
    }
    assert sections[("CSE-201", "CSE-54 A")]["students"] == 48  # 40 + 8 retake students
    assert sections[("CSE-302", "CSE-52 A")]["weekly_slots"] == 2  # one 2-slot lab
    assert d["total_weekly_slots"] == 16


def test_student_dashboard_courses_and_targeted_notices(client):
    token = login(client, "student@siu.edu.bd").json()["access_token"]
    d = client.get("/api/v1/student/dashboard", headers=bearer(token)).json()
    assert [c["course_code"] for c in d["courses"]] == [
        "CSE-301", "CSE-302", "CSE-303", "CSE-304", "CSE-305", "CSE-307", "MAT-301"]
    assert d["total_credits"] == 18.0
    assert d["courses"][0]["teacher"] == "Abdur Rahim"
    assert {n["title"] for n in d["notices"]} == {"Fall 2026 mid-term exam routine", "CSE-52: CT-2 on Operating Systems"}

    # An EEE student must not see the CSE-52 batch notice.
    eee = login(client, "eee30001@student.siu.edu.bd").json()["access_token"]
    titles = {n["title"] for n in client.get("/api/v1/student/dashboard", headers=bearer(eee)).json()["notices"]}
    assert titles == {"Fall 2026 mid-term exam routine"}


def test_retake_student_sees_retake_course(client):
    token = login(client, "cse52005@student.siu.edu.bd").json()["access_token"]
    d = client.get("/api/v1/student/dashboard", headers=bearer(token)).json()
    retake = [c for c in d["courses"] if c["enroll_type"] == "retake"]
    assert [(c["course_code"], c["section"]) for c in retake] == [("CSE-201", "CSE-54 A")]
