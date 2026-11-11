"""Schema checks: table set, MySQL options, identifier lengths, migration round-trip."""
import os
import re
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.db.base import Base

BACKEND_DIR = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
    # people & academic
    "roles", "users", "teacher_profiles", "student_profiles", "refresh_tokens", "departments", "batches",
    "sections", "courses", "semesters", "course_offerings", "enrollments",
    # class routine
    "rooms", "time_slots", "teacher_availability", "routines", "routine_entries", "routine_exceptions",
    "routine_change_requests", "calendar_days_off",
    # exam routine
    "exam_schedules", "exam_schedule_departments", "exam_slots", "exam_entries", "exam_rooms", "seat_plans",
    "invigilator_duties", "teacher_unavailable_dates", "admit_cards",
    # question bank & AI
    "questions", "tags", "question_tags", "question_embeddings_ref", "question_bookmarks", "question_papers",
    "question_paper_items", "quiz_attempts", "quiz_answers", "study_plans", "chat_sessions", "chat_logs",
    # chatbot knowledge base (step 7)
    "kb_documents", "kb_chunks",
    # engagement & system
    "attendance_sessions", "attendance", "materials", "notices", "notifications", "audit_logs", "system_settings",
    "reminder_log",
}


def _mysql_ddl() -> str:
    dialect = mysql.dialect()
    parts = []
    for table in Base.metadata.sorted_tables:
        parts.append(str(CreateTable(table).compile(dialect=dialect)))
        for index in table.indexes:
            parts.append(str(CreateIndex(index).compile(dialect=dialect)))
    return "\n".join(parts)


def test_all_51_tables_present():
    assert set(Base.metadata.tables) == EXPECTED_TABLES
    assert len(EXPECTED_TABLES) == 51


def test_every_table_is_innodb_utf8mb4():
    for table in Base.metadata.tables.values():
        assert table.kwargs.get("mysql_engine") == "InnoDB", table.name
        assert table.kwargs.get("mysql_charset") == "utf8mb4", table.name
        assert table.kwargs.get("mysql_collate") == "utf8mb4_unicode_ci", table.name


def test_identifiers_fit_mysql_64_char_limit():
    ddl = _mysql_ddl()
    names = re.findall(r"(?:CONSTRAINT|INDEX)\s+`?(\w+)`?", ddl)
    assert names, "expected constraint/index names in DDL"
    too_long = [n for n in names if len(n) > 64]
    assert not too_long, too_long


def test_questions_have_fulltext_index():
    ddl = _mysql_ddl()
    assert "CREATE FULLTEXT INDEX ft_questions_body ON questions (body, chapter)" in ddl
    assert "CREATE FULLTEXT INDEX ft_kb_chunks_text ON kb_chunks (heading, content)" in ddl


def test_integrity_unique_keys_exist():
    """Rules the database itself must enforce for the exam module."""
    ddl = _mysql_ddl()
    assert "CONSTRAINT uq_duty_slot_teacher UNIQUE (exam_slot_id, teacher_id)" in ddl
    assert "CONSTRAINT uq_seat_room_seat UNIQUE (exam_room_id, seat_no)" in ddl
    assert "CONSTRAINT uq_seat_entry_student UNIQUE (exam_entry_id, student_id)" in ddl
    assert "CONSTRAINT uq_enrollment_student_offering UNIQUE (student_id, offering_id)" in ddl


def test_schema_sql_export_is_current_and_mariadb_safe():
    """database/schema.sql (for phpMyAdmin import) must match the migrations."""
    from scripts.export_schema import OUTPUT, render_sql

    assert OUTPUT.exists(), "run: python -m scripts.export_schema"
    expected = render_sql()
    assert OUTPUT.read_text(encoding="utf-8") == expected, "schema.sql is stale; run: python -m scripts.export_schema"
    assert "CREATE DATABASE IF NOT EXISTS `siu_assistant` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci" in expected
    assert expected.count(")ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;") == 51
    assert "CREATE FULLTEXT INDEX ft_questions_body" in expected
    assert "CREATE FULLTEXT INDEX ft_kb_chunks_text" in expected
    # MariaDB 10.4 compatibility guards.
    assert "DEFAULT (" not in expected  # expression defaults
    assert "FOREIGN_KEY_CHECKS = 0" not in expected  # crashes 10.4 during FULLTEXT build


def test_alembic_upgrade_and_downgrade_round_trip(tmp_path):
    db_file = tmp_path / "migrate.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_file.as_posix()}"}

    def alembic(*args):
        result = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR, env=env,
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr

    alembic("upgrade", "head")
    tables = set(inspect(create_engine(f"sqlite:///{db_file.as_posix()}")).get_table_names())
    assert EXPECTED_TABLES <= tables

    alembic("check")  # migration matches the models exactly (no pending autogenerate diff)

    alembic("downgrade", "base")
    tables = set(inspect(create_engine(f"sqlite:///{db_file.as_posix()}")).get_table_names())
    assert tables <= {"alembic_version"}
