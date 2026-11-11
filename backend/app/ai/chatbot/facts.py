"""Live data for each chatbot intent, scoped to the signed-in user.

Every function returns `Facts` blocks: a title, data lines and links to the pages that show the
same thing. Nothing here calls the AI: the blocks are the grounding Claude writes the reply from,
and (with no API key) they are the reply itself.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import cached_property

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.chatbot import retrieval
from app.ai.chatbot.intents import Entities
from app.ai.chatbot.phrases import WEEKDAY, WEEKDAY_FULL_EN, fmt_date, fmt_span, fmt_time, num, t, when
from app.models import (
    AdmitCard, CalendarDayOff, Course, CourseOffering, ExamEntry, ExamRoom, ExamSchedule, ExamSlot, Room,
    RoutineException, SeatPlan, Section, TeacherProfile, User,
)
from app.models.enums import ChatLang, DutyRole, ExceptionKind, RoleName
from app.services import routines as rsvc
from app.services.academic import current_semester
from app.services.exam_exports import teacher_duty_rows
from app.services.exams import published_schedules
from app.services.notices import visible_notices
from app.solver.class_routine import load_problem

MAX_LINES = 12


@dataclass
class Source:
    kind: str  # page | doc | notice
    label: str
    link: str | None = None
    doc_id: int | None = None
    snippet: str | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class Facts:
    intent: str
    title: str
    lines: list[str] = field(default_factory=list)
    note: str | None = None
    empty: str | None = None  # shown instead of lines when nothing matched
    sources: list[Source] = field(default_factory=list)
    found: bool = True  # False: the question couldn't be answered from data or documents
    hits: list = field(default_factory=list)  # knowledge-base hits (retrieval.Hit), for the no-AI reply

    def text(self) -> str:
        """Plain block: used in the Claude prompt and as the no-AI reply. With nothing found,
        the 'empty' sentence already says what was looked for, so the title is left out."""
        out = [f"**{self.title}**"] if self.title and self.lines else []
        if self.lines:
            shown = self.lines[:MAX_LINES]
            out += [f"- {line}" for line in shown]
            if len(self.lines) > MAX_LINES:
                out.append(f"- … (+{len(self.lines) - MAX_LINES})")
        elif self.empty:
            out.append(self.empty[:1].upper() + self.empty[1:])
        if self.note:
            out.append(self.note)
        return "\n".join(out)


PAGES = {
    "student": {"routine": ("Class routine", "/student/routine"), "exams": ("Exams & seat", "/student/exams"),
                "weak": ("Weak topics", "/student/weak-topics"), "quiz": ("Practice quiz", "/student/quiz"),
                "attendance": ("Attendance", "/student/attendance")},
    "teacher": {"routine": ("My routine", "/teacher/routine"), "duty": ("Exam duty", "/teacher/exam-duty"),
                "attendance": ("Attendance", "/teacher/attendance")},
    "admin": {"routine": ("Class routine", "/admin/class-routine"), "exams": ("Exam routine", "/admin/exam-routine"),
              "duty": ("Seat plan & duty", "/admin/seat-plan"), "attendance": ("Reports", "/admin/reports")},
}


def page(role: str, key: str) -> list[Source]:
    label, link = PAGES.get(role, {}).get(key, (None, None))
    return [Source("page", label, link)] if label else []


class Ctx:
    """Everything a lookup needs about the asker, loaded once per question."""

    def __init__(self, db: Session, user: User, lang: ChatLang, now: datetime):
        self.db = db
        self.user = user
        self.role = user.role_name
        self.lang = lang
        self.now = now
        self.today = now.date()

    def t(self, key: str, **kw) -> str:
        return t(key, self.lang, **kw)

    def when(self, d: date) -> str:
        return when(d, self.today, self.lang)

    @cached_property
    def semester(self):
        return current_semester(self.db)

    @cached_property
    def problem(self):
        return load_problem(self.db, self.semester.id) if self.semester else None

    @cached_property
    def routine(self):
        return rsvc.published_routine(self.db, self.semester.id) if self.semester else None

    @cached_property
    def rooms(self) -> dict[int, Room]:
        return {r.id: r for r in self.db.scalars(select(Room).where(Room.is_active.is_(True))).all()}

    @cached_property
    def holidays(self) -> dict[date, str]:
        return {d.day: d.title for d in self.db.scalars(select(CalendarDayOff)).all()}

    @cached_property
    def my_offerings(self) -> set[int]:
        if not self.semester:
            return set()
        if self.role == RoleName.STUDENT:
            return rsvc.student_offering_ids(self.db, self.user.id, self.semester.id)
        if self.role == RoleName.TEACHER:
            return rsvc.teacher_offering_ids(self.db, self.user.id, self.semester.id)
        return set()

    @cached_property
    def schedules(self) -> list[ExamSchedule]:
        return published_schedules(self.db, self.semester.id if self.semester else None)

    def room_text(self, room_id: int | None, *, building: bool = True) -> str:
        r = self.rooms.get(room_id) if room_id else None
        if r is None:
            return "?"
        label = self.t("room", code=r.code)
        return f"{label}, {r.building}" if building else label

    def day_closed(self, d: date) -> str | None:
        """Why there are no classes on a day (holiday / weekly off), or None."""
        if d in self.holidays:
            return self.holidays[d]
        p = self.problem
        if p is not None and d.weekday() not in p.days:
            return self.t("weekly_off_word")
        return None


# --- Class routine ---------------------------------------------------------------------------------------------

@dataclass
class Meeting:
    day: date
    start: time
    end: time
    offering_id: int
    room_id: int
    note: str | None = None


def _offerings_for(ctx: Ctx, e: Entities) -> set[int] | None:
    """Offerings a class question is about; None means 'ask the admin to be specific'."""
    p = ctx.problem
    ids = set(ctx.my_offerings) if ctx.role != RoleName.ADMIN else set(p.offering_by_id)
    if e.courses:
        ids = {o for o in ids if p.offering_by_id[o].course_code in e.courses}
        if not ids and ctx.role != RoleName.ADMIN:  # not their course: show every section of it
            ids = {o.id for o in p.offerings if o.course_code in e.courses}
    if e.teachers:
        ids = {o for o in ids if p.offering_by_id[o].teacher_id in e.teachers}
    if ctx.role == RoleName.ADMIN and not (e.courses or e.teachers):
        return None
    return ids


def meetings_on(ctx: Ctx, d: date, offering_ids: set[int]) -> tuple[list[Meeting], list[str]]:
    """Classes actually held on a date (weekly routine, minus cancellations, plus make-ups),
    and lines for the cancelled or moved ones."""
    p, routine = ctx.problem, ctx.routine
    slots = p.slots
    out: list[Meeting] = []
    entries = {e.id: e for e in routine.entries}
    changes = ctx.db.scalars(select(RoutineException).where(
        RoutineException.routine_entry_id.in_([e.id for e in routine.entries if e.offering_id in offering_ids]),
        (RoutineException.class_date == d) | (RoutineException.new_date == d))).all()
    moved_in = {x.routine_entry_id: x for x in changes if x.kind == ExceptionKind.RESCHEDULE and x.new_date == d}
    for a, eid in rsvc._busy_on(ctx.db, routine, p, d):
        if a.offering_id not in offering_ids or a.start < 0:
            continue
        note = None
        if eid in moved_in:
            note = ctx.t("moved_from", day=fmt_date(moved_in[eid].class_date, ctx.lang))
        out.append(Meeting(d, slots[a.start].start, slots[min(a.start + a.span, len(slots)) - 1].end, a.offering_id,
                           a.room_id, note))
    out.sort(key=lambda m: m.start)
    gone = []
    slot_by_id = {s.id: s for s in slots}
    for x in changes:
        if x.class_date != d or x.routine_entry_id not in entries:
            continue
        o = p.offering_by_id.get(entries[x.routine_entry_id].offering_id)
        e = entries[x.routine_entry_id]
        start = slot_by_id.get(e.start_slot_id)
        what = f"{o.course_code if o else '?'} {fmt_time(start.start, ctx.lang) if start else ''}".strip()
        if x.kind == ExceptionKind.CANCEL:
            gone.append(f"{ctx.t('cancelled')}: {what}" + (f" ({x.reason})" if x.reason else ""))
        elif x.new_date:
            ns = slot_by_id.get(x.new_slot_id)
            span = fmt_span(ns.start, ns.end, ctx.lang) if ns else ""
            gone.append(f"{what}: {ctx.t('moved_to', day=fmt_date(x.new_date, ctx.lang), span=span)}")
    return out, gone


def meeting_line(ctx: Ctx, m: Meeting, *, with_day: bool = False) -> str:
    o = ctx.problem.offering_by_id[m.offering_id]
    parts = [(fmt_date(m.day, ctx.lang) + " " if with_day else "") + fmt_span(m.start, m.end, ctx.lang),
             f"{o.course_code} {o.course_title}", ctx.room_text(m.room_id)]
    if ctx.role == RoleName.STUDENT:
        parts.append(o.teacher_name or ctx.t("not_assigned"))
    elif ctx.role == RoleName.TEACHER:
        parts.append(ctx.t("section", label=o.section_label))
    else:
        parts.append(f"{ctx.t('section', label=o.section_label)}, {o.teacher_name or ctx.t('not_assigned')}")
    line = " · ".join(parts)
    if m.note:
        line += f" ({m.note})"
    if m.day == ctx.today and m.start <= ctx.now.time() < m.end:
        line += f" — {ctx.t('now_running')}"
    return line


def _routine_ready(ctx: Ctx, intent: str) -> Facts | None:
    if ctx.semester is None:
        return Facts(intent, "", empty=ctx.t("no_semester"))
    if ctx.routine is None:
        return Facts(intent, "", empty=ctx.t("routine_unpublished", semester=ctx.semester.name),
                     sources=page(ctx.role, "routine"))
    return None


def class_schedule(ctx: Ctx, e: Entities) -> Facts:
    if (blocked := _routine_ready(ctx, "class_schedule")) is not None:
        return blocked
    offs = _offerings_for(ctx, e)
    if offs is None:
        return Facts("class_schedule", "", empty=ctx.t("admin_name_course"), sources=page(ctx.role, "routine"))
    course_label = ", ".join(e.courses) if e.courses else None
    if e.week and not e.day:
        return _week(ctx, offs, course_label)
    d = e.day or ctx.today
    title = (ctx.t("classes_title_course", course=course_label, when=ctx.when(d)) if course_label
             else ctx.t("classes_title", when=ctx.when(d)))
    sem = ctx.semester
    if not (sem.start_date <= d <= sem.end_date):
        return Facts("class_schedule", title, empty=ctx.t(
            "outside_semester", when=ctx.when(d), semester=sem.name, start=fmt_date(sem.start_date, ctx.lang),
            end=fmt_date(sem.end_date, ctx.lang)), sources=page(ctx.role, "routine"))
    if d in ctx.holidays:
        return Facts("class_schedule", title, empty=ctx.t("holiday", when=ctx.when(d), title=ctx.holidays[d]),
                     sources=page(ctx.role, "routine"))
    if d.weekday() not in ctx.problem.days:
        return Facts("class_schedule", title, empty=ctx.t("weekly_off", when=ctx.when(d)),
                     sources=page(ctx.role, "routine"))
    meetings, gone = meetings_on(ctx, d, offs)
    return Facts("class_schedule", title, [meeting_line(ctx, m) for m in meetings],
                 note="\n".join(gone) or None, empty=ctx.t("no_classes", when=ctx.when(d)),
                 sources=page(ctx.role, "routine"))


def _week(ctx: Ctx, offs: set[int], course_label: str | None) -> Facts:
    p = ctx.problem
    by_day: dict[int, list] = defaultdict(list)
    for entry in ctx.routine.entries:
        if entry.offering_id in offs:
            by_day[entry.day_of_week].append(entry)
    slot_index = {s.id: s.index for s in p.slots}
    lines = []
    for wd in rsvc.WEEK_ORDER:
        if wd not in p.days or not by_day[wd]:
            continue
        items = []
        for entry in sorted(by_day[wd], key=lambda x: slot_index.get(x.start_slot_id, 0)):
            i = slot_index.get(entry.start_slot_id, 0)
            s, end = p.slots[i], p.slots[min(i + entry.slot_span, len(p.slots)) - 1]
            o = p.offering_by_id[entry.offering_id]
            room = ctx.rooms.get(entry.room_id)
            extra = f" {o.section_label}" if ctx.role != RoleName.STUDENT else ""
            items.append(f"{fmt_span(s.start, end.end, ctx.lang)} {o.course_code}{extra} ({room.code if room else '?'})")
        day_name = WEEKDAY_FULL_EN[wd] if ctx.lang == ChatLang.EN else WEEKDAY[ctx.lang][wd]
        lines.append(f"{day_name}: " + "; ".join(items))
    title = (ctx.t("week_title_course", course=course_label) if course_label
             else ctx.t("week_title", semester=ctx.semester.name))
    return Facts("class_schedule", title, lines, empty=ctx.t("no_week_classes"), sources=page(ctx.role, "routine"))


def next_class(ctx: Ctx, e: Entities) -> Facts:
    if (blocked := _routine_ready(ctx, "next_class")) is not None:
        return blocked
    offs = _offerings_for(ctx, e)
    if offs is None:
        return Facts("next_class", "", empty=ctx.t("admin_name_course"), sources=page(ctx.role, "routine"))
    sem = ctx.semester
    lines: list[str] = []
    for offset in range(15):
        d = ctx.today + timedelta(days=offset)
        if d > sem.end_date:
            break
        if d < sem.start_date or ctx.day_closed(d):
            continue
        meetings, _ = meetings_on(ctx, d, offs)
        now_t = ctx.now.time()
        running = [m for m in meetings if offset == 0 and m.start <= now_t < m.end]
        upcoming = [m for m in meetings if offset > 0 or m.start > now_t]
        lines = [meeting_line(ctx, m, with_day=True) for m in running]
        if upcoming:
            lines.append(meeting_line(ctx, upcoming[0], with_day=True))
            break
    return Facts("next_class", ctx.t("next_title"), lines, empty=ctx.t("no_next"), sources=page(ctx.role, "routine"))


# --- Exams -----------------------------------------------------------------------------------------------------

@dataclass
class ExamRow:
    schedule: ExamSchedule
    code: str
    title: str
    day: date
    start: time
    end: time
    room_id: int | None = None
    seat: int | None = None
    rooms: list[str] = field(default_factory=list)


def _student_exam_rows(ctx: Ctx) -> list[ExamRow]:
    out = []
    for s in ctx.schedules:
        for code, title, d, a, b, rid, seat in ctx.db.execute(
                select(Course.code, Course.title, ExamSlot.exam_date, ExamSlot.start_time, ExamSlot.end_time,
                       ExamRoom.room_id, SeatPlan.seat_no)
                .join(ExamEntry, ExamEntry.id == SeatPlan.exam_entry_id)
                .join(ExamSlot, ExamSlot.id == ExamEntry.exam_slot_id)
                .join(Course, Course.id == ExamEntry.course_id)
                .join(ExamRoom, ExamRoom.id == SeatPlan.exam_room_id)
                .where(ExamEntry.schedule_id == s.id, SeatPlan.student_id == ctx.user.id)).all():
            out.append(ExamRow(s, code, title, d, a, b, rid, seat))
    return sorted(out, key=lambda r: (r.day, r.start))


def _course_exam_rows(ctx: Ctx, course_ids: set[int] | None) -> list[ExamRow]:
    out = []
    for s in ctx.schedules:
        stmt = (select(ExamEntry.id, Course.code, Course.title, ExamSlot.exam_date, ExamSlot.start_time,
                       ExamSlot.end_time)
                .join(ExamSlot, ExamSlot.id == ExamEntry.exam_slot_id).join(Course, Course.id == ExamEntry.course_id)
                .where(ExamEntry.schedule_id == s.id))
        if course_ids is not None:
            stmt = stmt.where(ExamEntry.course_id.in_(course_ids))
        rows = ctx.db.execute(stmt).all()
        rooms = defaultdict(list)
        for eid, code in ctx.db.execute(select(ExamRoom.exam_entry_id, Room.code).join(Room, Room.id == ExamRoom.room_id)
                                        .where(ExamRoom.exam_entry_id.in_([r[0] for r in rows]))).all():
            rooms[eid].append(code)
        out += [ExamRow(s, code, title, d, a, b, rooms=sorted(rooms[eid])) for eid, code, title, d, a, b in rows]
    return sorted(out, key=lambda r: (r.day, r.start, r.code))


def _course_ids(ctx: Ctx, codes: list[str]) -> set[int]:
    return set(ctx.db.scalars(select(Course.id).where(Course.code.in_(codes))).all()) if codes else set()


def _filter_exams(ctx: Ctx, rows: list[ExamRow], e: Entities) -> list[ExamRow]:
    if e.courses:
        rows = [r for r in rows if r.code in e.courses]
    if e.exam_type:
        rows = [r for r in rows if r.schedule.exam_type.value == e.exam_type]
    if e.day:
        rows = [r for r in rows if r.day == e.day]
    elif e.week:
        rows = [r for r in rows if ctx.today <= r.day < ctx.today + timedelta(days=7)]
    elif not e.courses:
        rows = [r for r in rows if r.day >= ctx.today]
    return rows


def exam_line(ctx: Ctx, r: ExamRow, *, seat: bool) -> str:
    parts = [f"{r.code} {r.title}", fmt_date(r.day, ctx.lang), fmt_span(r.start, r.end, ctx.lang)]
    if r.room_id:
        room = ctx.rooms.get(r.room_id)
        where = ctx.room_text(r.room_id)
        if room is not None:
            where += f" ({ctx.t('floor', n=num(room.floor, ctx.lang))})"
        parts.append(where)
        if seat and r.seat is not None:
            parts.append(ctx.t("seat", n=num(r.seat, ctx.lang)))
    elif r.rooms:
        parts.append(", ".join(r.rooms))
    return " · ".join(parts)


def exam_schedule(ctx: Ctx, e: Entities) -> Facts:
    if not ctx.schedules:
        return Facts("exam_schedule", "", empty=ctx.t("no_exam_routine"), sources=page(ctx.role, "exams"))
    if e.day:
        title = ctx.t("exams_title_day", when=ctx.when(e.day))
    elif e.courses:
        title = ctx.t("exams_title_course", course=", ".join(e.courses))
    else:
        title = ctx.t("exams_title") if ctx.role == RoleName.STUDENT else (
            ctx.t("teacher_exams_title") if ctx.role == RoleName.TEACHER else ctx.t("schedules_title"))
    if ctx.role == RoleName.STUDENT:
        all_rows = _student_exam_rows(ctx)
        rows = _filter_exams(ctx, all_rows, e)
        if not rows and e.courses:  # a course they don't sit: show its date anyway
            rows = _filter_exams(ctx, _course_exam_rows(ctx, _course_ids(ctx, e.courses)), e)
        empty = ctx.t("exams_done") if (all_rows and not e.day and not e.courses) else ctx.t("no_exams")
        return Facts("exam_schedule", title, [exam_line(ctx, r, seat=True) for r in rows], empty=empty,
                     sources=page(ctx.role, "exams"))
    if ctx.role == RoleName.TEACHER and not e.courses:
        mine = set(ctx.db.scalars(select(CourseOffering.course_id).where(
            CourseOffering.id.in_(ctx.my_offerings))).all()) if ctx.my_offerings else set()
        rows = _filter_exams(ctx, _course_exam_rows(ctx, mine), e)
        return Facts("exam_schedule", title, [exam_line(ctx, r, seat=False) for r in rows], empty=ctx.t("no_exams"),
                     sources=page(ctx.role, "duty"))
    if e.courses or e.day:
        rows = _filter_exams(ctx, _course_exam_rows(ctx, _course_ids(ctx, e.courses) if e.courses else None), e)
        return Facts("exam_schedule", title, [exam_line(ctx, r, seat=False) for r in rows], empty=ctx.t("no_exams"),
                     sources=page(ctx.role, "exams"))
    lines = []
    for s in ctx.schedules:
        n = ctx.db.query(ExamEntry).filter(ExamEntry.schedule_id == s.id).count()
        lines.append(ctx.t("schedule_line", title=s.title, start=fmt_date(s.start_date, ctx.lang),
                           end=fmt_date(s.end_date, ctx.lang), n=num(n, ctx.lang)))
    return Facts("exam_schedule", title, lines, sources=page(ctx.role, "exams"))


def exam_seat(ctx: Ctx, e: Entities) -> Facts:
    if ctx.role == RoleName.TEACHER:
        return Facts("exam_seat", "", empty=ctx.t("seat_teacher"), sources=page(ctx.role, "duty"))
    if ctx.role != RoleName.STUDENT:
        return Facts("exam_seat", "", empty=ctx.t("seat_students_only"), sources=page(ctx.role, "duty"))
    if not ctx.schedules:
        return Facts("exam_seat", "", empty=ctx.t("no_exam_routine"), sources=page(ctx.role, "exams"))
    all_rows = _student_exam_rows(ctx)
    rows = _filter_exams(ctx, all_rows, e)
    note = None
    if not (e.courses or e.day or e.week) and len(rows) > 1:
        note = ctx.t("seat_more", n=num(len(rows) - 1, ctx.lang))
        rows = rows[:1]
    cards = {s: ctx.db.scalar(select(AdmitCard.serial_no).where(AdmitCard.schedule_id == s.id,
                                                                AdmitCard.student_id == ctx.user.id))
             for s in {r.schedule for r in rows}}
    serials = [c for c in cards.values() if c]
    if serials:
        note = "\n".join(filter(None, [note, ctx.t("admit_card", serial=", ".join(serials))]))
    empty = ctx.t("exams_done") if (all_rows and not rows and not e.day and not e.courses) else ctx.t("no_exams")
    return Facts("exam_seat", ctx.t("seat_title"), [exam_line(ctx, r, seat=True) for r in rows], note=note,
                 empty=empty, sources=page(ctx.role, "exams"))


def invigilation(ctx: Ctx, e: Entities) -> Facts:
    teacher_id = ctx.user.id if ctx.role == RoleName.TEACHER else None
    if ctx.role == RoleName.ADMIN and e.teachers:
        teacher_id = e.teachers[0]
    if teacher_id is None:
        key = "duties_admin" if ctx.role == RoleName.ADMIN else "duties_teachers_only"
        return Facts("invigilation", "", empty=ctx.t(key), sources=page(ctx.role, "duty" if ctx.role == RoleName.ADMIN else "exams"))
    if teacher_id == ctx.user.id:
        title = ctx.t("duties_title")
    else:
        name = ctx.db.scalar(select(User.full_name).where(User.id == teacher_id)) or "?"
        title = ctx.t("duties_title_of", name=name)
    if not ctx.schedules:
        return Facts("invigilation", title, empty=ctx.t("no_exam_routine"), sources=page(ctx.role, "duty"))
    lines = []
    for schedule, slot, room, d, courses, others in teacher_duty_rows(ctx.db, teacher_id, ctx.schedules):
        if e.day and slot.exam_date != e.day:
            continue
        if e.week and not e.day and not (ctx.today <= slot.exam_date < ctx.today + timedelta(days=7)):
            continue
        if not e.day and slot.exam_date < ctx.today:
            continue
        role = ctx.t("chief") if d.duty_role == DutyRole.CHIEF else ctx.t("assistant")
        parts = [fmt_date(slot.exam_date, ctx.lang), fmt_span(slot.start_time, slot.end_time, ctx.lang),
                 f"{ctx.t('room', code=room.code)}, {room.building}", role, ", ".join(f"{c} ({num(n, ctx.lang)})" for c, n in courses)]
        if others:
            parts.append(ctx.t("with_people", names=", ".join(others)))
        lines.append(" · ".join(parts))
    return Facts("invigilation", title, lines, empty=ctx.t("no_duties"), sources=page(ctx.role, "duty"))


# --- Rooms -----------------------------------------------------------------------------------------------------

def _exam_rooms_on(ctx: Ctx, d: date) -> list[tuple[time, time, int, str]]:
    """(start, end, room id, course code) for published exams on a date."""
    if not ctx.schedules:
        return []
    return list(ctx.db.execute(
        select(ExamSlot.start_time, ExamSlot.end_time, ExamRoom.room_id, Course.code)
        .join(ExamEntry, ExamEntry.exam_slot_id == ExamSlot.id).join(ExamRoom, ExamRoom.exam_entry_id == ExamEntry.id)
        .join(Course, Course.id == ExamEntry.course_id)
        .where(ExamSlot.exam_date == d, ExamSlot.schedule_id.in_([s.id for s in ctx.schedules]))).all())


def _busy_rooms(ctx: Ctx, d: date, start: time, end: time) -> dict[int, str]:
    """room id -> what's in it during [start, end) on a date."""
    busy: dict[int, list[str]] = defaultdict(list)
    if ctx.routine is not None and ctx.problem is not None:
        p = ctx.problem
        for a, _ in rsvc._busy_on(ctx.db, ctx.routine, p, d):
            if a.start < 0:
                continue
            a_start, a_end = p.slots[a.start].start, p.slots[min(a.start + a.span, len(p.slots)) - 1].end
            if a_start < end and start < a_end:
                o = p.offering_by_id.get(a.offering_id)
                busy[a.room_id].append(f"{o.course_code} {o.section_label}" if o else "class")
    exams = defaultdict(list)
    for a, b, rid, code in _exam_rooms_on(ctx, d):
        if a < end and start < b:
            exams[rid].append(code)
    for rid, codes in exams.items():
        busy[rid].append(ctx.t("exam_in_room", courses=", ".join(sorted(set(codes)))))
    return {rid: "; ".join(v) for rid, v in busy.items()}


