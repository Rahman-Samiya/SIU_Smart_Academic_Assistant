"""Unit tests: language detection, intent classification and entity extraction in English,
Bangla and Banglish; knowledge-base chunking; the no-AI phrasebook."""
import re
from datetime import date, time

import pytest

from app.ai.chatbot.intents import Catalog, Entities, classify
from app.ai.chatbot.lang import detect_language, normalise, tokens
from app.ai.chatbot.phrases import EXAMPLES, GREETING, HELP_INTRO, P, THANKS, THINGS, fmt_date, fmt_time
from app.ai.chatbot.retrieval import chunk_text, search_terms
from app.models.enums import ChatLang
from app.seed import data

TODAY = date(2026, 11, 7)  # a Saturday
CATALOG = Catalog(
    courses={c[0]: c[1] for batch in data.CURRICULUM.values() for c in batch},
    teachers={i: [t[1], t[2], *t[5]] for i, t in enumerate(data.TEACHERS, 1)},  # 1 = Abdur Rahim, 2 = Farhana
    rooms=[r[0] for r in data.ROOMS],
)


def parse(text: str):
    return classify(text, today=TODAY, catalog=CATALOG)


# --- Language ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, lang", [
    ("When is my exam?", ChatLang.EN),
    ("Is there a free room now?", ChatLang.EN),
    ("Who teaches CSE-301?", ChatLang.EN),
    ("আমার পরীক্ষা কবে?", ChatLang.BN),
    ("CSE-301 পরীক্ষা কবে?", ChatLang.BN),  # Bangla with a Latin course code is still Bangla
    ("আজ আমার কয়টা ক্লাস?", ChatLang.BN),
    ("amar exam kobe?", ChatLang.BANGLISH),
    ("ajke class ache?", ChatLang.BANGLISH),
    ("CSE-301 er teacher ke?", ChatLang.BANGLISH),  # only weak Banglish words, but half the message
    ("kon room khali ekhon", ChatLang.BANGLISH),
    ("hi", ChatLang.EN),
])
def test_language_detection(text, lang):
    assert detect_language(text) == lang


def test_normalise_handles_bangla_digits_and_nukta_forms():
    assert normalise("১২ নভেম্বর") == "12 নভেম্বর"
    # য় typed as one code point (U+09DF) or as য + nukta compares equal after NFC.
    assert normalise("য়") == normalise("য়")
    assert tokens(normalise("আমার পরীক্ষা কবে।")) == ["আমার", "পরীক্ষা", "কবে"]


# --- Intents ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, intent", [
    # attendance: the user's own numbers vs the rule
    ("amar attendance koto?", "attendance"),
    ("আমার উপস্থিতি কত?", "attendance"),
    ("What is my attendance in CSE-301?", "attendance"),
    ("হাজিরা কত পার্সেন্ট?", "attendance"),
    ("What is the attendance rule?", "knowledge"),
    ("উপস্থিতির নিয়ম কী?", "knowledge"),
    ("attendance er niyom ki?", "knowledge"),
    ("what happens if my attendance is below 75%?", "knowledge"),
    # classes
    ("What classes do I have tomorrow?", "class_schedule"),
    ("ajke amar class ache?", "class_schedule"),
    ("আগামীকাল আমার কী ক্লাস আছে?", "class_schedule"),
    ("class routine for this week", "class_schedule"),
    ("Rahim sir er class kobe?", "class_schedule"),  # an honorific names a teacher, it doesn't ask who teaches
    ("my next class", "next_class"),
    ("porer class kothay", "next_class"),
    ("পরের ক্লাস কোথায়?", "next_class"),
    # exams and seats
    ("When is my CSE-301 exam?", "exam_schedule"),
    ("CSE-301 exam kobe?", "exam_schedule"),
    ("পরীক্ষা কবে শুরু?", "exam_schedule"),
    ("Where is my exam seat?", "exam_seat"),
    ("amar seat kothay?", "exam_seat"),
    ("আমার পরীক্ষার সিট কোথায়?", "exam_seat"),
    ("kalke kon room e porikkha?", "exam_seat"),
    ("admit card", "exam_seat"),
    # duties
    ("Do I have invigilation duty tomorrow?", "invigilation"),
    ("amar duty kobe", "invigilation"),
    ("আমার ডিউটি কবে?", "invigilation"),
    # rooms
    ("Is there a free room now?", "free_room"),
    ("kon room khali bikal 3 tay", "free_room"),
    ("বৃহস্পতিবার কোন রুম খালি?", "free_room"),
    ("room 401 free at 2pm?", "free_room"),
    ("hall a khali ache ekhon?", "free_room"),
    # teachers and courses
    ("Who teaches Operating Systems?", "course_teacher"),
    ("linear algebra teacher ke?", "course_teacher"),
    ("Farhana mam er email ki?", "course_teacher"),
    ("CSE-303 কে পড়ান?", "course_teacher"),
    ("CSE-303?", "course_info"),
    # notices, quiz, knowledge
    ("latest notices", "notices"),
    ("নতুন নোটিশ আছে?", "notices"),
    ("my weak topics", "weak_topics"),
    ("What is the attendance rule?", "knowledge"),
    ("ami ki class miss korle problem hobe?", "knowledge"),  # a rule question, though it says "class"
    ("পরীক্ষার ফি কত?", "knowledge"),  # fees: the knowledge base, not the exam routine
    ("How do I apply for a transcript?", "knowledge"),
    ("পরীক্ষায় অসুস্থ হলে কী করব?", "knowledge"),  # হলে means "if" here, not "hall"
    # social
    ("hi", "greeting"),
    ("আসসালামু আলাইকুম", "greeting"),
    ("thanks!", "thanks"),
    ("ধন্যবাদ", "thanks"),
    ("what can you do?", "help"),
])
def test_intents(text, intent):
    p = parse(text)
    assert p.intent == intent, (text, p.intents, p.scores)


