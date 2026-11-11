"""Engine + session factory and the FastAPI `get_db` dependency."""
from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

_is_sqlite = settings.database_url.startswith("sqlite")

engine = create_engine(
    settings.database_url,
    echo=settings.db_echo,
    pool_pre_ping=True,  # survive MySQL's wait_timeout disconnects
    **({} if _is_sqlite else {"pool_recycle": 3600, "pool_size": 10, "max_overflow": 20}),
    **({"connect_args": {"check_same_thread": False}} if _is_sqlite else {}),
)

if not _is_sqlite:
    @event.listens_for(engine, "connect")
    def _utc_session(dbapi_conn, _):
        # MariaDB fills CURRENT_TIMESTAMP columns in the server's time zone (Dhaka on a local XAMPP).
        # The app writes and reads every DATETIME as UTC, so make the session UTC too. An offset
        # needs no time-zone tables, so this works on a fresh XAMPP install.
        cur = dbapi_conn.cursor()
        try:
            cur.execute("SET time_zone = '+00:00'")
        finally:
            cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
