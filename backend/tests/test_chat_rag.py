"""The ChromaDB vector index with a fake embedder (no model download): sync adds, updates
and removes chunks; hybrid search finds a Bangla question's English document; failures fall back
to keyword search."""
import math

import pytest

from app.ai.chatbot import retrieval
from app.models import KnowledgeDoc

TOPICS = [
    {"library", "books", "borrow", "গ্রন্থাগার", "বই"},
    {"attendance", "absent", "উপস্থিতি"},
    {"exam", "hall", "admit", "পরীক্ষা"},
]


def fake_embed(texts: list[str]) -> list[list[float]]:
    """One dimension per topic, plus a small hashed bag of words so texts differ."""
    out = []
    for t in texts:
        words = [w.strip(".,?!:;").lower() for w in t.split()]
        v = [3.0 * sum(1 for w in words if w in topic) for topic in TOPICS] + [0.0] * 16
        for w in words:
            v[len(TOPICS) + sum(map(ord, w)) % 16] += 0.1
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / norm for x in v])
    return out


def add_doc(db, title, body, published=True) -> KnowledgeDoc:
    doc = KnowledgeDoc(title=title, category="general", body=body, is_published=published)
    db.add(doc)
    db.flush()
    retrieval.rechunk(db, doc)
    db.commit()
    return doc


@pytest.fixture()
def index(tmp_path):
    idx = retrieval.VectorIndex(tmp_path / "chroma", "fake-model", embed=fake_embed)
    retrieval.set_vector_index(idx)
    yield idx
    retrieval.set_vector_index(None)


def test_sync_adds_updates_and_removes(db, index):
    lib = add_doc(db, "Library guide", "Opening hours\nThe library is open 9 to 8. Borrow up to three books.")
    att = add_doc(db, "Attendance policy", "Minimum\nStudents must attend 75% of classes or be marked absent.")
    add_doc(db, "Draft rules", "Draft\nNot yet approved exam hall rules.", published=False)
    first = index.sync(db)
    assert first == {"added": 2, "removed": 0, "total": 2}  # unpublished documents are left out
    assert index.sync(db) == {"added": 0, "removed": 0, "total": 2} and index.ready
    lib.body = "Hours\nThe library opens at 8 am.\n\nRules\nKeep quiet and return books on time."
    retrieval.rechunk(db, lib)
    db.commit()
    again = index.sync(db)
    assert again["added"] == 2 and again["total"] == 3  # old chunk replaced by two new ones
    db.delete(att)
    db.commit()
    assert index.sync(db)["total"] == 2


def test_bangla_question_finds_english_document(db, index):
    add_doc(db, "Library guide", "Opening hours\nThe library is open 9 am to 8 pm. Borrow up to three books.")
    add_doc(db, "Examination rules", "In the hall\nBring your admit card to the exam hall.")
    index.sync(db)
    question = "গ্রন্থাগার কখন খোলা থাকে?"  # "When is the library open?"
    assert retrieval.keyword_search(db, question) == []  # no shared words with the English text
    hits = retrieval.search(db, question)
    assert hits and hits[0].title == "Library guide" and hits[0].via == "vector"
    # A question both searches agree on ranks first, marked "both".
    both = retrieval.search(db, "library opening hours")
    assert both[0].title == "Library guide" and both[0].via == "both"
    assert retrieval.vector_status()["chunks"] == 2


def test_vector_failure_falls_back_to_keywords(db, index):
    add_doc(db, "Library guide", "Opening hours\nThe library is open 9 am to 8 pm.")
    index.sync(db)

    def broken(texts):
        raise RuntimeError("model crashed")

    index._embed_override = broken
    hits = retrieval.search(db, "library hours")
    assert hits and hits[0].via == "keyword"
    assert "model crashed" in index.error


def test_vector_index_off_by_default_in_tests(db):
    assert retrieval.vector_index() is None
    assert retrieval.vector_status()["enabled"] is False
