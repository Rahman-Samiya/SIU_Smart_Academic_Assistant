"""Language detection and text normalisation: Bangla (script), English, or Banglish
(Bangla written in Latin letters, e.g. "amar exam kobe?")."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from app.ai.chatbot.lexicon import BANGLISH_WEAK, BANGLISH_WORDS
from app.models.enums import ChatLang

BN_CHAR = re.compile(r"[ঀ-৿]")
LATIN_CHAR = re.compile(r"[A-Za-z]")
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
ASCII_TO_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
# Bangla words (letters + vowel signs + virama + nukta), or Latin words that may contain hyphens (CSE-301, HALL-A).
TOKEN = re.compile(r"[ঀ-৿‌‍]+|[a-z0-9]+(?:[-'][a-z0-9]+)*")


def normalise(text: str) -> str:
    """Lower case, NFC (so য় typed either way compares equal), Bangla digits -> ASCII,
    zero-width joiners removed, whitespace collapsed."""
    text = unicodedata.normalize("NFC", text).translate(BN_DIGITS).replace("‌", "").replace("‍", "")
    text = text.replace("’", "'").replace("‘", "'")
    text = re.sub(r"(?<=[a-z])'s\b", "", text.lower())  # possessive: "week's" -> "week"
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> list[str]:
    """Tokens of already-normalised text. Bangla ends sentences with '।', which isn't a word char."""
    return TOKEN.findall(text)


@lru_cache(maxsize=2048)
def nfc(word: str) -> str:
    return unicodedata.normalize("NFC", word.lower())


def detect_language(text: str) -> ChatLang:
    """Bangla script wins when it's at least a third of the letters (course codes stay Latin).
    Latin text is Banglish when it has a clear Banglish word, or several weak ones."""
    bn = len(BN_CHAR.findall(text))
    latin = len(LATIN_CHAR.findall(text))
    if bn and bn * 2 >= latin:
        return ChatLang.BN
    words = [w for w in tokens(normalise(text)) if not w.isdigit()]
    if not words:
        return ChatLang.BN if bn else ChatLang.EN
    strong = sum(1 for w in words if w in BANGLISH_WORDS and w not in BANGLISH_WEAK)
    weak = sum(1 for w in words if w in BANGLISH_WEAK)
    if strong >= 1 and (strong + weak) * 4 >= len(words):
        return ChatLang.BANGLISH
    if strong >= 2 or (strong >= 1 and weak >= 1) or (weak >= 2 and weak * 2 >= len(words)):
        return ChatLang.BANGLISH
    return ChatLang.EN


def to_bn_digits(text: str) -> str:
    return text.translate(ASCII_TO_BN)