def _candidate_rooms(ctx: Ctx, e: Entities) -> list[Room]:
    rooms = list(ctx.rooms.values())
    if e.rooms:
        return [r for r in rooms if r.code in e.rooms]
    if e.lab:
        return [r for r in rooms if r.room_type.value == "lab"]
    return [r for r in rooms if r.room_type.value != "lab"]


def _room_brief(ctx: Ctx, r: Room) -> str:
    return f"{r.code} ({ctx.t('seats', n=num(r.capacity, ctx.lang))}, {r.building}, {ctx.t('floor', n=num(r.floor, ctx.lang))})"


def free_room(ctx: Ctx, e: Entities) -> Facts:
    d = e.day or ctx.today
    # A time if one was asked; "now" when no day was named; otherwise the whole day by slot.
    at = e.at or (ctx.now.time() if d == ctx.today and (e.now or not e.day) else None)
    rooms = sorted(_candidate_rooms(ctx, e), key=lambda r: (r.room_type.value == "hall", r.code))
    srcs = page(ctx.role, "routine")
    closed = ctx.day_closed(d) if ctx.problem else None
    if closed:
        return Facts("free_room", "", empty=ctx.t("campus_closed", when=ctx.when(d), why=closed), sources=srcs)
    note = ctx.t("rooms_no_routine") if ctx.routine is None else None
    slots = ctx.problem.slots if ctx.problem else []
    if at is not None:
        slot = next((s for s in slots if s.start <= at < s.end), None)
        if slot is None and slots and slots[0].start > at and d == ctx.today and not e.at:
            slot = slots[0]  # early morning "now": the first class slot
        if slot is None:
            first, last = (slots[0].start, slots[-1].end) if slots else (time(9), time(17))
            busy = _busy_rooms(ctx, d, at, (datetime.combine(d, at) + timedelta(minutes=1)).time())
            free = [r for r in rooms if r.id not in busy]
            return Facts("free_room", ctx.t("free_title", when=ctx.when(d), span=fmt_time(at, ctx.lang)),
                         [_room_brief(ctx, r) for r in free],
                         note="\n".join(filter(None, [ctx.t("no_slot_at", time=fmt_time(at, ctx.lang),
                                                            first=fmt_time(first, ctx.lang), last=fmt_time(last, ctx.lang)), note])),
                         empty=ctx.t("no_free"), sources=srcs)
        busy = _busy_rooms(ctx, d, slot.start, slot.end)
        span = fmt_span(slot.start, slot.end, ctx.lang)
        if e.rooms:
            lines = [ctx.t("room_busy", room=r.code, when=ctx.when(d), span=span, what=busy[r.id]) if r.id in busy
                     else ctx.t("room_free", room=r.code, when=ctx.when(d), span=span) for r in rooms]
            return Facts("free_room", "", lines, note=note, sources=srcs)
        free = [r for r in rooms if r.id not in busy]
        return Facts("free_room", ctx.t("free_title", when=ctx.when(d), span=span),
                     [_room_brief(ctx, r) for r in free], note=note, empty=ctx.t("no_free"), sources=srcs)
    # A whole day: per slot.
    lines = []
    for s in slots:
        busy = _busy_rooms(ctx, d, s.start, s.end)
        span = fmt_span(s.start, s.end, ctx.lang)
        if e.rooms:
            lines += [f"{span}: {r.code} — " + (busy[r.id] if r.id in busy else ctx.t("free")) for r in rooms]
            continue
        free = [r.code for r in rooms if r.id not in busy]
        shown = ", ".join(free[:8]) or ctx.t("none")
        if len(free) > 8:
            shown += f" {ctx.t('and_more', n=num(len(free) - 8, ctx.lang))}"
        lines.append(f"{span}: {shown}")
    title = (ctx.t("room_day_title", room=", ".join(e.rooms), when=ctx.when(d)) if e.rooms
             else ctx.t("free_day_title", when=ctx.when(d)))
    return Facts("free_room", title, lines, note=note, sources=srcs)


