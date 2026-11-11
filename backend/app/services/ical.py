"""iCalendar (.ics) export of a weekly routine: one weekly-repeating event per class for the
semester, with holidays and cancelled dates excluded and one-off events for reschedules.
Works with Google Calendar, Outlook and Apple Calendar."""
from datetime import date, datetime, time, timedelta, timezone

from app.models import RoutineException
from app.models.enums import ExceptionKind
from app.schemas.routine import EntryOut, SlotOut

TZID = "Asia/Dhaka"
VTIMEZONE = [
    "BEGIN:VTIMEZONE", f"TZID:{TZID}", "BEGIN:STANDARD", "DTSTART:19700101T000000",
    "TZOFFSETFROM:+0600", "TZOFFSETTO:+0600", "TZNAME:+06", "END:STANDARD", "END:VTIMEZONE",
]


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545: lines longer than 75 octets continue on the next line after a space."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts, current = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(current) + len(b) > (75 if not parts else 74):
            parts.append(current.decode("utf-8"))
            current = b""
        current += b
    parts.append(current.decode("utf-8"))
    return "\r\n ".join(parts)


def _local(d: date, t: time) -> str:
    return f"{d:%Y%m%d}T{t:%H%M%S}"


def first_on_or_after(start: date, weekday: int) -> date:
    return start + timedelta(days=(weekday - start.weekday()) % 7)


def build_ics(*, calendar_name: str, routine_id: int, entries: list[EntryOut], slots: list[SlotOut],
              semester_start: date, semester_end: date, holidays: set[date],
              exceptions: list[RoutineException], room_codes: dict[int, str]) -> str:
    by_index = {s.index: s for s in slots}
    by_id = {s.id: s for s in slots}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SIU Smart Academic Assistant//Class Routine//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(calendar_name)}",
             f"X-WR-TIMEZONE:{TZID}", *VTIMEZONE]
    skip: dict[int, set[date]] = {}
    for x in exceptions:
        skip.setdefault(x.routine_entry_id, set()).add(x.class_date)

    for e in entries:
        start_slot, end_slot = by_index[e.start_index], by_index[e.start_index + e.span - 1]
        first = first_on_or_after(semester_start, e.day)
        if first > semester_end:
            continue
        excluded = sorted(d for d in holidays | skip.get(e.id, set()) if d.weekday() == e.day
                          and semester_start <= d <= semester_end)
        teacher = f" · {e.teacher_name}" if e.teacher_name else ""
        lines += [
            "BEGIN:VEVENT", f"UID:routine-{routine_id}-entry-{e.id}@siu-assistant", f"DTSTAMP:{stamp}",
            f"DTSTART;TZID={TZID}:{_local(first, start_slot.start)}",
            f"DTEND;TZID={TZID}:{_local(first, end_slot.end)}",
            f"RRULE:FREQ=WEEKLY;UNTIL={semester_end:%Y%m%d}T235959Z",
        ]
        if excluded:
            lines.append(f"EXDATE;TZID={TZID}:" + ",".join(_local(d, start_slot.start) for d in excluded))
        lines += [f"SUMMARY:{_esc(f'{e.course_code} {e.course_title}')}",
                  f"LOCATION:{_esc(f'Room {e.room_code}')}",
                  f"DESCRIPTION:{_esc(f'{e.section_label}{teacher}')}",
                  "END:VEVENT"]

    entry_by_id = {e.id: e for e in entries}
    for x in exceptions:
        e = entry_by_id.get(x.routine_entry_id)
        if e is None or x.kind != ExceptionKind.RESCHEDULE or not x.new_date or x.new_slot_id not in by_id:
            continue
        s = by_id[x.new_slot_id]
        end = by_index[s.index + e.span - 1]
        lines += ["BEGIN:VEVENT", f"UID:routine-{routine_id}-exception-{x.id}@siu-assistant", f"DTSTAMP:{stamp}",
                  f"DTSTART;TZID={TZID}:{_local(x.new_date, s.start)}",
                  f"DTEND;TZID={TZID}:{_local(x.new_date, end.end)}",
                  f"SUMMARY:{_esc(f'{e.course_code} {e.course_title} (rescheduled)')}",
                  f"LOCATION:{_esc('Room ' + room_codes.get(x.new_room_id, '?'))}",
                  f"DESCRIPTION:{_esc(e.section_label + (' · ' + x.reason if x.reason else ''))}",
                  "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
