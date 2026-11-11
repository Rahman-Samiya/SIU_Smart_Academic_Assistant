"""Knowledge-base retrieval for the chatbot: keyword search (MySQL FULLTEXT; LIKE on SQLite)
plus optional vector search (ChromaDB + a multilingual sentence-transformers model), merged
with reciprocal-rank fusion. Vector search lets a Bangla or Banglish question find an English
document; keyword search keeps exact terms (course codes, "transcript") reliable.

The vector index is a cache of `kb_chunks`: `sync()` makes it match the database, so it can be
deleted at any time and rebuilt.
"""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.ai.chatbot.lang import normalise, tokens
from app.core.config import get_settings
from app.models import KnowledgeChunk, KnowledgeDoc

log = logging.getLogger("siu.rag")
BACKEND_DIR = Path(__file__).resolve().parents[3]

# --- Chunking -------------------------------------------------------------------------------------------------

TARGET_CHARS = 900
MAX_CHARS = 1400


def _is_heading(block: str) -> bool:
    line = block.strip()
    if line.startswith("#"):
        return True
    return "\n" not in line and len(line) <= 80 and not re.search(r"[.!?।:;,]$", line) and len(line.split()) <= 10


def chunk_text(body: str) -> list[tuple[str | None, str]]:
    """Split a document into (heading, text) chunks of roughly TARGET_CHARS, breaking at
    headings and paragraphs (never mid-paragraph unless a paragraph is huge)."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", body.replace("\r\n", "\n")) if b.strip()]
    chunks: list[tuple[str | None, str]] = []
    heading: str | None = None
    buf: list[str] = []

    def flush():
        if buf:
            chunks.append((heading, "\n\n".join(buf)))
            buf.clear()

    for block in blocks:
        if _is_heading(block):
            flush()
            heading = block.lstrip("#").strip()[:200]
            continue
        first, _, rest = block.partition("\n")
        # A heading line directly above its paragraph, or an FAQ question above its answer.
        if rest.strip() and (_is_heading(first) or (first.rstrip().endswith("?") and len(first) <= 150)):
            flush()
            heading = first.lstrip("#").strip()[:200]
            block = rest.strip()
        pieces = [block]
        if len(block) > MAX_CHARS:  # split a very long paragraph at sentence ends
            pieces, cur = [], ""
            for sentence in re.split(r"(?<=[.!?।])\s+", block):
                if cur and len(cur) + len(sentence) > TARGET_CHARS:
                    pieces.append(cur)
                    cur = ""
                cur = f"{cur} {sentence}".strip()
            if cur:
                pieces.append(cur)
        for piece in pieces:
            if buf and sum(len(b) for b in buf) + len(piece) > TARGET_CHARS:
                flush()
            buf.append(piece)
    flush()
    return chunks


def rechunk(db: Session, doc: KnowledgeDoc) -> None:
    doc.chunks.clear()
    db.flush()
    for i, (heading, content) in enumerate(chunk_text(doc.body)):
        doc.chunks.append(KnowledgeChunk(position=i, heading=heading, content=content))
    db.flush()


# --- Keyword search -------------------------------------------------------------------------------------------

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "be", "to", "of", "in", "on", "for", "and", "or", "what", "how", "do",
    "does", "i", "my", "me", "can", "will", "if", "it", "this", "that", "with", "at", "by", "from", "about", "any",
    "there", "when", "where", "which", "who", "should", "would", "could", "please", "tell", "you", "your", "we",
    "ki", "ami", "amar", "ache", "kobe", "kothay", "koi", "hobe", "er", "e", "ta", "te", "o", "na", "ar",
    "kivabe", "korbo", "korte", "korle", "kori", "kore", "hole", "hoy", "jabe", "jonno", "theke", "apni", "apnar",
    "tumi", "dite", "pabo", "jabo", "lagbe", "kemne", "kemon", "ekhon",
    "আমি", "আমার", "কি", "কী", "কবে", "কোথায়", "হবে", "আছে", "এর", "ও", "না", "করব", "করতে", "জন্য", "থেকে",
    "কীভাবে", "কিভাবে", "আপনি", "আপনার",
}

# Bangla / Banglish words -> English search terms, so a Banglish question finds English documents
# even when vector search is off.
EXPANSION: list[tuple[str, list[str]]] = [
    ("porikkh", ["exam", "examination"]), ("porikh", ["exam"]), ("পরীক্ষ", ["exam", "examination"]),
    ("উপস্থিত", ["attendance"]), ("upostit", ["attendance"]), ("uposthit", ["attendance"]),
    ("অনুপস্থিত", ["absent", "attendance"]), ("niyom", ["rule", "policy"]), ("niom", ["rule", "policy"]),
    ("নিয়ম", ["rule", "policy"]), ("ফি", ["fee", "payment"]), ("fi", ["fee"]), ("jorimana", ["fine"]),
    ("জরিমানা", ["fine"]), ("abedon", ["application", "apply"]), ("আবেদন", ["application", "apply"]),
    ("vorti", ["admission"]), ("bhorti", ["admission"]), ("ভর্তি", ["admission"]), ("britti", ["scholarship"]),
    ("বৃত্তি", ["scholarship"]), ("গ্রেড", ["grade", "grading"]), ("ফল", ["result", "grade"]),
    ("result", ["result", "grade"]), ("লাইব্রেরি", ["library"]), ("বই", ["library", "book"]),
    ("হোস্টেল", ["hostel"]), ("বাস", ["transport", "bus"]), ("পাসওয়ার্ড", ["password"]),
    ("প্রবেশপত্র", ["admit", "card"]), ("এডমিট", ["admit", "card"]), ("সিট", ["seat"]), ("আসন", ["seat"]),
    ("রুটিন", ["routine"]), ("ক্লাস", ["class"]), ("রিটেক", ["retake"]), ("সনদ", ["certificate", "transcript"]),
    ("medical", ["medical", "leave"]), ("অসুস্থ", ["medical", "leave"]),
    ("osustho", ["medical", "leave"]),
]


def english_terms(question: str) -> list[str]:
    """English words for the Bangla/Banglish words in a question (see EXPANSION)."""
    out: list[str] = []
    for w in tokens(normalise(question)):
        for stem, english in EXPANSION:
            if w.startswith(stem):
                out += [e for e in english if e not in out]
    return out


SUFFIXES = ("ations", "ation", "ances", "ance", "ences", "ence", "ings", "ing", "ies", "es", "ed", "s")


def stem(word: str) -> str:
    """Light English stemming for prefix search: attendance -> attend, rules -> rule. Words
    in Bangla script are left alone."""
    if not word.isascii():
        return word
    for suf in SUFFIXES:
        if word.endswith(suf) and len(word) - len(suf) >= 4:
            return word[: -len(suf)]
    return word


def search_terms(question: str) -> list[str]:
    words = [w for w in tokens(normalise(question)) if w not in STOPWORDS and not w.isdigit()]
    terms: list[str] = []
    for w in words + english_terms(question):
        t = stem(w)
        if len(t) >= 2 and t not in terms:
            terms.append(t)
    return terms[:12]


def keyword_search(db: Session, question: str, limit: int = 8) -> list[int]:
    """Chunk ids by keyword relevance (published documents only)."""
    terms = search_terms(question)
    if not terms:
        return []
    published = select(KnowledgeDoc.id).where(KnowledgeDoc.is_published.is_(True))
    if db.get_bind().dialect.name == "mysql":
        words = [re.sub(r"[^\w]", "", t) for t in terms]
        boolean = " ".join(f"{w}*" for w in words if len(w) >= 3)
        if not boolean:
            return []
        match = text("MATCH (kb_chunks.heading, kb_chunks.content) AGAINST (:q IN BOOLEAN MODE)").bindparams(q=boolean)
        score = text("MATCH (kb_chunks.heading, kb_chunks.content) AGAINST (:q2 IN BOOLEAN MODE) DESC").bindparams(q2=boolean)
        return list(db.scalars(select(KnowledgeChunk.id).where(match, KnowledgeChunk.document_id.in_(published))
                               .order_by(score).limit(limit)).all())
    # SQLite (tests): count matching terms per chunk.
    rows = db.execute(select(KnowledgeChunk.id, KnowledgeChunk.heading, KnowledgeChunk.content)
                      .where(KnowledgeChunk.document_id.in_(published),
                             or_(*[KnowledgeChunk.content.ilike(f"%{t}%") for t in terms],
                                 *[KnowledgeChunk.heading.ilike(f"%{t}%") for t in terms]))).all()
    scored = []
    for cid, heading, content in rows:
        hay = f"{heading or ''} {content}".lower()
        scored.append((sum(1 for t in terms if t in hay) + sum(0.5 for t in terms if t in (heading or "").lower()), cid))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [cid for _, cid in scored[:limit]]


# --- Vector search --------------------------------------------------------------------------------------------

class VectorIndex:
    """ChromaDB collection of chunk embeddings. Everything is lazy: nothing heavy is imported
    until the first search or sync, and any failure just turns vector search off (keyword
    search still works)."""

    COLLECTION = "kb_chunks"

    def __init__(self, path: Path, model_name: str, embed=None):
        self.path = path
        self.model_name = model_name
        self._embed_override = embed  # tests: a function list[str] -> list[list[float]]
        self._model = None
        self._collection = None
        self._lock = threading.RLock()
        self.error: str | None = None
        self.loading = False

    # Embeddings ---------------------------------------------------------------------------------
    def embed(self, texts: list[str]) -> list[list[float]]:
        if self._embed_override is not None:
            return self._embed_override(texts)
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            log.info("Loading embedding model %s (first use downloads it)...", self.model_name)
            self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model.encode(texts, normalize_embeddings=True, batch_size=16).tolist()

    def _coll(self):
        if self._collection is None:
            import chromadb
            from chromadb.config import Settings as ChromaSettings
            self.path.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=str(self.path),
                                               settings=ChromaSettings(anonymized_telemetry=False))
            self._collection = client.get_or_create_collection(
                self.COLLECTION, metadata={"hnsw:space": "cosine", "model": self.model_name}, embedding_function=None)
        return self._collection

    @property
    def ready(self) -> bool:
        return self._collection is not None and (self._model is not None or self._embed_override is not None)

    def drop(self) -> None:
        """Delete the whole collection (used by a full rebuild)."""
        with self._lock:
            coll = self._coll()
            ids = coll.get()["ids"]
            if ids:
                coll.delete(ids=ids)

    def count(self) -> int:
        try:
            return self._coll().count() if self._collection is not None else 0
        except Exception:  # noqa: BLE001
            return 0

    # Writes -------------------------------------------------------------------------------------
    @staticmethod
    def _doc_text(heading: str | None, content: str, title: str) -> str:
        return f"{title}. {heading + '. ' if heading else ''}{content}"

    def sync(self, db: Session) -> dict:
        """Make the index match the published chunks in the database (adds, updates, removes)."""
        with self._lock:
            self.loading = True
            try:
                coll = self._coll()
                rows = db.execute(select(KnowledgeChunk.id, KnowledgeChunk.heading, KnowledgeChunk.content,
                                         KnowledgeDoc.title, KnowledgeDoc.id)
                                  .join(KnowledgeDoc, KnowledgeDoc.id == KnowledgeChunk.document_id)
                                  .where(KnowledgeDoc.is_published.is_(True))).all()
                want = {f"chunk-{cid}": (self._doc_text(h, c, t), did) for cid, h, c, t, did in rows}
                have = coll.get(include=["documents"]) if coll.count() else {"ids": [], "documents": []}
                have_text = dict(zip(have["ids"], have["documents"] or []))
                stale = [i for i in have_text if i not in want or have_text[i] != want[i][0]]
                if stale:
                    coll.delete(ids=stale)
                missing = [i for i in want if i not in have_text or i in stale]
                for start in range(0, len(missing), 64):
                    ids = missing[start:start + 64]
                    docs = [want[i][0] for i in ids]
                    coll.add(ids=ids, documents=docs, embeddings=self.embed(docs),
                             metadatas=[{"document_id": want[i][1]} for i in ids])
                self.embed(["warm-up"])  # load the model even when nothing changed
                self.error = None
                return {"added": len(missing), "removed": len([i for i in stale if i not in want]), "total": coll.count()}
            except Exception as exc:  # noqa: BLE001 - any failure: fall back to keyword search
                self.error = f"{exc.__class__.__name__}: {exc}"[:300]
                log.warning("Vector index sync failed: %s", self.error)
                raise
            finally:
                self.loading = False

    def search(self, question: str, limit: int = 8, max_distance: float = 0.65) -> list[tuple[int, float]]:
        """(chunk id, cosine distance) of the nearest chunks, closest first."""
        with self._lock:
            coll = self._coll()
            if not coll.count():
                return []
            res = coll.query(query_embeddings=self.embed([question]), n_results=min(limit, coll.count()))
        out = []
        for cid, dist in zip(res["ids"][0], res["distances"][0]):
            if dist <= max_distance:
                out.append((int(cid.split("-", 1)[1]), float(dist)))
        return out


_index: VectorIndex | None = None
_index_lock = threading.Lock()


def vector_index() -> VectorIndex | None:
    """The shared vector index, or None when RAG_VECTOR is off."""
    global _index
    if _index is not None:
        return _index
    s = get_settings()
    if not s.rag_vector:
        return None
    with _index_lock:
        if _index is None:
            path = Path(s.chroma_dir)
            _index = VectorIndex(path if path.is_absolute() else BACKEND_DIR / path, s.embedding_model)
    return _index


def set_vector_index(index: VectorIndex | None) -> None:
    """Tests: install an index with a fake embedder (None restores the default)."""
    global _index
    _index = index


def vector_status() -> dict:
    idx = vector_index()
    if idx is None:
        return {"enabled": False, "ready": False, "loading": False, "chunks": 0, "error": None,
                "model": get_settings().embedding_model}
    return {"enabled": True, "ready": idx.ready, "loading": idx.loading, "chunks": idx.count() if idx.ready else 0,
            "error": idx.error, "model": idx.model_name}


def warm_up(session_factory) -> None:
    """Background thread at startup: load the model and sync the index, so the first chat
    question doesn't wait for it."""
    idx = vector_index()
    if idx is None:
        return

    def run():
        try:
            with session_factory() as db:
                result = idx.sync(db)
            log.info("Vector index ready: %s", result)
        except Exception:  # noqa: BLE001 - already logged; keyword search keeps working
            pass

    threading.Thread(target=run, name="rag-warmup", daemon=True).start()


