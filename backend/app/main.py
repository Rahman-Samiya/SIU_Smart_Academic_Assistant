"""FastAPI application entry point."""
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api.v1 import api_router
from app.core.config import get_settings
from app.db.session import get_db
from app.services.errors import ServiceError

settings = get_settings()
log = logging.getLogger("siu")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Load the chatbot's embedding model and sync its vector index in the background, so the
    # first question doesn't wait (no-op when RAG_VECTOR=false).
    from app.ai.chatbot.retrieval import warm_up
    from app.db.session import SessionLocal
    warm_up(SessionLocal)
    # Reminders, scheduled notices, closing QR check-ins and emails (no-op when BACKGROUND_JOBS=false).
    from app.services import jobs
    jobs.start(SessionLocal)
    yield
    jobs.stop()


app = FastAPI(title=settings.app_name, version="0.5.0", docs_url="/api/docs", openapi_url="/api/openapi.json",
              lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,  # refresh-token cookie
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    """422 with a readable first message plus the field details."""
    errors = exc.errors()
    first = errors[0] if errors else {}
    field = ".".join(str(p) for p in first.get("loc", [])[1:]) or "request"
    return JSONResponse(
        status_code=422,
        content={"detail": f"{field}: {first.get('msg', 'invalid value')}", "errors": jsonable(errors)},
    )


@app.exception_handler(ServiceError)
async def service_error(_: Request, exc: ServiceError) -> JSONResponse:
    """Business-rule failures from services (not found, duplicate, still in use, ...)."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(OperationalError)
async def database_down(_: Request, exc: OperationalError) -> JSONResponse:
    log.error("Database error: %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "The database is not reachable. Is MySQL running in the XAMPP Control Panel?"},
    )


def jsonable(errors: list[dict]) -> list[dict]:
    return [{k: (v if isinstance(v, (str, int, float, list, type(None))) else str(v)) for k, v in e.items()}
            for e in errors]


app.include_router(api_router, prefix=settings.api_prefix)


@app.get("/api/health", tags=["system"])
def health(db: Session = Depends(get_db)) -> dict:
    """Liveness + database connectivity check."""
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:  # noqa: BLE001 - report any DB failure as unhealthy
        database = f"error: {exc.__class__.__name__}"
    return {"status": "ok" if database == "ok" else "degraded", "database": database, "app": settings.app_name}
