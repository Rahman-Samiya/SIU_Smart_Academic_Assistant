"""Intent classifier for the chatbot: rule-based, works the same in English, Bangla and Banglish,
and needs no API key. Also pulls out the details a question depends on: a day (today, kalke,
বৃহস্পতিবার, 12 Nov), a time (now, 10:30, বিকাল ৩টা), course codes or names, teacher names, rooms.

`classify()` is a pure function: the database-backed catalog (course titles, teacher names, room
codes) is passed in, so tests can build one by hand.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from app.ai.chatbot.lang import detect_language, nfc, normalise, tokens
from app.ai.chatbot.lexicon import (
    AM_WORDS, CONCEPTS, DAY_WORDS, MONTHS, NOW_WORDS, PM_WORDS, WEEK_WORDS, WEEKDAYS,
)
from app.models.enums import ChatLang

# Intents that need data, in tie-break order (earlier wins a tie).
DATA_INTENTS = ["invigilation", "exam_seat", "free_room", "next_class", "exam_schedule", "course_teacher",
                "class_schedule", "attendance", "notices", "weak_topics", "course_info"]
SOCIAL_INTENTS = ["greeting", "thanks", "help"]
KNOWLEDGE = "knowledge"
ALL_INTENTS = DATA_INTENTS + SOCIAL_INTENTS + [KNOWLEDGE]
# A primary intent that already answers the secondary one.
SUBSUMES = {"exam_seat": {"exam_schedule"}, "next_class": {"class_schedule"}, "course_info": {"course_teacher"}}
THRESHOLD = 2.0


# --- Pattern matching ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class _Patterns:
    exact: frozenset[str]
    prefixes: tuple[str, ...]
    phrases: tuple[re.Pattern, ...]


def _compile(words: list[str]) -> _Patterns:
    exact, prefixes, phrases = set(), [], []
    for w in words:
        w = nfc(w)
        if " " in w:
            parts = [re.escape(p.rstrip("*")) + (r"\S*" if p.endswith("*") else "") for p in w.split(" ")]
            phrases.append(re.compile(r"(?:^|\s)" + r"\s+".join(parts) + r"(?=\s|$)"))
        elif w.endswith("*"):
            prefixes.append(w[:-1])
        else:
            exact.add(w)
    return _Patterns(frozenset(exact), tuple(prefixes), tuple(phrases))


class _Text:
    """Normalised question text, its tokens and a spaced copy for phrase matching."""

    def __init__(self, raw: str):
        self.raw = raw
        self.norm = normalise(raw)
        self.toks = tokens(self.norm)
        self.set = set(self.toks)
        self.spaced = " ".join(self.toks)

    def has(self, p: _Patterns) -> bool:
        if self.set & p.exact:
            return True
        if p.prefixes and any(t.startswith(pre) for t in self.toks for pre in p.prefixes):
            return True
        return any(rx.search(self.spaced) for rx in p.phrases)


_CONCEPTS = {name: _compile(words) for name, words in CONCEPTS.items()}
_NOW = _compile(NOW_WORDS)
_WEEK = _compile(WEEK_WORDS)
_PM = _compile(PM_WORDS)
_AM = _compile(AM_WORDS)
_DAYS = [(offset, _compile([w])) for w, offset in DAY_WORDS.items()]
_WEEKDAYS = {d: _compile(words) for d, words in WEEKDAYS.items()}
_MONTH_OF: dict[str, int] = {}
_MONTH_PREFIX: list[tuple[str, int]] = []
for _m, _words in MONTHS.items():
    for _w in _words:
        _w = nfc(_w)
        if _w.endswith("*"):
            _MONTH_PREFIX.append((_w[:-1], _m))
        else:
            _MONTH_OF[_w] = _m


def _month(token: str) -> int | None:
    if token in _MONTH_OF:
        return _MONTH_OF[token]
    return next((m for pre, m in _MONTH_PREFIX if token.startswith(pre)), None)


# --- Catalog and results -------------------------------------------------------------------------------------

@dataclass
class Catalog:
    courses: dict[str, str] = field(default_factory=dict)  # code (CSE-301) -> title
    teachers: dict[int, list[str]] = field(default_factory=dict)  # user id -> full names and aliases
    rooms: list[str] = field(default_factory=list)  # room codes

    def __post_init__(self):
        self._titles = _title_index(self.courses)
        self._teacher_keys = _teacher_keys(self.teachers)
        self._rooms = {nfc(r): r for r in self.rooms}


@dataclass
class Entities:
    day: date | None = None
    week: bool = False
    now: bool = False
    at: time | None = None
    courses: list[str] = field(default_factory=list)
    teachers: list[int] = field(default_factory=list)
    rooms: list[str] = field(default_factory=list)
    exam_type: str | None = None
    lab: bool = False
    all: bool = False

    def any(self) -> bool:
        return bool(self.day or self.week or self.now or self.at or self.courses or self.teachers or self.rooms
                    or self.exam_type)

    def merged_over(self, older: "Entities") -> "Entities":
        """A follow-up's details on top of the previous question's ("and tomorrow?")."""
        new_when = self.day or self.week or self.now or self.at
        return Entities(
            day=self.day if new_when else older.day, week=self.week if new_when else older.week,
            now=self.now if new_when else older.now, at=self.at if new_when else older.at,
            courses=self.courses or older.courses, teachers=self.teachers or older.teachers,
            rooms=self.rooms or older.rooms, exam_type=self.exam_type or older.exam_type,
            lab=self.lab or older.lab, all=self.all)

    def as_dict(self) -> dict:
        return {"day": self.day.isoformat() if self.day else None, "week": self.week, "now": self.now,
                "at": self.at.strftime("%H:%M") if self.at else None, "courses": self.courses,
                "teachers": self.teachers, "rooms": self.rooms, "exam_type": self.exam_type, "lab": self.lab,
                "all": self.all}

    @classmethod
    def from_dict(cls, d: dict | None) -> "Entities":
        if not d:
            return cls()
        return cls(day=date.fromisoformat(d["day"]) if d.get("day") else None, week=bool(d.get("week")),
                   now=bool(d.get("now")), at=time.fromisoformat(d["at"]) if d.get("at") else None,
                   courses=list(d.get("courses") or []), teachers=[int(t) for t in d.get("teachers") or []],
                   rooms=list(d.get("rooms") or []), exam_type=d.get("exam_type"), lab=bool(d.get("lab")),
                   all=bool(d.get("all")))


@dataclass
class Parsed:
    text: str
    lang: ChatLang
    intents: list[str]  # best first; empty = a follow-up with only details (see `follow_up`)
    confidence: float
    entities: Entities
    concepts: set[str]
    scores: dict[str, float]
    follow_up: bool = False

    @property
    def intent(self) -> str:
        return self.intents[0] if self.intents else KNOWLEDGE


# --- Entity extraction ---------------------------------------------------------------------------------------

COURSE_CODE = re.compile(r"\b([a-z]{2,4})[\s-]?(\d{3})\b")
STOP_TITLE_WORDS = {"and", "of", "the", "i", "ii", "iii", "to", "in", "for", "lab"}
# Student shorthand that isn't the title's initials.
COMMON_ACRONYMS = {"dbms": "database", "dsa": "data", "dsp": "digital", "mp": "microprocessors"}
HONORIFICS = {"sir", "mam", "maam", "madam", "স্যার", "ম্যাম", "ম্যাডাম"}


def _title_index(courses: dict[str, str]) -> tuple[list[tuple[str, list[str], bool]], dict[str, str]]:
    """(code, significant title words, is_lab) per course, plus unambiguous acronyms (os -> CSE-301)."""
    rows, acronyms = [], {}
    seen: dict[str, set[str]] = {}
    for code, title in courses.items():
        words = [w for w in tokens(normalise(title))]
        sig = [w for w in words if w not in STOP_TITLE_WORDS and len(w) > 1]
        rows.append((code, sig, "lab" in words))
        if "lab" not in words and len(sig) >= 2:
            seen.setdefault("".join(w[0] for w in sig), set()).add(code)
    for short, first_word in COMMON_ACRONYMS.items():
        seen.setdefault(short, set()).update(code for code, sig, is_lab in rows if sig and sig[0] == first_word
                                             and not is_lab)
    acronyms = {a: next(iter(codes)) for a, codes in seen.items() if len(codes) == 1}
    return rows, acronyms


def _word_match(token: str, word: str) -> bool:
    """'structure' matches 'structures', 'network' matches 'networks' (simple plural tolerance)."""
    return token == word or (len(token) >= 4 and (word.startswith(token) or token.startswith(word))
                             and abs(len(token) - len(word)) <= 2)


def _courses(t: _Text, catalog: Catalog | None) -> list[str]:
    found: list[str] = []
    known = {c.upper(): c for c in catalog.courses} if catalog else None
    for m in COURSE_CODE.finditer(t.norm):
        code = f"{m.group(1)}-{m.group(2)}".upper()
        if known is None or code in known:
            if code not in found:
                found.append(code)
    if catalog is None:
        return found
    rows, acronyms = catalog._titles
    best: list[tuple[int, str]] = []
    for code, sig, is_lab in rows:
        if not sig or code in found or (is_lab and "lab" not in t.set):
            continue
        hits = sum(1 for w in sig if any(_word_match(tok, w) for tok in t.toks))
        # All title words, or at least two of them ("linear algebra", "digital logic").
        if hits == len(sig) or (hits >= 2 and hits * 2 >= len(sig)):
            best.append((hits + is_lab, code))
    if best:
        top = max(n for n, _ in best)
        found += [c for n, c in best if n == top and c not in found]
    upper_raw = set(re.findall(r"\b[A-Z]{2,4}\b", t.raw))
    for tok in t.toks:
        code = acronyms.get(tok)
        if code and code not in found and (len(tok) >= 3 or tok.upper() in upper_raw):
            found.append(code)
    return found


def _teacher_keys(teachers: dict[int, list[str]]) -> list[tuple[str, int]]:
    keys: dict[str, set[int]] = {}
    for tid, names in teachers.items():
        for name in names:
            words = [w for w in tokens(normalise(name)) if w not in HONORIFICS]
            if not words:
                continue
            keys.setdefault(" ".join(words), set()).add(tid)
            for w in words:  # single distinctive names: "rahim", "ফারহানা"
                if len(w) >= 4:
                    keys.setdefault(w, set()).add(tid)
    return [(k, next(iter(ids))) for k, ids in keys.items() if len(ids) == 1]


def _teachers(t: _Text, catalog: Catalog | None) -> list[int]:
    if catalog is None:
        return []
    found: list[int] = []
    for key, tid in catalog._teacher_keys:
        if tid in found:
            continue
        if " " in key:
            hit = re.search(r"(?:^|\s)" + re.escape(key) + r"(?=\s|$)", t.spaced)
        else:
            hit = any(tok == key or (tok.startswith(key) and len(tok) - len(key) <= 3) for tok in t.toks)
        if hit:
            found.append(tid)
    return found


def _rooms(t: _Text, catalog: Catalog | None) -> list[str]:
    if catalog is None:
        return []
    found = []
    for key, code in catalog._rooms.items():
        if key in t.set or (("-" in key) and key.replace("-", " ") in f" {t.spaced} "):
            found.append(code)
    return found


def _day(t: _Text, today: date) -> date | None:
    # Explicit dates first: 2026-11-12, 12/11(/2026), 12 Nov, Nov 12, ১২ নভেম্বর.
    if m := re.search(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b", t.norm):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    if m := re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t.norm):
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        year = (int(y) + 2000 if len(y) == 2 else int(y)) if y else today.year
        if 1 <= mo <= 12:
            try:
                return _roll_year(date(year, mo, d), today, explicit_year=bool(y))
            except ValueError:
                pass
    toks = t.toks
    for i, tok in enumerate(toks):
        mo = _month(tok)
        if mo is None:
            continue
        for j in (i - 1, i + 1):
            if 0 <= j < len(toks) and (num := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?", toks[j])):
                day_no = int(num.group(1))
                if 1 <= day_no <= 31:
                    year_tok = toks[max(i, j) + 1] if max(i, j) + 1 < len(toks) else ""
                    year = int(year_tok) if re.fullmatch(r"20\d\d", year_tok) else today.year
                    try:
                        return _roll_year(date(year, mo, day_no), today, explicit_year=year_tok.startswith("20"))
                    except ValueError:
                        return None
    for wd, pats in _WEEKDAYS.items():
        if t.has(pats):
            ahead = (wd - today.weekday()) % 7
            if ahead == 0 and ("next" in t.set or "porer" in t.set or "পরের" in t.set or "agami" in t.set):
                ahead = 7
            return today + timedelta(days=ahead)
    # "day after tomorrow" before "tomorrow".
    for offset, pats in sorted(_DAYS, key=lambda x: -x[0]):
        if t.has(pats):
            return today + timedelta(days=offset)
    return None


def _roll_year(d: date, today: date, *, explicit_year: bool) -> date:
    """'12 Jan' asked in November means next January."""
    if not explicit_year and d < today - timedelta(days=60):
        return d.replace(year=d.year + 1)
    return d


TIME_PATTERNS = [
    re.compile(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm)?\b"),
    re.compile(r"\b(\d{1,2})\s*(am|pm)\b"),
    re.compile(r"\b(\d{1,2})\s*(?=টা|ta\b|tay\b|tai\b|tar\b|baje\b|বাজে)"),
    re.compile(r"\b(?:at|after|before|from)\s+(\d{1,2})\b(?![/:.\d-])"),
]


def _time(t: _Text) -> time | None:
    text = COURSE_CODE.sub(" ", t.norm)
    text = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", text)
    for rx in TIME_PATTERNS:
        if not (m := rx.search(text)):
            continue
        hour = int(m.group(1))
        minute = int(m.group(2)) if rx is TIME_PATTERNS[0] else 0
        suffix = m.group(3) if rx is TIME_PATTERNS[0] else (m.group(2) if rx is TIME_PATTERNS[1] else None)
        if hour > 23 or minute > 59:
            continue
        pm = suffix == "pm" or (suffix is None and t.has(_PM))
        am = suffix == "am" or (suffix is None and t.has(_AM))
        if pm and hour < 12:
            hour += 12
        elif not am and 1 <= hour <= 7:  # classes run 8 am - 6 pm: "2" means 2 pm
            hour += 12
        return time(hour, minute)
    return None


def _exam_type(t: _Text) -> str | None:
    if t.set & {"mid", "midterm", "mid-term", "মিড"} or any(x.startswith("midterm") for x in t.toks):
        return "mid"
    if t.set & {"final", "finals", "ফাইনাল"}:
        return "final"
    if "ct" in t.set or "class test" in t.spaced or "ক্লাস টেস্ট" in t.spaced:
        return "ct"
    return None


def extract(t: _Text, today: date, catalog: Catalog | None) -> Entities:
    return Entities(
        day=_day(t, today), week=t.has(_WEEK), now=t.has(_NOW), at=_time(t), courses=_courses(t, catalog),
        teachers=_teachers(t, catalog), rooms=_rooms(t, catalog), exam_type=_exam_type(t),
        lab=t.has(_CONCEPTS["LAB"]), all=t.has(_CONCEPTS["ALL"]))


# --- Scoring -------------------------------------------------------------------------------------------------

def _score(c: set[str], e: Entities, n_tokens: int) -> dict[str, float]:
    s = {i: 0.0 for i in ALL_INTENTS}
    course_or_teacher = bool(e.courses or e.teachers)
    if "DUTY" in c:
        s["invigilation"] += 3
    if "SEAT" in c or "ADMIT" in c:
        s["exam_seat"] += 3
    if "EXAM" in c:
        s["exam_schedule"] += 2 + (1 if "WHEN" in c else 0) + (1 if "ROUTINE" in c else 0)
        if "ROOM" in c or "WHERE" in c:
            s["exam_seat"] += 2.5
    if "FREE" in c:
        s["free_room"] += 3.5 if ("ROOM" in c or e.rooms or e.lab) else 1.5
    if e.rooms and "EXAM" not in c:
        s["free_room"] += 2.5
    if "CLASS" in c or "ROUTINE" in c:
        s["class_schedule"] += 2 + (0.5 if (e.day or e.week) else 0)
        if "NEXT" in c:
            s["next_class"] += 3.5
        if "NOW" in c and "WHERE" in c:
            s["next_class"] += 3
    if "TEACHER" in c:
        s["course_teacher"] += 2.5 + (1 if e.courses else 0)
    if "CONTACT" in c and course_or_teacher:
        s["course_teacher"] += 2.5
    if "WHO" in c and e.courses and "EXAM" not in c:
        s["course_teacher"] += 2.5
    if "ATTENDANCE" in c:
        # "amar attendance koto?" asks for numbers; "attendance er niyom ki?" (POLICY) is a rule question.
        s["attendance"] += 3 + (1.5 if "STAT" in c and "POLICY" not in c else 0)
    if "NOTICE" in c:
        s["notices"] += 3
    if "WEAK" in c:
        s["weak_topics"] += 3 + (0.5 if "TOPIC" in c else 0)
    if e.courses and max(s[i] for i in DATA_INTENTS) < THRESHOLD and n_tokens <= 6 and not c - {"WHERE", "WHEN", "ALL", "HONORIFIC"}:
        s["course_info"] += 2  # "CSE-301?" / "tell me about operating systems"
    if "POLICY" in c:
        s[KNOWLEDGE] += 3
    if "GREET" in c:
        s["greeting"] += 2
    if "THANKS" in c:
        s["thanks"] += 2
    if "HELP" in c:
        s["help"] += 2.5
    return s


def classify(text: str, *, today: date | None = None, catalog: Catalog | None = None) -> Parsed:
    today = today or date.today()
    t = _Text(text)
    concepts = {name for name, pats in _CONCEPTS.items() if t.has(pats)}
    if t.has(_NOW):
        concepts.add("NOW")
    ents = extract(t, today, catalog)
    scores = _score(concepts, ents, len(t.toks))
    lang = detect_language(text)

    data = sorted((i for i in DATA_INTENTS if scores[i] >= THRESHOLD),
                  key=lambda i: (-scores[i], DATA_INTENTS.index(i)))
    if scores[KNOWLEDGE] >= THRESHOLD and (not data or scores[KNOWLEDGE] >= scores[data[0]]):
        # A rule or procedure question ("what happens if I miss a class?") goes to the knowledge base.
        return Parsed(text, lang, [KNOWLEDGE], min(1.0, scores[KNOWLEDGE] / 4), ents, concepts, scores)
    if data:
        chosen = [data[0]]
        for other in data[1:]:
            if other not in SUBSUMES.get(chosen[0], set()) and len(chosen) < 2:
                chosen.append(other)
        return Parsed(text, lang, chosen, min(1.0, scores[chosen[0]] / 4), ents, concepts, scores)
    social = [i for i in SOCIAL_INTENTS if scores[i] >= THRESHOLD]
    # Social words only count in short messages; "hi, where is the library?" is a real question.
    content_words = len(t.toks)
    if social and content_words <= 6:
        best = max(social, key=lambda i: scores[i])
        return Parsed(text, lang, [best], 1.0, ents, concepts, scores)
    if ents.any() and content_words <= 6:
        return Parsed(text, lang, [], 0.4, ents, concepts, scores, follow_up=True)
    return Parsed(text, lang, [KNOWLEDGE], 0.3, ents, concepts, scores)


def now_local() -> datetime:
    """Wall-clock time on the server, like `date.today()` everywhere else in the app (the server
    runs on campus time)."""
    return datetime.now()
