"""Bulk import of students, teachers, courses and rooms from CSV/Excel.

Rows are matched on a natural key (student ID, employee code, course code, room
code): existing records are updated, new ones created. The whole file is one
transaction: if any row has an error nothing is saved, and every error is
reported with its row number. `dry_run` checks the file without saving.
"""
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Batch, Course, Department, Room, Section, StudentProfile, TeacherProfile, User
from app.schemas.admin import (
    CourseIn, ImportResult, ImportRowError, RoomIn, StudentIn, StudentPatch, TeacherIn, TeacherPatch,
)
from app.services import users as user_svc
from app.services.audit import record
from app.services.errors import ServiceError

# Columns per kind: (required, optional). Shown in templates and checked on upload.
COLUMNS: dict[str, tuple[list[str], list[str]]] = {
    "students": (["student_no", "full_name", "batch", "section", "roll_no"],
                 ["email", "full_name_bn", "phone", "password"]),
    "teachers": (["employee_code", "full_name", "email", "department", "designation"],
                 ["full_name_bn", "phone", "aliases", "max_weekly_slots", "password"]),
    "courses": (["code", "title", "department", "credit", "course_type"],
                ["weekly_classes", "lab_slot_span", "is_core"]),
    "rooms": (["code", "building", "capacity", "room_type"], ["floor", "exam_capacity", "department", "is_active"]),
}

TEMPLATE_ROWS: dict[str, list[list[str]]] = {
    "students": [["CSE52081", "Sadia Islam", "CSE-52", "A", "81", "", "সাদিয়া ইসলাম", "01700000000", ""],
                 ["CSE54081", "Rakib Hasan", "CSE-54", "B", "81", "rakib@example.com", "", "", ""]],
    "teachers": [["SIU-T-201", "Karim Uddin", "karim@siu.edu.bd", "CSE", "Lecturer", "করিম উদ্দিন", "",
                  "Karim sir; করিম স্যার", "18", ""]],
    "courses": [["CSE-401", "Artificial Intelligence", "CSE", "3", "theory", "3", "1", "yes"],
                ["CSE-402", "Artificial Intelligence Lab", "CSE", "1.5", "lab", "1", "2", "no"]],
    "rooms": [["503", "Academic Building 1", "50", "classroom", "5", "30", "", "yes"],
              ["CSE-LAB-3", "Academic Building 2", "40", "lab", "3", "0", "CSE", "yes"]],
}

TRUE = {"1", "yes", "y", "true", "t", "core", "active"}
FALSE = {"0", "no", "n", "false", "f", "", "inactive"}


class RowError(Exception):
    pass


def template_csv(kind: str) -> str:
    import csv
    import io
    required, optional = COLUMNS[kind]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(required + optional)
    w.writerows(TEMPLATE_ROWS[kind])
    return "﻿" + buf.getvalue()  # BOM so Excel opens Bangla correctly


def _bool(v: str, column: str) -> bool:
    low = (v or "").strip().lower()
    if low in TRUE:
        return True
    if low in FALSE:
        return False
    raise RowError(f"{column} must be yes or no (got '{v}').")


def _opt(row: dict[str, str], key: str) -> str | None:
    v = (row.get(key) or "").strip()
    return v or None


class Lookups:
    """Caches code → id lookups (and prepared password hashes) for one import run."""

    def __init__(self, db: Session, hashes: dict[str, str] | None = None):
        self.db = db
        self.hashes = hashes or {}
        self._depts: dict[str, int] | None = None
        self._sections: dict[tuple[str, str], int] | None = None

    def dept(self, code: str | None, required: bool = True) -> int | None:
        if self._depts is None:
            self._depts = {c: i for i, c in self.db.execute(select(Department.id, Department.code)).all()}
        if not code:
            if required:
                raise RowError("department is required.")
            return None
        did = self._depts.get(code.strip().upper())
        if did is None:
            raise RowError(f"Unknown department '{code}'. Add it first, or check the code.")
        return did

    def section(self, batch: str, name: str) -> int:
        if self._sections is None:
            rows = self.db.execute(select(Section.id, Batch.code, Section.name).join(Batch)).all()
            self._sections = {(b, n): i for i, b, n in rows}
        sid = self._sections.get((batch.strip().upper(), name.strip().upper()))
        if sid is None:
            raise RowError(f"Unknown section '{batch} {name}'. Create the batch and section first.")
        return sid