def test_greeting_inside_a_real_question_is_ignored():
    assert parse("hi, when is my CSE-301 exam?").intent == "exam_schedule"
    assert parse("hello! what is the attendance rule for labs?").intent == "knowledge"


def test_two_intents_in_one_question():
    p = parse("kalke amar class ar exam ache?")
    assert set(p.intents) == {"class_schedule", "exam_schedule"} and p.entities.day == date(2026, 11, 8)


def test_seat_question_does_not_also_list_the_schedule():
    assert parse("CSE-305 exam seat kothay").intents == ["exam_seat"]


def test_follow_up_with_only_details():
    p = parse("and tomorrow?")
    assert p.follow_up and p.intents == [] and p.entities.day == date(2026, 11, 8)
    p = parse("কালকে?")
    assert p.follow_up and p.entities.day == date(2026, 11, 8)
    # Follow-up details merge over the previous question's.
    prev = Entities(courses=["CSE-301"], day=date(2026, 11, 9))
    merged = parse("tuesday?").entities.merged_over(prev)
    assert merged.courses == ["CSE-301"] and merged.day == date(2026, 11, 10)
    assert Entities.from_dict(merged.as_dict()) == merged


# --- Entities ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, day", [
    ("classes today", date(2026, 11, 7)),
    ("ajke", date(2026, 11, 7)),
    ("আজকের ক্লাস", date(2026, 11, 7)),
    ("tomorrow", date(2026, 11, 8)),
    ("kalke class", date(2026, 11, 8)),
    ("আগামীকাল", date(2026, 11, 8)),
    ("day after tomorrow", date(2026, 11, 9)),
    ("porshu", date(2026, 11, 9)),
    ("monday", date(2026, 11, 9)),
    ("sombar er class", date(2026, 11, 9)),
    ("বৃহস্পতিবার", date(2026, 11, 12)),
    ("saturday", date(2026, 11, 7)),  # today is Saturday
    ("next saturday", date(2026, 11, 14)),
    ("12 Nov", date(2026, 11, 12)),
    ("Nov 12th", date(2026, 11, 12)),
    ("১২ নভেম্বর", date(2026, 11, 12)),
    ("2026-12-01", date(2026, 12, 1)),
    ("12/11", date(2026, 11, 12)),
    ("5 jan", date(2027, 1, 5)),  # January asked in November means next January
])
def test_days(text, day):
    assert parse(text).entities.day == day


@pytest.mark.parametrize("text, at", [
    ("free room at 10:30", time(10, 30)),
    ("room khali 2pm?", time(14, 0)),
    ("at 2", time(14, 0)),  # campus hours: "2" means 2 pm
    ("10ta", time(10, 0)),
    ("bikal 3 tay", time(15, 0)),
    ("বিকাল ৩টায়", time(15, 0)),
    ("সকাল ১০টা", time(10, 0)),
    ("11.30 am", time(11, 30)),
    ("CSE-301 exam", None),  # a course number is not a time
    ("12/11 e class", None),  # nor is a date
])
def test_times(text, at):
    assert parse(text).entities.at == at


