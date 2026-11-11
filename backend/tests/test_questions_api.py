"""API: question bank (search, create, review, duplicates, bookmarks), AI generation and
extraction (with a fake Claude client), paper builder (Set A / Set B, swap, PDFs), practice quizzes
and weak topics."""
import re

import pytest
from sqlalchemy import func, select

from app.ai.client import Usage, limiter, set_ai_client
from app.ai.prompts import DraftQuestion, DraftSet, Explanation, ExplanationSet
from app.models import AuditLog, Notification, Question, User
from helpers import ADMIN, STUDENT, TEACHER, auth

API = "/api/v1"


class FakeAI:
    """Stands in for Claude: returns well-formed structured output, plus one broken MCQ."""
    model = "fake-claude"

    def __init__(self):
        self.calls: list[dict] = []

    def structured(self, *, system, content, output, effort="medium", max_tokens=16000):
        self.calls.append({"system": system, "content": content, "output": output, "effort": effort})
        text = content if isinstance(content, str) else " ".join(c.get("text", "") for c in content if c["type"] == "text")
        if output is ExplanationSet:
            ids = [int(i) for i in re.findall(r"Question id (\d+)", text)]
            return ExplanationSet(explanations=[Explanation(question_id=i, explanation=f"AI explains {i}.") for i in ids]), Usage(10, 20, self.model)
        n = int(m.group(1)) if (m := re.search(r"How many: (\d+)", text)) else 3
        qtype = "mcq" if "MCQ" in text or "Extract" in text else "short"
        qs = [DraftQuestion(q_type=qtype, body=f"Fake question {i} about the topic, number {len(self.calls)}-{i}?",
                            options=[f"Option {c}" for c in "ABCD"] if qtype == "mcq" else [],
                            answer="Option B" if qtype == "mcq" else "Model answer", solution="Because B.",
                            difficulty="medium", marks=1 if qtype == "mcq" else 4, chapter="Deadlock",
                            topics=["Deadlock"]) for i in range(n)]
        if qtype == "mcq":  # a broken one: answer isn't an option
            qs.append(DraftQuestion(q_type="mcq", body="Broken MCQ with a missing answer?", options=["W", "X", "Y", "Z"],
                                    answer="Q", solution="", difficulty="easy", marks=1, chapter="Deadlock", topics=[]))
        return DraftSet(questions=qs), Usage(100, 200, self.model)


@pytest.fixture()
def fake_ai():
    fake = FakeAI()
    set_ai_client(fake)
    limiter.reset()
    yield fake
    set_ai_client(None)


@pytest.fixture()
def admin(client):
    return auth(client, ADMIN)


@pytest.fixture()
def teacher(client):
    return auth(client, TEACHER)


@pytest.fixture()
def student(client):
    return auth(client, STUDENT)


def course_id(client, h, code):
    return next(c["id"] for c in client.get(f"{API}/questions/courses", headers=h).json() if c["code"] == code)


# --- Bank ------------------------------------------------------------------------------------------

def test_student_search_filters_and_facets(client, student):
    courses = client.get(f"{API}/questions/courses", headers=student).json()
    assert {c["code"] for c in courses} >= {"CSE-301", "CSE-303", "CSE-305"}  # enrolled courses only
    os_id = next(c["id"] for c in courses if c["code"] == "CSE-301")
    assert next(c for c in courses if c["code"] == "CSE-301")["mcq"] >= 10
    page = client.get(f"{API}/questions", params={"course_id": os_id, "q": "deadlock"}, headers=student).json()
    assert page["total"] >= 3 and all("deadlock" in (q["body"] + (q["chapter"] or "")).lower() for q in page["items"])
    by_topic = client.get(f"{API}/questions", params={"course_id": os_id, "topic": "CPU Scheduling"}, headers=student).json()
    assert by_topic["total"] >= 4 and all("CPU Scheduling" in q["topics"] for q in by_topic["items"])
    f = client.get(f"{API}/questions/facets", params={"course_id": os_id}, headers=student).json()
    assert 2024 in f["years"] and any(t["name"] == "Deadlock" for t in f["topics"]) and f["counts"]["mcq"] >= 10


