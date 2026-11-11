"""Helpers shared by API tests."""
PASSWORD = "Test@123"


def login(client, email, password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def auth(client, email: str) -> dict:
    """Authorization header for a seeded user."""
    r = login(client, email)
    assert r.status_code == 200, r.text
    return bearer(r.json()["access_token"])


ADMIN = "admin@siu.edu.bd"
TEACHER = "rahim@siu.edu.bd"
STUDENT = "student@siu.edu.bd"


def publish_campus(session_factory, exam_start):
    """Make the current semester run around today, then generate and publish a class routine and
    a mid-term exam routine starting on `exam_start` (as the chatbot tests do)."""
    from datetime import date, timedelta

    from fastapi.testclient import TestClient
    from sqlalchemy import select, update

    from app.db.session import get_db
    from app.main import app
    from app.models import Semester, User
    from app.services import routines as rsvc
    from app.services.academic import current_semester

    with session_factory() as db:
        db.execute(update(Semester).where(Semester.is_current.is_(True)).values(
            start_date=date.today() - timedelta(days=30), end_date=date.today() + timedelta(days=120)))
        db.commit()
        actor = db.scalar(select(User).where(User.email == ADMIN))
        [r] = rsvc.generate(db, current_semester(db), actor, alternatives=1, time_limit=6)
        rsvc.publish(db, r, actor)
        db.commit()

    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as c:
        h = auth(c, ADMIN)
        cfg = {"title": "Fall 2026 Mid-term", "exam_type": "mid", "start_date": exam_start.isoformat(),
               "end_date": (exam_start + timedelta(days=20)).isoformat(),
               "slot_times": [{"start": "10:00", "end": "12:00"}, {"start": "14:00", "end": "16:00"}],
               "min_gap_days": 1, "max_exams_per_day": 1, "allow_shared_rooms": True, "seat_strategy": "roll",
               "alternatives": 1, "time_limit": 5}
        res = c.post("/api/v1/admin/exam-routines/generate", headers=h, json=cfg)
        assert res.status_code == 200, res.text
        assert c.post(f"/api/v1/admin/exam-routines/{res.json()[0]['id']}/publish", headers=h).status_code == 200
    app.dependency_overrides.clear()