# --- Courses and teachers ------------------------------------------------------------------------------------------

def course_teacher(ctx: Ctx, e: Entities) -> Facts:
    if not e.courses and e.teachers:
        return _teacher_profile(ctx, e.teachers[0])
    if not e.courses:
        return Facts("course_teacher", "", empty=ctx.t("which_course"), found=False)
    if ctx.semester is None:
        return Facts("course_teacher", "", empty=ctx.t("no_semester"))
    lines = []
    for code in e.courses:
        rows = ctx.db.execute(
            select(CourseOffering.id, Section, User.full_name, User.email, TeacherProfile.designation)
            .join(Course, Course.id == CourseOffering.course_id).join(Section, Section.id == CourseOffering.section_id)
            .outerjoin(TeacherProfile, TeacherProfile.user_id == CourseOffering.teacher_id)
            .outerjoin(User, User.id == TeacherProfile.user_id)
            .where(Course.code == code, CourseOffering.semester_id == ctx.semester.id)).all()
        title = ctx.db.scalar(select(Course.title).where(Course.code == code)) or ""
        if not rows:
            lines.append(ctx.t("no_offering", course=f"{code} {title}".strip()))
            continue
        mine = [r for r in rows if r[0] in ctx.my_offerings]
        for oid, section, name, email, designation in (mine or rows):
            who = f"{name}, {designation} ({email})" if name else ctx.t("not_assigned")
            tag = f" — {ctx.t('your_section')}" if oid in ctx.my_offerings and ctx.role == RoleName.STUDENT else ""
            lines.append(f"{code} {title} · {ctx.t('section', label=section.label)}: {who}{tag}")
    return Facts("course_teacher", ctx.t("teacher_title", course=", ".join(e.courses)), lines)