def test_now_week_exam_type_and_lab():
    e = parse("ekhon kon lab khali?").entities
    assert e.now and e.lab
    assert parse("this week's routine").entities.week
    assert parse("mid exam kobe").entities.exam_type == "mid"
    assert parse("ফাইনাল পরীক্ষা").entities.exam_type == "final"
    assert parse("CT kobe?").entities.exam_type == "ct"


def test_courses_by_code_title_and_shorthand():
    assert parse("cse 301 exam").entities.courses == ["CSE-301"]
    assert parse("CSE301 class").entities.courses == ["CSE-301"]
    assert parse("Who teaches operating system?").entities.courses == ["CSE-301"]  # singular is fine
    assert parse("operating systems lab kobe").entities.courses == ["CSE-302"]  # the lab, not the theory
    assert parse("DBMS final").entities.courses == ["CSE-303"]
    assert parse("OS er class").entities.courses == ["CSE-301"]
    assert parse("os er class").entities.courses == []  # two-letter shorthand only in capitals
    assert parse("digital logic er teacher").entities.courses == ["CSE-203"]
    assert parse("XYZ-999 exam").entities.courses == []  # unknown codes are dropped


def test_teachers_and_rooms():
    assert parse("Farhana mam er class").entities.teachers == [2]
    assert parse("রহিম স্যারের ক্লাস কবে?").entities.teachers == [1]
    assert parse("Abdur Rahim's duties").entities.teachers == [1]
    assert parse("hasan sir").entities.teachers == []  # two teachers are called Hasan: ambiguous
    assert parse("room 401 free?").entities.rooms == ["401"]
    assert parse("HALL-A te ki class").entities.rooms == ["HALL-A"]
    assert parse("cse lab 1 khali?").entities.rooms == ["CSE-LAB-1"]


def test_classifier_without_catalog_still_reads_codes():
    p = classify("CSE-301 exam kobe?", today=TODAY)
    assert p.intent == "exam_schedule" and p.entities.courses == ["CSE-301"]


# --- Retrieval helpers ----------------------------------------------------------------------------------------------

def test_chunking_keeps_headings_and_faq_pairs():
    body = ("Exam rules\n\nBefore the exam\nArrive early. Bring your admit card.\n\nIn the hall\nNo phones.\n\n"
            "Can I bring a calculator?\nOnly if the course allows one.")
    chunks = chunk_text(body)
    assert [h for h, _ in chunks] == ["Before the exam", "In the hall", "Can I bring a calculator?"]
    assert chunks[0][1] == "Arrive early. Bring your admit card."
    long = "Sentence number one is here. " * 120
    parts = chunk_text(long)
    assert len(parts) >= 3 and all(len(c) <= 1400 for _, c in parts)


def test_search_terms_translate_banglish_and_bangla():
    assert {"exam", "attend"} <= set(search_terms("porikkha miss korle upostiti kombe?"))
    assert "attend" in search_terms("উপস্থিতির নিয়ম কী?")  # stemmed: also matches "attend"
    assert search_terms("examination rules") == ["examin", "rule"]
    assert "ki" not in search_terms("niyom ki?")


# --- Phrasebook -------------------------------------------------------------------------------------------------------

BANGLA = re.compile(r"[ঀ-৿]")


def test_phrasebook_is_complete_and_banglish_uses_latin_letters():
    tables = list(P.values()) + [GREETING, THANKS, HELP_INTRO] + list(THINGS.values())
    for table in tables:
        assert set(table) == set(ChatLang)
        assert not BANGLA.search(table[ChatLang.BANGLISH]), table[ChatLang.BANGLISH]
        assert not BANGLA.search(table[ChatLang.EN])
    for role in EXAMPLES.values():
        assert all(not BANGLA.search(q) for q in role[ChatLang.BANGLISH])
        assert all(BANGLA.search(q) for q in role[ChatLang.BN])


def test_dates_and_times_per_language():
    d = date(2026, 11, 12)
    assert fmt_date(d, ChatLang.EN) == "Thu 12 Nov"
    assert fmt_date(d, ChatLang.BN) == "বৃহস্পতিবার, ১২ নভেম্বর"
    assert fmt_date(d, ChatLang.BANGLISH) == "Brihospotibar, 12 Nov"
    assert fmt_time(time(14, 5), ChatLang.BN) == "১৪:০৫"
