"""API: the chatbot answering from live data (no AI and with a fake streaming Claude),
follow-ups, sessions, feedback, privacy, rate limits, the knowledge base admin and insights."""
import json
from datetime import date, timedelta

import pytest
from sqlalchemy import select, update

from app.ai.client import AIRefused, StreamEnd, Usage, set_ai_client
from app.models import ChatLog, KnowledgeChunk, Semester, User
from app.services import chat as chat_svc
from helpers import ADMIN, STUDENT, TEACHER, auth

API = "/api/v1"
EXAM_START = date.today() + timedelta(days=3)


@pytest.fixture(scope="module", autouse=True)
def campus(session_factory):
    """A published class routine and exam routine around today, generated once."""
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app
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
        cfg = {"title": "Fall 2026 Mid-term", "exam_type": "mid", "start_date": EXAM_START.isoformat(),
               "end_date": (EXAM_START + timedelta(days=20)).isoformat(),
               "slot_times": [{"start": "10:00", "end": "12:00"}, {"start": "14:00", "end": "16:00"}],
               "min_gap_days": 1, "max_exams_per_day": 1, "allow_shared_rooms": True, "seat_strategy": "roll",
               "alternatives": 1, "time_limit": 5}
        res = c.post(f"{API}/admin/exam-routines/generate", headers=h, json=cfg)
        assert res.status_code == 200, res.text
        assert c.post(f"{API}/admin/exam-routines/{res.json()[0]['id']}/publish", headers=h).status_code == 200
    app.dependency_overrides.clear()
    chat_svc.reset_catalog()


@pytest.fixture(autouse=True)
def fresh_limits():
    chat_svc.limiter.reset()
    yield
    set_ai_client(None)


@pytest.fixture()
def student(client):
    return auth(client, STUDENT)


@pytest.fixture()
def teacher(client):
    return auth(client, TEACHER)


@pytest.fixture()
def admin(client):
    return auth(client, ADMIN)


