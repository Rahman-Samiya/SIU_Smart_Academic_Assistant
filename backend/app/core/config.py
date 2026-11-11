"""Application settings, loaded from environment variables / .env.

Secrets (DB password, JWT secret, API keys) are never hardcoded: they come from
the environment. See `.env.example` at the repository root for every variable.
"""
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Works when started from /backend (../.env) or from the repo root (.env).
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # --- App ---
    app_name: str = "SIU Smart Academic Assistant"
    environment: str = "development"  # development | test | production
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173"  # comma-separated
    timezone: str = "Asia/Dhaka"
    # Address of the web app, printed in admit-card QR codes. Defaults to the first CORS origin.
    public_app_url: str = ""

    # --- Database: MySQL / MariaDB 10.4+ (XAMPP) ---
    # Default matches a fresh XAMPP install: root user, empty password.
    # Tests point this at SQLite (sqlite:///...).
    database_url: str = "mysql+pymysql://root:@localhost:3306/siu_assistant?charset=utf8mb4"
    db_echo: bool = False

    # --- Auth ---
    jwt_secret: str = "change_me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7

    # --- AI ---
    anthropic_api_key: str = ""
    claude_model: str = "claude-opus-5-5"
    # AI calls per user per hour (question generation, extraction, quiz explanations).
    ai_calls_per_hour: int = 30
    # --- Chatbot ---
    # Messages each user can send to the assistant per hour.
    chat_messages_per_hour: int = 60
    # Vector search over the knowledge base (ChromaDB + a multilingual sentence-transformers model).
    # Off = keyword search only (MySQL FULLTEXT). The model (~470 MB) downloads on first use.
    rag_vector: bool = True
    chroma_dir: str = "data/chroma"  # relative paths are resolved against the backend folder
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    # --- Attendance ---
    # How long a QR check-in stays open unless the teacher closes it, and how often the code
    # on screen changes (a photo of the code stops working after one more change).
    attendance_qr_minutes: int = 10
    attendance_qr_step_seconds: int = 20

    # --- Notifications by email ---
    # off = in-app only; console = write emails to the log and data/outbox.log (for demos);
    # smtp = send through the SMTP server below.
    email_backend: str = "off"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    smtp_from: str = "SIU Smart Academic Assistant <no-reply@siu.edu.bd>"

    # Reminders (exams tomorrow, today's study plan), scheduled notices and emails run in a
    # background loop inside the API process once a minute.
    background_jobs: bool = True
    # Uploaded course materials (relative paths are resolved against the backend folder).
    uploads_dir: str = "data/uploads"
    max_upload_mb: int = 20

    # --- Seed ---
    seed_demo_password: str = "Siu@12345"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def app_url(self) -> str:
        return (self.public_app_url or (self.cors_origin_list[0] if self.cors_origin_list else "http://localhost:5173")).rstrip("/")

    @property
    def email_enabled(self) -> bool:
        return self.email_backend == "console" or (self.email_backend == "smtp" and bool(self.smtp_host))

    @model_validator(mode="after")
    def _guard_production_secrets(self) -> "Settings":
        if self.is_production and (self.jwt_secret.startswith("change") or len(self.jwt_secret) < 32):
            raise ValueError("JWT_SECRET must be set to a strong random value in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