def test_teacher_question_lifecycle(client, admin, teacher, student, session_factory):
    os_id = course_id(client, teacher, "CSE-301")
    bad = {"course_id": os_id, "exam_type": "mid", "exam_year": 2025, "q_type": "mcq",
           "body": "Which page replacement policy is optimal?", "options": ["FIFO", "LRU", "OPT", "Clock"],
           "answer": "Random", "difficulty": "easy", "marks": 1, "topics": ["Page Replacement"]}
    r = client.post(f"{API}/questions", headers=teacher, json=bad)
    assert r.status_code == 422 and "one of its options" in r.text
    r = client.post(f"{API}/questions", headers=teacher, json={**bad, "answer": "opt"})
    assert r.status_code == 201, r.text
    q = r.json()
    assert q["status"] == "pending" and q["answer"] == "OPT" and q["topics"] == ["Page Replacement"]
    dup = client.post(f"{API}/questions", headers=teacher, json={**bad, "answer": "OPT", "body": "which PAGE replacement policy is optimal"})
    assert dup.status_code == 409 and f"#{q['id']}" in dup.json()["detail"]
    # Students don't see pending questions; the teacher can still edit it.
    assert client.get(f"{API}/questions/{q['id']}", headers=student).status_code == 404
    edited = client.patch(f"{API}/questions/{q['id']}", headers=teacher, json={"difficulty": "medium"}).json()
    assert edited["difficulty"] == "medium"
    # Admin approves: the teacher is notified, students see it, the teacher can no longer edit it.
    ok = client.post(f"{API}/questions/{q['id']}/review", headers=admin, json={"status": "approved"}).json()
    assert ok["status"] == "approved"
    assert client.get(f"{API}/questions/{q['id']}", headers=student).status_code == 200
    assert client.patch(f"{API}/questions/{q['id']}", headers=teacher, json={"marks": 2}).status_code == 403
    with session_factory() as db:
        rahim = db.scalar(select(User.id).where(User.email == TEACHER))
        assert db.scalar(select(func.count()).select_from(Notification).where(
            Notification.user_id == rahim, Notification.kind == "question_review")) >= 1


def test_teacher_limited_to_own_department(client, teacher):
    eee = client.get(f"{API}/questions", params={"q": "x"}, headers=teacher)  # search works for everyone
    assert eee.status_code == 200
    r = client.post(f"{API}/questions", headers=teacher, json={
        "course_id": 9999, "exam_type": "mid", "q_type": "short", "body": "Explain a thing in detail."})
    assert r.status_code == 404
    # EEE-201 belongs to EEE; Rahim (CSE) teaches no EEE course.
    from_admin = auth(client, ADMIN)
    eee_id = course_id(client, from_admin, "EEE-201")
    r = client.post(f"{API}/questions", headers=teacher, json={
        "course_id": eee_id, "exam_type": "mid", "q_type": "short", "body": "Explain a transistor amplifier."})
    assert r.status_code == 403


def test_bookmarks(client, student):
    page = client.get(f"{API}/questions", params={"q_type": "long"}, headers=student).json()
    qid = page["items"][0]["id"]
    assert client.post(f"{API}/questions/{qid}/bookmark", headers=student).json() == {"bookmarked": True}
    marked = client.get(f"{API}/questions", params={"bookmarked": True}, headers=student).json()
    assert [q["id"] for q in marked["items"]] == [qid] and marked["items"][0]["bookmarked"]
    assert client.post(f"{API}/questions/{qid}/bookmark", headers=student).json() == {"bookmarked": False}


# --- AI ----------------------------------------------------------------------------------------------

def test_ai_disabled_without_key(client, teacher, monkeypatch):
    from app.core.config import get_settings
    set_ai_client(None)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "your_key_here")
    assert client.get(f"{API}/ai/status", headers=teacher).json()["enabled"] is False
    r = client.post(f"{API}/questions/ai/generate", headers=teacher, json={
        "course_id": course_id(client, teacher, "CSE-301"), "topic": "Deadlock", "q_type": "mcq", "count": 3})
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_ai_generate_then_save(client, teacher, admin, fake_ai, session_factory):
    os_id = course_id(client, teacher, "CSE-301")
    r = client.post(f"{API}/questions/ai/generate", headers=teacher, json={
        "course_id": os_id, "topic": "Deadlock", "q_type": "mcq", "difficulty": "medium", "count": 3,
        "notes": "Focus on the Banker's algorithm"})
    assert r.status_code == 200, r.text
    out = r.json()
    good = [d for d in out["drafts"] if not d["problems"]]
    broken = [d for d in out["drafts"] if d["problems"]]
    assert len(good) == 3 and len(broken) == 1 and "one of its options" in broken[0]["problems"][0]
    sent = fake_ai.calls[-1]["content"]
    assert "CSE-301 Operating Systems" in sent and "Banker's algorithm" in sent and "Deadlock" in sent  # bank examples
    saved = client.post(f"{API}/questions/drafts", headers=teacher, json={
        "course_id": os_id, "exam_type": "practice", "source": "ai",
        "questions": [{k: d[k] for k in ("q_type", "body", "options", "answer", "solution", "marks", "difficulty",
                                         "chapter", "topics")} for d in good]}).json()
    assert saved["saved"] == 3 and saved["skipped_duplicates"] == 0
    again = client.post(f"{API}/questions/ai/generate", headers=teacher, json={
        "course_id": os_id, "topic": "Deadlock", "q_type": "mcq", "count": 3})
    assert again.status_code == 200
    pending = client.get(f"{API}/questions", params={"status": "pending", "source": "ai"}, headers=admin).json()
    assert pending["total"] >= 3
    n = client.post(f"{API}/questions/review", headers=admin,
                    json={"ids": saved["ids"], "status": "rejected", "note": "Too easy"}).json()
    assert n == {"updated": 3}
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "ai_generate")) >= 2


