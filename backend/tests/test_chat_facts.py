"""The chatbot's live-data lookups for many real questions, per role and language: each must reach
the expected intent and answer from data (not "not found"), in the asker's script."""
import re
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.ai.chatbot.facts import Ctx, gather
from app.ai.chatbot.intents import classify
from app.models import CalendarDayOff, User
from app.models.enums import ChatLang
from app.services import chat as chat_svc
from helpers import ADMIN, STUDENT, TEACHER, publish_campus

EXAM_START = date.today() + timedelta(days=4)
BANGLA = re.compile("[ঀ-৿]")


@pytest.fixture(scope="module", autouse=True)
def campus(session_factory):
    publish_campus(session_factory, EXAM_START)
    chat_svc.reset_catalog()
    yield
    chat_svc.reset_catalog()


def ask(db, email, text, now=None):
    user = db.scalar(select(User).where(User.email == email))
    now = now or datetime.combine(date.today(), time(9, 30))
    p = classify(text, today=now.date(), catalog=chat_svc.catalog(db))
    facts = gather(Ctx(db, user, p.lang, now), p.intents, p.entities, text)
    return p, facts


CASES = [
    # (who, question, expected first intent)
    (STUDENT, "What is my next class?", "next_class"),
    (STUDENT, "porer class kothay?", "next_class"),
    (STUDENT, "এই সপ্তাহে আমার ক্লাস", "class_schedule"),
    (STUDENT, "my classes this week", "class_schedule"),
    (STUDENT, "CSE-301 class kobe?", "class_schedule"),
    (STUDENT, "Who teaches CSE-301?", "course_teacher"),
    (STUDENT, "Database Systems ke poray?", "course_teacher"),
    (STUDENT, "Farhana mam er email?", "course_teacher"),
    (STUDENT, "When is my CSE-301 exam?", "exam_schedule"),
    (STUDENT, "আমার পরীক্ষা কবে?", "exam_schedule"),
    (STUDENT, "amar exam seat kothay?", "exam_seat"),
    (STUDENT, "admit card", "exam_seat"),
    (STUDENT, "latest notices", "notices"),
    (STUDENT, "Which rooms are free at 2pm?", "free_room"),
    (STUDENT, "lab khali ache?", "free_room"),
    (TEACHER, "What are my classes today?", "class_schedule"),
    (TEACHER, "amar duty kobe?", "invigilation"),
    (TEACHER, "আমার ডিউটি কবে?", "invigilation"),
    (TEACHER, "When are my courses' exams?", "exam_schedule"),
    (TEACHER, "my next class", "next_class"),
    (TEACHER, "ekhon kon room khali?", "free_room"),
    (ADMIN, "Rahim sir er duty kobe?", "invigilation"),
    (ADMIN, "Rahim sir er class kobe?", "class_schedule"),
    (ADMIN, "CSE-303 কে পড়ান?", "course_teacher"),
    (ADMIN, "exam routine ki publish hoise?", "exam_schedule"),
    (ADMIN, "Is HALL-A free on Thursday at 11?", "free_room"),
    (ADMIN, "Rahim sir er email?", "course_teacher"),
]


@pytest.mark.parametrize("who, text, intent", CASES)
def test_answers_from_data(session_factory, who, text, intent):
    with session_factory() as db:
        p, facts = ask(db, who, text)
    assert p.intents[0] == intent, (text, p.intents, p.scores)
    assert facts and all(f.found for f in facts), [f.text() for f in facts]
    body = "\n".join(f.text() for f in facts)
    assert body.strip()
    if p.lang == ChatLang.BANGLISH:
        assert not BANGLA.search(body), body
    if p.lang == ChatLang.BN:
        assert BANGLA.search(body), body


def test_course_info_bundles_teacher_classes_and_exam(session_factory):
    with session_factory() as db:
        p, facts = ask(db, STUDENT, "CSE-301?")
    assert p.intents == ["course_info"]
    intents = [f.intent for f in facts]
    assert intents[:2] == ["course_teacher", "class_schedule"] and "exam_schedule" in intents


def test_admin_must_name_a_course(session_factory):
    with session_factory() as db:
        _, facts = ask(db, ADMIN, "What is the next class?")
    assert not facts[0].lines and facts[0].empty


def test_holiday_and_off_day(session_factory):
    with session_factory() as db:
        friday = date.today() + timedelta(days=(4 - date.today().weekday()) % 7 or 7)
        _, facts = ask(db, STUDENT, f"classes on {friday:%d %b}")
        assert not facts[0].lines and "off" in facts[0].empty.lower()
        holiday = friday + timedelta(days=1)
        db.add(CalendarDayOff(day=holiday, title="Demo holiday"))
        db.commit()
        _, facts = ask(db, STUDENT, f"classes on {holiday:%d %b}")
        assert "Demo holiday" in facts[0].text()


def test_unknown_course_and_teacher(session_factory):
    with session_factory() as db:
        _, facts = ask(db, STUDENT, "Who teaches the course?")
    assert facts[0].found is False