def _teacher_profile(ctx: Ctx, teacher_id: int) -> Facts:
    u = ctx.db.get(User, teacher_id)
    tp = u.teacher_profile if u else None
    if u is None or tp is None:
        return Facts("course_teacher", "", empty=ctx.t("which_course"), found=False)
    lines = [f"{u.full_name}, {tp.designation} · {u.email}" + (f" · {u.phone}" if u.phone else "")]
    if ctx.semester:
        rows = ctx.db.execute(select(Course.code, Section).select_from(CourseOffering)
                              .join(Course, Course.id == CourseOffering.course_id)
                              .join(Section, Section.id == CourseOffering.section_id)
                              .where(CourseOffering.teacher_id == teacher_id,
                                     CourseOffering.semester_id == ctx.semester.id)).all()
        if rows:
            lines.append(ctx.t("teaches", courses=", ".join(sorted(f"{c} ({s.label})" for c, s in rows))))
    return Facts("course_teacher", ctx.t("teacher_profile_title", name=u.full_name), lines)


def course_info(ctx: Ctx, e: Entities) -> list[Facts]:
    week = Entities(courses=e.courses, week=True)
    out = [course_teacher(ctx, e)]
    if ctx.routine is not None:
        out.append(class_schedule(ctx, week))
    if ctx.schedules:
        exams = exam_schedule(ctx, Entities(courses=e.courses))
        if exams.lines:
            out.append(exams)
    return out