def test_ai_extract_from_text_and_pdf(client, teacher, fake_ai):
    os_id = course_id(client, teacher, "CSE-301")
    r = client.post(f"{API}/questions/ai/extract", headers=teacher,
                    data={"course_id": str(os_id), "text": "1. (a) Define deadlock. [2]\n(b) Explain Banker's algorithm. [5]"})
    assert r.status_code == 200 and r.json()["drafts"]
    r = client.post(f"{API}/questions/ai/extract", headers=teacher, data={"course_id": str(os_id)},
                    files={"file": ("paper.pdf", b"%PDF-1.4 fake paper", "application/pdf")})
    assert r.status_code == 200
    doc = fake_ai.calls[-1]["content"][0]
    assert doc["type"] == "document" and doc["source"]["media_type"] == "application/pdf"
    bad = client.post(f"{API}/questions/ai/extract", headers=teacher, data={"course_id": str(os_id)},
                      files={"file": ("x.pdf", b"not a pdf", "application/pdf")})
    assert bad.status_code == 422


def test_ai_rate_limit(client, teacher, fake_ai):
    os_id = course_id(client, teacher, "CSE-301")
    limit = limiter.limit
    limiter.limit = 1
    try:
        body = {"course_id": os_id, "topic": "Paging", "q_type": "short", "count": 1}
        assert client.post(f"{API}/questions/ai/generate", headers=teacher, json=body).status_code == 200
        r = client.post(f"{API}/questions/ai/generate", headers=teacher, json=body)
        assert r.status_code == 429 and "allowance" in r.json()["detail"]
    finally:
        limiter.limit = limit


# --- Paper builder --------------------------------------------------------------------------------------

PAPER = {"title": "CSE-301 Mid-term 2026", "duration_min": 90, "easy": 30, "medium": 50, "hard": 20, "sets": 2,
         "avoid_recent": True,
         "sections": [{"q_type": "mcq", "count": 5, "marks_each": 1}, {"q_type": "short", "count": 2, "marks_each": 4},
                      {"q_type": "long", "count": 2, "marks_each": 10}]}


def test_build_two_disjoint_sets_swap_and_pdfs(client, teacher, student):
    os_id = course_id(client, teacher, "CSE-301")
    r = client.post(f"{API}/teacher/papers", headers=teacher, json={**PAPER, "course_id": os_id,
                                                                    "topics": ["Deadlock"]})
    assert r.status_code == 201, r.text
    a, b = r.json()
    assert (a["set_label"], b["set_label"]) == ("A", "B") and a["sibling_id"] == b["id"]
    ids_a = {i["question"]["id"] for i in a["items"]}
    ids_b = {i["question"]["id"] for i in b["items"]}
    assert len(ids_a) == len(ids_b) == 9 and not ids_a & ids_b
    for p in (a, b):
        assert p["total_marks"] == 33 and [i["question"]["q_type"] for i in p["items"]] == ["mcq"] * 5 + ["short"] * 2 + ["long"] * 2
        assert "Deadlock" in p["topics"] and len(p["topics"]) >= 5
    # Swap a long question: the replacement is new to both sets.
    old = next(i["question"]["id"] for i in a["items"] if i["question"]["q_type"] == "long")
    cands = client.get(f"{API}/teacher/papers/{a['id']}/candidates", params={"question_id": old}, headers=teacher).json()
    assert cands and not {c["id"] for c in cands} & (ids_a | ids_b)
    swapped = client.post(f"{API}/teacher/papers/{a['id']}/swap", headers=teacher, json={"question_id": old}).json()
    new_ids = {i["question"]["id"] for i in swapped["items"]}
    assert old not in new_ids and len(new_ids) == 9 and not new_ids & ids_b
    for path in ("paper.pdf", "answer-key.pdf"):
        pdf = client.get(f"{API}/teacher/papers/{a['id']}/{path}", headers=teacher)
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    listed = client.get(f"{API}/teacher/papers", headers=teacher).json()
    assert {p["id"] for p in listed} >= {a["id"], b["id"]}
    assert client.get(f"{API}/teacher/papers", headers=student).status_code == 403
    other = auth(client, "farhana@siu.edu.bd")
    assert client.get(f"{API}/teacher/papers/{a['id']}", headers=other).status_code == 404
    # The same questions were just used: with avoid_recent the bank runs short and says why.
    r = client.post(f"{API}/teacher/papers", headers=teacher, json={**PAPER, "course_id": os_id})
    assert r.status_code == 422 and "long questions" in r.json()["detail"] and "recently used" in r.json()["detail"]
    one = client.post(f"{API}/teacher/papers", headers=teacher, json={**PAPER, "course_id": os_id, "sets": 1,
                                                                      "avoid_recent": False})
    assert one.status_code == 201 and len(one.json()) == 1 and one.json()[0]["title"].endswith("(2)")


