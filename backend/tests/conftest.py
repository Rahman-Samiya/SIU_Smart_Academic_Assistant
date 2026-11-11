"""Shared fixtures. Unit tests run on SQLite; the schema is MySQL-first but portable."""
import os
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
# Make sure importing app.db.session never tries to reach MySQL during tests.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
# Keyword search only; the vector index is tested with a fake embedder (test_chat_rag.py).
os.environ["RAG_VECTOR"] = "false"
# No background thread in tests (jobs are run by hand), no emails, and uploads go to a temp folder.
os.environ["BACKGROUND_JOBS"] = "false"
os.environ["EMAIL_BACKEND"] = "off"
os.environ["UPLOADS_DIR"] = tempfile.mkdtemp(prefix="siu-uploads-")

import app.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402


def _sqlite_engine(url: str):
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):  # SQLite ignores foreign keys unless asked
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return engine


@pytest.fixture()
def db(tmp_path) -> Session:
    engine = _sqlite_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


# --- API fixtures: one seeded in-memory DB per test module -----------------

@pytest.fixture(scope="module")
def session_factory():
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.seed.runner import run as seed
    from helpers import PASSWORD

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        seed(db, password=PASSWORD)
    yield factory
    engine.dispose()


@pytest.fixture()
def client(session_factory):
    from fastapi.testclient import TestClient

    from app.core.rate_limit import login_by_account, login_by_ip
    from app.db.session import get_db
    from app.main import app

    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    login_by_account.reset()
    login_by_ip.reset()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