def _validation_message(exc: ValidationError) -> str:
    err = exc.errors()[0]
    field = ".".join(str(p) for p in err.get("loc", [])) or "value"
    return f"{field}: {err.get('msg', 'invalid')}"


# --- Row handlers: return "created" or "updated" -------------------------------------------------

def _student(db: Session, row: dict[str, str], lk: Lookups) -> str:
    section_id = lk.section(row["batch"], row["section"])
    existing = db.scalar(select(StudentProfile).where(StudentProfile.student_no == row["student_no"].strip().upper()))
    if existing is None:
        data = StudentIn(student_no=row["student_no"], full_name=row["full_name"], section_id=section_id,
                         roll_no=row["roll_no"], email=_opt(row, "email"), full_name_bn=_opt(row, "full_name_bn"),
                         phone=_opt(row, "phone"), password=_opt(row, "password"))
        user_svc.create_student(db, data, password_hash=lk.hashes.get(data.student_no))
        return "created"
    patch = StudentPatch(full_name=row["full_name"], section_id=section_id, roll_no=row["roll_no"],
                         **{k: _opt(row, k) for k in ("email", "full_name_bn", "phone") if _opt(row, k)})
    user_svc.update_student(db, existing.user, patch)
    return "updated"


def _teacher(db: Session, row: dict[str, str], lk: Lookups) -> str:
    dept_id = lk.dept(row["department"])
    code = row["employee_code"].strip().upper()
    fields = dict(full_name=row["full_name"], email=row["email"], department_id=dept_id,
                  designation=row["designation"], full_name_bn=_opt(row, "full_name_bn"), phone=_opt(row, "phone"),
                  aliases=_opt(row, "aliases"))
    if _opt(row, "max_weekly_slots"):
        fields["max_weekly_slots"] = row["max_weekly_slots"]
    existing = db.scalar(select(TeacherProfile).where(TeacherProfile.employee_code == code))
    if existing is None:
        data = TeacherIn(employee_code=code, password=_opt(row, "password"), **fields)
        user_svc.create_teacher(db, data, password_hash=lk.hashes.get(code))
        return "created"
    user_svc.update_teacher(db, existing.user, TeacherPatch(**{k: v for k, v in fields.items() if v is not None}))
    return "updated"


def _course(db: Session, row: dict[str, str], lk: Lookups) -> str:
    ctype = (row["course_type"] or "").strip().lower()
    data = CourseIn(code=row["code"], title=row["title"], department_id=lk.dept(row["department"]),
                    credit=row["credit"], course_type=ctype,
                    weekly_classes=_opt(row, "weekly_classes") or (1 if ctype == "lab" else 3),
                    lab_slot_span=_opt(row, "lab_slot_span") or (2 if ctype == "lab" else 1),
                    is_core=_bool(row.get("is_core", ""), "is_core"))
    values = data.model_dump()
    if values["course_type"] == "theory":
        values["lab_slot_span"] = 1
    elif not 2 <= values["lab_slot_span"] <= 3:
        raise RowError("A lab must run for 2 or 3 continuous slots (lab_slot_span).")
    existing = db.scalar(select(Course).where(Course.code == data.code))
    if existing is None:
        db.add(Course(**values))
        db.flush()
        return "created"
    for k, v in values.items():
        setattr(existing, k, v)
    db.flush()
    return "updated"