# --- Notices, weak topics, knowledge -----------------------------------------------------------------------------

def notices(ctx: Ctx, e: Entities) -> Facts:
    rows = visible_notices(ctx.db, ctx.user, limit=5)
    lines = []
    for n in rows:
        body = " ".join(n.body.split())
        lines.append(f"{n.title} ({fmt_date(n.published_at.date(), ctx.lang, weekday=False)}): "
                     f"{body[:220]}{'…' if len(body) > 220 else ''}")
    return Facts("notices", ctx.t("notices_title"), lines, empty=ctx.t("no_notices"),
                 sources=[Source("notice", n.title) for n in rows])


def attendance(ctx: Ctx, e: Entities) -> Facts:
    from app.services import attendance as att
    src = page(ctx.role, "attendance")
    if ctx.role == RoleName.ADMIN:
        return Facts("attendance", "", empty=ctx.t("att_admin"), sources=src)
    if ctx.role == RoleName.TEACHER:
        rows = [c for c in att.teacher_courses(ctx.db, ctx.user) if not e.courses or c.course_code in e.courses]
        thr = att.threshold(ctx.db)
        lines = [ctx.t("att_teacher_line", course=c.course_code, section=c.section,
                       pct=num(round(c.average), ctx.lang), n=num(c.sessions, ctx.lang), risk=num(c.at_risk, ctx.lang))
                 if c.average is not None else ctx.t("att_teacher_none", course=c.course_code, section=c.section)
                 for c in rows]
        return Facts("attendance", ctx.t("att_teacher_title", min=num(thr, ctx.lang)), lines,
                     empty=ctx.t("att_none"), sources=src)
    data = att.my_attendance(ctx.db, ctx.user, records=0)
    lines = []
    for c in data.courses:
        if e.courses and c.course_code not in e.courses:
            continue
        if c.percent is None:
            lines.append(ctx.t("att_unmarked", course=c.course_code, title=c.course_title))
            continue
        line = ctx.t("att_line", course=c.course_code, title=c.course_title, pct=num(round(c.percent), ctx.lang),
                     att=num(c.present + c.late, ctx.lang), held=num(c.held, ctx.lang))
        if c.can_miss is not None and c.can_miss < 0:
            extra = ctx.t("att_cannot", min=num(data.threshold, ctx.lang))
        elif c.can_miss == 0:
            extra = ctx.t("att_no_more")
        elif c.can_miss is not None and c.remaining:
            extra = ctx.t("att_can_miss", n=num(c.can_miss, ctx.lang))
            if c.status == "low":
                extra = ctx.t("att_low") + "; " + extra
        else:
            extra = ctx.t("att_low") if c.status == "low" else ""
        lines.append(line + (f" — {extra}" if extra else ""))
    return Facts("attendance", ctx.t("att_title", min=num(data.threshold, ctx.lang)), lines,
                 empty=ctx.t("att_none"), sources=src)


