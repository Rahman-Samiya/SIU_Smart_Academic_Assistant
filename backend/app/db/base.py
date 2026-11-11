"""Declarative base, shared column types and mixins.

Every table is created as InnoDB / utf8mb4 / utf8mb4_unicode_ci so Bangla text is
stored and sorted correctly. Column types use `with_variant` so the same models
also run on SQLite for fast unit tests.
"""
from datetime import datetime, timezone
from enum import Enum as PyEnum

from sqlalchemy import BigInteger, DateTime, Enum as SAEnum, Integer, MetaData, SmallInteger, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint names (MySQL limit: 64 chars; checked in tests).
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}

MYSQL_TABLE_KWARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}

# BIGINT on MySQL; INTEGER on SQLite so autoincrement works there.
BigId = BigInteger().with_variant(Integer(), "sqlite")
# TINYINT UNSIGNED on MySQL for small counters/codes (0-255); INTEGER on SQLite (autoincrement).
TinyInt = SmallInteger().with_variant(mysql.TINYINT(unsigned=True), "mysql").with_variant(Integer(), "sqlite")

NOW = text("CURRENT_TIMESTAMP")


def utcnow() -> datetime:
    """Naive UTC timestamp (all DATETIME columns store UTC)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def table_args(*items):
    """Combine constraints/indexes with the standard MySQL table options."""
    return (*items, dict(MYSQL_TABLE_KWARGS))


def enum_col(enum_cls: type[PyEnum]) -> SAEnum:
    """Native MySQL ENUM that stores the enum *values* (lowercase strings)."""
    return SAEnum(
        enum_cls,
        values_callable=lambda e: [m.value for m in e],
        native_enum=True,
        validate_strings=True,
        name=enum_cls.__name__.lower(),
    )


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    __table_args__ = dict(MYSQL_TABLE_KWARGS)


class IdMixin:
    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True, sort_order=-100)


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW, nullable=False, sort_order=900)


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=NOW, onupdate=utcnow, nullable=False, sort_order=901
    )