def test_paper_validation(client, teacher):
    os_id = course_id(client, teacher, "CSE-301")
    r = client.post(f"{API}/teacher/papers", headers=teacher, json={**PAPER, "course_id": os_id, "easy": 50})
    assert r.status_code == 422


# --- Quiz and weak topics --------------------------------------------------------------------------------

def test_quiz_from_bank_without_ai(client, student, session_factory):
    set_ai_client(None)
    os_id = course_id(client, student, "CSE-301")
    r = client.post(f"{API}/student/quiz", headers=student, json={"course_id": os_id, "count": 8, "use_ai": False})
    assert r.status_code == 201, r.text
    quiz = r.json()
    assert quiz["total"] == 8 and quiz["results"] == [] and quiz["ai_added"] == 0
    assert all(len(q["options"]) == 4 and "answer" not in q for q in quiz["questions"])
    with session_factory() as db:
        answers = {q.id: q.answer for q in db.scalars(select(Question).where(
            Question.id.in_([q["id"] for q in quiz["questions"]]))).all()}
    # Half right, half wrong.
    picks = [{"question_id": q["id"], "chosen": answers[q["id"]] if i % 2 == 0 else
              next(o for o in q["options"] if o != answers[q["id"]])} for i, q in enumerate(quiz["questions"])]
    done = client.post(f"{API}/student/quiz/{quiz['id']}/submit", headers=student, json={"answers": picks}).json()
    assert done["score"] == 4 and done["finished_at"] and len(done["results"]) == 8
    wrong = [x for x in done["results"] if not x["is_correct"]]
    assert all(x["explanation"] for x in wrong) and done["explained_by_ai"] is False
    again = client.post(f"{API}/student/quiz/{quiz['id']}/submit", headers=student, json={"answers": picks})
    assert again.status_code == 409
    weak = client.get(f"{API}/student/weak-topics", headers=student).json()
    assert weak["quizzes"] >= 1 and weak["answered"] >= 8 and weak["topics"]
    assert all(t["course_code"] == "CSE-301" for t in weak["topics"])
    hist = client.get(f"{API}/student/quiz", headers=student).json()
    assert hist[0]["id"] == quiz["id"] and hist[0]["score"] == 4


def test_quiz_ai_fills_gaps_and_explains(client, student, fake_ai):
    net = course_id(client, student, "CSE-305")
    r = client.post(f"{API}/student/quiz", headers=student, json={"course_id": net, "count": 12})
    assert r.status_code == 201, r.text
    quiz = r.json()
    assert quiz["total"] == 12 and quiz["ai_added"] == 4  # 8 approved MCQs in the bank + 4 written by the AI
    assert sum(q["unreviewed"] for q in quiz["questions"]) == 4
    done = client.post(f"{API}/student/quiz/{quiz['id']}/submit", headers=student,
                       json={"answers": [{"question_id": q["id"], "chosen": None} for q in quiz["questions"]]}).json()
    assert done["score"] == 0 and done["explained_by_ai"] is True
    assert all(x["explanation"].startswith("AI explains") for x in done["results"])
    assert fake_ai.calls[-1]["effort"] == "low"


def test_quiz_access_rules(client, student, teacher):
    other = auth(client, "cse54001@student.siu.edu.bd")
    eee = course_id(client, auth(client, ADMIN), "EEE-301")
    assert client.post(f"{API}/student/quiz", headers=student, json={"course_id": eee, "count": 5}).status_code == 404
    os_id = course_id(client, student, "CSE-301")
    quiz = client.post(f"{API}/student/quiz", headers=student, json={"course_id": os_id, "count": 3, "use_ai": False}).json()
    assert client.get(f"{API}/student/quiz/{quiz['id']}", headers=other).status_code == 404
    assert client.post(f"{API}/student/quiz", headers=teacher, json={"course_id": os_id}).status_code == 403