def _room(db: Session, row: dict[str, str], lk: Lookups) -> str:
    rtype = (row["room_type"] or "").strip().lower()
    data = RoomIn(code=row["code"], building=row["building"], capacity=row["capacity"], room_type=rtype,
                  floor=_opt(row, "floor") or 0, exam_capacity=_opt(row, "exam_capacity") or 0,
                  department_id=lk.dept(_opt(row, "department"), required=False),
                  is_active=_bool(row.get("is_active") or "yes", "is_active"))
    if data.exam_capacity > data.capacity:
        raise RowError("exam_capacity can't be more than capacity.")
    existing = db.scalar(select(Room).where(Room.code == data.code))
    if existing is None:
        db.add(Room(**data.model_dump()))
        db.flush()
        return "created"
    for k, v in data.model_dump().items():
        setattr(existing, k, v)
    db.flush()
    return "updated"


HANDLERS: dict[str, Callable[[Session, dict[str, str], Lookups], str]] = {
    "students": _student, "teachers": _teacher, "courses": _course, "rooms": _room,
}
KEY_COLUMN = {"students": "student_no", "teachers": "employee_code", "courses": "code", "rooms": "code"}


DRY_RUN_HASH = "!dry-run"  # never committed: dry runs always roll back


def _prepare_hashes(kind: str, rows: list[dict[str, str]], dry_run: bool) -> dict[str, str]:
    """bcrypt is slow on purpose (~0.25 s). Hash all new passwords in parallel threads
    (bcrypt releases the GIL); a dry run skips hashing entirely."""
    if kind not in ("students", "teachers"):
        return {}
    key = KEY_COLUMN[kind]
    wanted = {}
    for row in rows:
        k = (row.get(key) or "").strip().upper()
        if k:
            wanted[k] = (row.get("password") or "").strip() or k  # default password = the ID
    if dry_run:
        return {k: DRY_RUN_HASH for k in wanted}
    from concurrent.futures import ThreadPoolExecutor

    from app.core.security import hash_password
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(wanted, pool.map(hash_password, wanted.values())))


def run_import(db: Session, kind: str, rows: list[dict[str, str]], *, actor: User, filename: str,
               dry_run: bool, request: Any = None) -> ImportResult:
    if kind not in HANDLERS:
        raise ServiceError(f"Unknown import type '{kind}'.", status_code=404)
    required, _ = COLUMNS[kind]
    missing = [c for c in required if rows and c not in rows[0]]
    if missing:
        raise ServiceError(f"Missing column(s): {', '.join(missing)}. Download the template to see the format.",
                           status_code=422)

    handler, lk = HANDLERS[kind], Lookups(db, _prepare_hashes(kind, rows, dry_run))
    errors: list[ImportRowError] = []
    created = updated = 0
    seen: dict[str, int] = {}
    for i, row in enumerate(rows, start=2):  # row 1 is the header
        key = (row.get(KEY_COLUMN[kind]) or "").strip().upper()
        if key and key in seen:
            errors.append(ImportRowError(row=i, message=f"{key} also appears on row {seen[key]}."))
            continue
        seen[key] = i
        blank = [c for c in required if not (row.get(c) or "").strip()]
        if blank:
            errors.append(ImportRowError(row=i, message=f"Empty required column(s): {', '.join(blank)}."))
            continue
        try:
            result = handler(db, row, lk)
        except ValidationError as exc:
            errors.append(ImportRowError(row=i, message=_validation_message(exc)))
            continue
        except (RowError, ServiceError) as exc:
            errors.append(ImportRowError(row=i, message=str(exc)))
            continue
        if result == "created":
            created += 1
        else:
            updated += 1

    committed = False
    if errors or dry_run:
        db.rollback()
    else:
        record(db, actor, "import", kind, None, request=request,
               after={"file": filename, "rows": len(rows), "created": created, "updated": updated})
        db.commit()
        committed = True
    return ImportResult(kind=kind, dry_run=dry_run, total_rows=len(rows), created=created, updated=updated,
                        errors=errors[:200], committed=committed)