def events(res) -> list[tuple[str, dict]]:
    out = []
    for block in res.text.strip().split("\n\n"):
        head, _, data = block.partition("\n")
        out.append((head.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def ask(client, headers, message, session_id=None):
    res = client.post(f"{API}/chat/messages", headers=headers,
                      json={"message": message, **({"session_id": session_id} if session_id else {})})
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("text/event-stream")
    ev = events(res)
    assert ev[0][0] == "start" and ev[-1][0] == "done", ev
    return ev[0][1], ev[-1][1]["message"], ev


# --- Without AI: answers come straight from the data -----------------------------------------------------------

def test_status_and_suggestions(client, student):
    s = client.get(f"{API}/chat/status", headers=student).json()
    assert s["ai"] is False and s["vector"]["enabled"] is False
    assert set(s["suggestions"]) == {"en", "bn", "banglish"} and s["messages_per_hour"] == 60


def test_student_classes_in_three_languages(client, student):
    start, msg, _ = ask(client, student, "What classes do I have tomorrow?")
    assert start["intents"] == ["class_schedule"] and start["lang"] == "en"
    assert msg["sender"] == "assistant" and not msg["by_ai"]
    assert any(x["kind"] == "page" and x["link"] == "/student/routine" for x in msg["sources"])
    tomorrow = date.today() + timedelta(days=1)
    if tomorrow.weekday() == 4:  # Friday: weekly off day
        assert "weekly off" in msg["content"]
    else:
        assert "CSE-3" in msg["content"] and "Room" in msg["content"]
    _, bn, _ = ask(client, student, "আগামীকাল আমার কী ক্লাস আছে?")
    assert bn["lang"] == "bn" and "আগামীকাল" in bn["content"]
    _, bl, _ = ask(client, student, "kalke amar class ache?")
    assert bl["lang"] == "banglish" and "kal (" in bl["content"]


def test_student_week_exam_and_seat(client, student):
    _, week, _ = ask(client, student, "class routine for this week")
    assert "Saturday:" in week["content"] and "CSE-301" in week["content"]
    _, exam, _ = ask(client, student, "When is my CSE-301 exam?")
    assert "CSE-301 Operating Systems" in exam["content"] and "Seat" in exam["content"]
    _, seat, _ = ask(client, student, "amar exam seat kothay?")
    assert seat["intent"] == "exam_seat" and "Seat" in seat["content"] and "Admit card AC" in seat["content"]


def test_follow_up_continues_the_topic(client, student):
    start, first, _ = ask(client, student, "classes on monday")
    sid = start["session_id"]
    start2, second, _ = ask(client, student, "and tuesday?", sid)
    assert start2["intents"] == ["class_schedule"] and start2["session_id"] == sid
    assert "Tue" in second["content"]
    start3, _, _ = ask(client, student, "CSE-303 exam kobe?", sid)
    start4, seat, _ = ask(client, student, "seat?", sid)
    assert start4["intents"] == ["exam_seat"]
    assert "CSE-303" in seat["content"]  # carried over from the previous question


def test_teacher_duties_rooms_and_role_limits(client, teacher):
    _, duty, _ = ask(client, teacher, "amar duty kobe?")
    assert "invigilator" in duty["content"]
    _, room, _ = ask(client, teacher, "room 401 free at 2pm tomorrow?")
    assert "401" in room["content"] and ("free" in room["content"] or "in use" in room["content"]
                                         or "day off" in room["content"])
    _, seat, _ = ask(client, teacher, "where is my exam seat?")
    assert "Seat numbers belong to students" in seat["content"]


def test_admin_lookups(client, admin):
    _, rooms, _ = ask(client, admin, "Which rooms are free on Thursday?")
    assert "by time slot" in rooms["content"] or "day off" in rooms["content"]
    _, duty, _ = ask(client, admin, "Rahim sir er duty kobe?")
    assert "Abdur Rahim er invigilation duty" in duty["content"]
    _, who, _ = ask(client, admin, "Farhana mam er email ki?")
    assert "farhana@siu.edu.bd" in who["content"] and "CSE-303" in who["content"]
    _, cls, _ = ask(client, admin, "classes tomorrow")
    assert "Name a course, teacher or room" in cls["content"]


def test_knowledge_answers_and_unknowns(client, student):
    _, rule, _ = ask(client, student, "What is the attendance rule?")
    assert "75%" in rule["content"] and any(s["kind"] == "doc" for s in rule["sources"])
    _, bn, _ = ask(client, student, "উপস্থিতি কম হলে কী হবে?")
    assert "৭৫%" in bn["content"] or "75%" in bn["content"]
    _, none, _ = ask(client, student, "Where can I park a helicopter?")
    assert "couldn't find" in none["content"] and none["sources"] == []


def test_social_messages(client, student):
    _, hi, _ = ask(client, student, "hi")
    assert hi["content"].startswith("Hello Nusrat!")
    _, help_, _ = ask(client, student, "ki korte paro?")
    assert help_["lang"] == "banglish" and "- " in help_["content"]


# --- Sessions, feedback, privacy, limits ------------------------------------------------------------------------

def test_sessions_feedback_and_privacy(client, student, teacher):
    start, msg, _ = ask(client, student, "latest notices")
    sid = start["session_id"]
    listed = client.get(f"{API}/chat/sessions", headers=student).json()
    assert listed[0]["id"] == sid and listed[0]["title"] == "latest notices"
    detail = client.get(f"{API}/chat/sessions/{sid}", headers=student).json()
    assert [m["sender"] for m in detail["messages"]] == ["user", "assistant"]
    assert client.patch(f"{API}/chat/sessions/{sid}", headers=student, json={"title": "Notices"}).json()["title"] == "Notices"
    up = client.post(f"{API}/chat/messages/{msg['id']}/feedback", headers=student, json={"value": 1}).json()
    assert up["feedback"] == 1
    # Someone else's conversation is invisible.
    assert client.get(f"{API}/chat/sessions/{sid}", headers=teacher).status_code == 404
    assert client.post(f"{API}/chat/messages", headers=teacher, json={"message": "hi", "session_id": sid}).status_code == 404
    assert client.post(f"{API}/chat/messages/{msg['id']}/feedback", headers=teacher, json={"value": -1}).status_code == 404
    # A user's question can't be rated, and feedback values are checked.
    assert client.post(f"{API}/chat/messages/{msg['id'] - 1}/feedback", headers=student, json={"value": 1}).status_code == 404
    assert client.post(f"{API}/chat/messages/{msg['id']}/feedback", headers=student, json={"value": 5}).status_code == 422
    assert client.delete(f"{API}/chat/sessions/{sid}", headers=student).status_code == 204
    assert client.get(f"{API}/chat/sessions/{sid}", headers=student).status_code == 404


def test_validation_and_rate_limit(client, student):
    assert client.post(f"{API}/chat/messages", headers=student, json={"message": "   "}).status_code == 422
    assert client.post(f"{API}/chat/messages", headers=student, json={"message": "x" * 1001}).status_code == 422
    assert client.post(f"{API}/chat/messages", json={"message": "hi"}).status_code == 401
    chat_svc.limiter.limit = 2
    try:
        assert client.post(f"{API}/chat/messages", headers=student, json={"message": "hi"}).status_code == 200
        assert client.post(f"{API}/chat/messages", headers=student, json={"message": "hi"}).status_code == 200
        r = client.post(f"{API}/chat/messages", headers=student, json={"message": "hi"})
        assert r.status_code == 429 and "chat limit" in r.json()["detail"]
    finally:
        chat_svc.limiter.limit = 60


# --- With a (fake) streaming Claude ---------------------------------------------------------------------------------

class FakeChatAI:
    model = "fake-claude"

    def __init__(self, mode="ok"):
        self.mode = mode
        self.calls = []

    def structured(self, **kw):
        raise AssertionError("not used by chat")

    def stream_text(self, *, system, messages, effort="low", max_tokens=2000):
        self.calls.append({"system": system, "messages": messages, "effort": effort})
        if self.mode == "down":
            from app.services.errors import ServiceError
            raise ServiceError("The AI service had an error. Try again shortly.", status_code=503)
        yield "Apnar "
        yield "kal 3ta class ache."
        if self.mode == "refuse":
            raise AIRefused()
        yield StreamEnd(Usage(321, 12, self.model), "end_turn")


def test_ai_answer_streams_and_is_grounded(client, student, session_factory):
    fake = FakeChatAI()
    set_ai_client(fake)
    start, msg, ev = ask(client, student, "kalke amar class ache?")
    deltas = [d["text"] for e, d in ev if e == "delta"]
    assert deltas == ["Apnar ", "kal 3ta class ache."]
    assert msg["content"] == "Apnar kal 3ta class ache." and msg["by_ai"] is True
    call = fake.calls[0]
    assert call["effort"] == "low" and "SIU Assistant" in call["system"]
    last = call["messages"][-1]["content"]
    assert "<context>" in last and "Reply language: Banglish" in last and last.endswith("kalke amar class ache?")
    assert "Nusrat" in last and "student" in last
    # Tokens and latency are logged with the answer.
    with session_factory() as db:
        row = db.get(ChatLog, msg["id"])
        assert (row.tokens_in, row.tokens_out) == (321, 12) and row.latency_ms is not None
    # The next question sends the earlier turn as history.
    ask(client, student, "and the day after?", start["session_id"])
    history = fake.calls[1]["messages"]
    assert [m["role"] for m in history] == ["user", "assistant", "user"]
    assert history[1]["content"] == "Apnar kal 3ta class ache."


def test_greetings_never_call_the_ai(client, student):
    fake = FakeChatAI()
    set_ai_client(fake)
    _, msg, _ = ask(client, student, "thanks!")
    assert fake.calls == [] and msg["by_ai"] is False


@pytest.mark.parametrize("mode", ["down", "refuse"])
def test_ai_failure_falls_back_to_the_data(client, student, mode):
    set_ai_client(FakeChatAI(mode))
    _, msg, ev = ask(client, student, "When is my CSE-301 exam?")
    replaced = [d["text"] for e, d in ev if e == "replace"]
    assert replaced and "CSE-301 Operating Systems" in replaced[0]
    assert msg["content"] == replaced[0] and msg["by_ai"] is False and "AI" in msg["content"]


# --- Knowledge base admin ----------------------------------------------------------------------------------------

def test_knowledge_base_crud_search_and_access(client, admin, student, session_factory):
    docs = client.get(f"{API}/admin/knowledge", headers=admin).json()
    assert len(docs) == 6 and all(d["chunks"] >= 1 for d in docs)
    assert client.get(f"{API}/admin/knowledge", headers=student).status_code == 403
    body = ("Library\n\nOpening hours\nThe central library is open from 9 am to 8 pm, Saturday to Thursday.\n\n"
            "Borrowing\nStudents may borrow up to three books for 14 days.")
    r = client.post(f"{API}/admin/knowledge", headers=admin,
                    json={"title": "Library guide", "category": "facilities", "body": body})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["chunks"] == 2 and doc["author"] and doc["category"] == "facilities"
    hits = client.get(f"{API}/admin/knowledge/search", headers=admin, params={"q": "library opening hours"}).json()
    assert hits["hits"][0]["title"] == "Library guide" and hits["hits"][0]["via"] == "keyword"
    _, ans, _ = ask(client, student, "When is the library open?")
    assert "9 am to 8 pm" in ans["content"]
    # Unpublished documents are not used.
    client.patch(f"{API}/admin/knowledge/{doc['id']}", headers=admin, json={"is_published": False})
    _, ans2, _ = ask(client, student, "library opening hours?")
    assert "9 am to 8 pm" not in ans2["content"]
    # Editing the body re-splits it.
    r = client.patch(f"{API}/admin/knowledge/{doc['id']}", headers=admin,
                     json={"body": "Library hours are 8 am to 10 pm every day during exams.", "is_published": True})
    assert r.json()["chunks"] == 1
    assert client.delete(f"{API}/admin/knowledge/{doc['id']}", headers=admin).status_code == 204
    with session_factory() as db:
        assert db.scalar(select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc["id"])) is None
    assert client.post(f"{API}/admin/knowledge", headers=admin,
                       json={"title": "x", "category": "nope", "body": "too short"}).status_code == 422
    assert client.post(f"{API}/admin/knowledge/reindex", headers=admin).status_code == 409  # vector search is off


def test_extract_text_from_uploads(client, admin):
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(0, 8, "Hostel rules\n\nVisitors must leave the hostel by 8 pm. Quiet hours start at 11 pm.")
    data = bytes(pdf.output())
    r = client.post(f"{API}/admin/knowledge/extract", headers=admin,
                    files={"file": ("hostel_rules.pdf", data, "application/pdf")})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["title"] == "Hostel Rules" and "Visitors must leave" in out["body"] and out["pages"] == 1
    r = client.post(f"{API}/admin/knowledge/extract", headers=admin,
                    files={"file": ("faq.md", "# FAQ\n\nAsk the office.".encode(), "text/markdown")})
    assert r.json()["body"].startswith("# FAQ")
    r = client.post(f"{API}/admin/knowledge/extract", headers=admin,
                    files={"file": ("photo.png", b"\x89PNG....", "image/png")})
    assert r.status_code == 415
    blank = FPDF()
    blank.add_page()
    r = client.post(f"{API}/admin/knowledge/extract", headers=admin,
                    files={"file": ("scan.pdf", bytes(blank.output()), "application/pdf")})
    assert r.status_code == 422 and "No text found" in r.json()["detail"]


def test_insights(client, admin, student):
    ask(client, student, "Where can I park a helicopter?")
    _, msg, _ = ask(client, student, "latest notices")
    client.post(f"{API}/chat/messages/{msg['id']}/feedback", headers=student, json={"value": -1})
    data = client.get(f"{API}/admin/chat-insights", headers=admin).json()
    assert data["questions"] >= 10 and data["users"] >= 2 and data["feedback_down"] >= 1
    assert any(r["key"] == "class_schedule" for r in data["by_intent"])
    assert {r["key"] for r in data["by_lang"]} >= {"en", "bn", "banglish"}
    assert any(r["key"] == "student" for r in data["by_role"])
    assert len(data["per_day"]) == 14 and data["per_day"][-1]["count"] >= 1
    assert any("helicopter" in q["question"] for q in data["unanswered"])
    assert any(q["question"] == "latest notices" for q in data["disliked"])
    assert 0 < data["answered_rate"] < 1
    assert client.get(f"{API}/admin/chat-insights", headers=student).status_code == 403


def test_stream_survives_the_request_session_closing(session_factory):
    """FastAPI closes the request's session before a streamed body is sent: the stream must not
    depend on objects loaded in it."""
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == STUDENT))
        turn = chat_svc.prepare(db, user, "When is my CSE-301 exam?", None)
        db.close()
        body = "".join(chat_svc.stream_answer(db, turn))
    assert "event: done" in body and "event: error" not in body and "CSE-301" in body
