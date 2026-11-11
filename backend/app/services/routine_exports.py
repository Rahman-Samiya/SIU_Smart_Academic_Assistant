"""Build PDF pages and .ics files from routine entries."""
from collections import defaultdict
from typing import Literal

from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CalendarDayOff, Routine, RoutineException, Semester
from app.pdf.routine_pdf import GridItem, GridPage, render_routine_pdf
from app.schemas.routine import DayOut, EntryOut, SlotOut
from app.services.ical import build_ics
from app.solver.class_routine import ClassProblem

View = Literal["section", "teacher", "room"]


def _item(e: EntryOut, view: View, conflict_ids: set[int]) -> GridItem:
    lines = {
        "section": [f"Room {e.room_code}", e.teacher_name or "Teacher not assigned"],
        "teacher": [e.section_label, f"Room {e.room_code}"],
        "room": [e.section_label, e.teacher_name or ""],
    }[view]
    return GridItem(day=e.day, start=e.start_index, span=e.span, title=e.course_code, lines=[x for x in lines if x],
                    lab=e.course_type == "lab", conflict=e.id in conflict_ids)


def pages_for(entries: list[EntryOut], view: View, *, key: int | None, semester: str,
              conflict_ids: set[int] | None = None) -> list[GridPage]:
    """One page per section / teacher / room (or just `key`)."""
    groups: dict[int, list[EntryOut]] = defaultdict(list)
    names: dict[int, str] = {}
    for e in entries:
        k = {"section": e.section_id, "teacher": e.teacher_id or 0, "room": e.room_id}[view]
        groups[k].append(e)
        names[k] = {"section": e.section_label, "teacher": e.teacher_name or "Unassigned",
                    "room": f"Room {e.room_code}"}[view]
    keys = [key] if key is not None else sorted(groups, key=lambda k: names[k])
    subtitle = {"section": "Weekly class routine", "teacher": "Teaching schedule", "room": "Room schedule"}[view]
    return [GridPage(title=names.get(k, "No classes"), subtitle=f"{semester} · {subtitle}",
                     items=[_item(e, view, conflict_ids or set()) for e in groups.get(k, [])]) for k in keys]


def pdf_response(pages: list[GridPage], days: list[DayOut], slots: list[SlotOut], semester: str,
                 filename: str) -> Response:
    data = render_routine_pdf(pages, days, slots, semester)
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def ics_response(db: Session, routine: Routine, entries: list[EntryOut], slots: list[SlotOut], p: ClassProblem,
                 *, calendar_name: str, filename: str) -> Response:
    sem = db.get(Semester, routine.semester_id)
    holidays = set(db.scalars(select(CalendarDayOff.day)).all())
    exceptions = list(db.scalars(select(RoutineException).where(
        RoutineException.routine_entry_id.in_({e.id for e in entries}))).all()) if entries else []
    text = build_ics(calendar_name=calendar_name, routine_id=routine.id, entries=entries, slots=slots,
                     semester_start=sem.start_date, semester_end=sem.end_date, holidays=holidays,
                     exceptions=exceptions, room_codes={r.id: r.code for r in p.rooms})
    return Response(content=text.encode("utf-8"), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def safe_filename(*parts: str) -> str:
    import re
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", "-".join(p for p in parts if p)).strip("-").lower()