# --- Hybrid search ---------------------------------------------------------------------------------------------

@dataclass
class Hit:
    chunk_id: int
    document_id: int
    title: str
    category: str
    heading: str | None
    content: str
    score: float
    via: str  # "keyword", "vector" or "both"


RRF_K = 10
KEYWORD_WEIGHT = 1.0
VECTOR_WEIGHT = 1.3


def search(db: Session, question: str, limit: int = 4) -> list[Hit]:
    """Best chunks for a question: keyword and vector results merged by reciprocal-rank fusion."""
    keyword = keyword_search(db, question, limit=8)
    vector: list[tuple[int, float]] = []
    idx = vector_index()
    # Until the startup warm-up has loaded the model, answer with keyword search alone.
    if idx is not None and idx.ready and not idx.loading:
        try:
            # The embedding model reads Bangla well but Banglish poorly: add the English words.
            extra = [w for w in english_terms(question) if w not in question.lower()]
            vector = idx.search(f"{question} {' '.join(extra)}".strip(), limit=8)
        except Exception as exc:  # noqa: BLE001
            idx.error = f"{exc.__class__.__name__}: {exc}"[:300]
            log.warning("Vector search failed, using keywords only: %s", idx.error)
    # Reciprocal-rank fusion. A small k keeps rank differences meaningful on a small knowledge
    # base; matches by meaning count a little more than keyword overlap, which is noisier.
    fused: dict[int, float] = {}
    via: dict[int, set[str]] = {}
    for rank, cid in enumerate(keyword):
        fused[cid] = fused.get(cid, 0) + KEYWORD_WEIGHT / (RRF_K + rank)
        via.setdefault(cid, set()).add("keyword")
    for rank, (cid, _) in enumerate(vector):
        fused[cid] = fused.get(cid, 0) + VECTOR_WEIGHT / (RRF_K + rank)
        via.setdefault(cid, set()).add("vector")
    best = sorted(fused, key=lambda c: -fused[c])[:limit]
    if not best:
        return []
    rows = {c.id: c for c in db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.id.in_(best))).all()}
    docs = {d.id: d for d in db.scalars(select(KnowledgeDoc).where(
        KnowledgeDoc.id.in_({c.document_id for c in rows.values()}), KnowledgeDoc.is_published.is_(True))).all()}
    hits = []
    for cid in best:
        c = rows.get(cid)
        d = docs.get(c.document_id) if c else None
        if c is None or d is None:
            continue
        v = via[cid]
        hits.append(Hit(cid, d.id, d.title, d.category, c.heading, c.content, round(fused[cid], 5),
                        "both" if len(v) == 2 else next(iter(v))))
    return hits