def weak_topics(ctx: Ctx, e: Entities) -> Facts:
    if ctx.role != RoleName.STUDENT:
        return Facts("weak_topics", "", empty=ctx.t("weak_students_only"))
    from app.services.quiz import weak_topics as compute
    data = compute(ctx.db, ctx.user)
    weak = [s for s in data.topics if s.weak and (not e.courses or s.course_code in e.courses)]
    lines = [ctx.t("weak_line", course=s.course_code, topic=s.topic, correct=num(s.correct, ctx.lang),
                   answered=num(s.answered, ctx.lang), pct=num(round(s.accuracy * 100), ctx.lang)) for s in weak[:8]]
    return Facts("weak_topics", ctx.t("weak_title"), lines, empty=ctx.t("no_weak"),
                 sources=page(ctx.role, "weak") + page(ctx.role, "quiz"))


def knowledge(ctx: Ctx, question: str, limit: int = 4) -> Facts:
    hits = retrieval.search(ctx.db, question, limit=limit)
    if not hits:
        return Facts("knowledge", "", empty=ctx.t("kb_none"), found=False)
    lines, sources, seen = [], [], set()
    for i, h in enumerate(hits, 1):
        body = " ".join(h.content.split())
        lines.append(f"[{i}] {h.title}" + (f" — {h.heading}" if h.heading and h.heading != h.title else "") + f": {body}")
        if h.document_id not in seen:
            seen.add(h.document_id)
            sources.append(Source("doc", h.title, doc_id=h.document_id, snippet=body[:180]))
    return Facts("knowledge", ctx.t("kb_title"), lines, sources=sources, hits=hits)


LOOKUPS = {
    "class_schedule": class_schedule, "next_class": next_class, "exam_schedule": exam_schedule,
    "exam_seat": exam_seat, "invigilation": invigilation, "free_room": free_room,
    "course_teacher": course_teacher, "notices": notices, "weak_topics": weak_topics, "attendance": attendance,
}


def gather(ctx: Ctx, intents: list[str], e: Entities, question: str) -> list[Facts]:
    out: list[Facts] = []
    for intent in intents:
        if intent == "course_info":
            out += course_info(ctx, e)
        elif intent == "knowledge":
            out.append(knowledge(ctx, question))
        elif intent in LOOKUPS:
            out.append(LOOKUPS[intent](ctx, e))
    return out
