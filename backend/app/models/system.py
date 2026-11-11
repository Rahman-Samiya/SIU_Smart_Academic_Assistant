"""Audit log and key/value system settings."""
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import NOW, BigId, Base, CreatedAtMixin, IdMixin, table_args, utcnow


class AuditLog(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = table_args(
        Index("ix_audit_logs_entity", "entity_type", "entity_id"),
        Index("ix_audit_logs_created", "created_at"),
    )

    actor_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(60))  # create / update / delete / publish / approve ...
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[int | None] = mapped_column(BigId)
    before_data: Mapped[dict | None] = mapped_column(JSON)
    after_data: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(45))


class SystemSetting(Base):
    """Admin-configurable rules: weekly off-days, attendance limit, exam slots, ..."""
    __tablename__ = "system_settings"

    setting_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    setting_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW, onupdate=utcnow)


class ReminderLog(IdMixin, CreatedAtMixin, Base):
    """One row per reminder already sent (e.g. "exam:412:2026-11-20"), so the background
    jobs never send the same reminder twice, even after a restart."""
    __tablename__ = "reminder_log"

    reminder_key: Mapped[str] = mapped_column(String(150), unique=True)
