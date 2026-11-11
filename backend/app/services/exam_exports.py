"""Build exam PDFs (routine, seat plans, roster, duty sheets, admit cards) from the database."""
from __future__ import annotations

from collections import defaultdict

from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    AdmitCard, Batch, Course, Department, Enrollment, CourseOffering, ExamEntry, ExamRoom, ExamSchedule, ExamSlot,
    InvigilatorDuty, Room, SeatPlan, Section, Semester, StudentProfile, User,
)
from app.models.enums import DutyRole, EnrollType
from app.pdf.exam_pdf import (
    AdmitCardData, AdmitExam, RosterRow, RoutineCell, RoutineRow, SeatBox, SeatPage, render_admit_cards,
    render_duty_roster, render_exam_routine, render_seat_plans, render_teacher_duties,
)
from app.services.exams import TYPE_LABEL, Loaded, seat_map
from app.services.routine_exports import safe_filename


def pdf(data: bytes, filename: str) -> Response:
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _semester(db: Session, schedule: ExamSchedule) -> str:
    sem = db.get(Semester, schedule.semester_id)
    return sem.name if sem else ""


def verify_url(serial: str) -> str:
    return f"{get_settings().app_url}/verify/{serial}"


# --- Routine -------------------------------------------------------------------------------------------

def routine_pdf(db: Session, schedule: ExamSchedule) -> Response:
    L = Loaded(db, schedule)
    rooms = {r.id: r.code for r in db.scalars(select(Room)).all()}
    batches = sorted({b for c in L.p.courses for b in c.batches[:1]})
    rows: dict[int, RoutineRow] = {}
    for c in L.p.courses:
        s = L.assign.get(c.id)
        if s is None:
            continue
        slot = L.p.slots[s]
        row = rows.setdefault(s, RoutineRow(slot.day, slot.start, slot.end, defaultdict(list)))
        room_text = ", ".join(rooms.get(rid, "?") for rid, _ in L.alloc.get(c.id, []))
        row.cells[c.batches[0] if c.batches else "Other"].append(
            RoutineCell(c.code, c.title, f"Room {room_text}" if room_text else "Rooms pending", c.count))
    sem = _semester(db, schedule)
    notes = [f"At least {schedule.min_gap_days} free day(s) between any student's exam days; "
             f"at most {schedule.max_exams_per_day} exam(s) a day.",
             "Retake students sit with the batch that runs the course; their personal routine and seat are on the portal.",
             "Rooms and seat numbers are on each student's admit card."]
    data = render_exam_routine(schedule.title, f"{sem} · {TYPE_LABEL.get(schedule.exam_type.value, '')} exam routine · "
                                               f"{schedule.start_date:%d %b} – {schedule.end_date:%d %b %Y}",
                               batches, [rows[k] for k in sorted(rows)], notes)
    return pdf(data, safe_filename("exam-routine", schedule.title) + ".pdf")


# --- Seat plans ----------------------------------------------------------------------------------------

def seat_pages(db: Session, schedule: ExamSchedule, slot_id: int | None = None) -> list[SeatPage]:
    pairs = db.execute(
        select(ExamSlot.id, ExamRoom.room_id, ExamSlot.exam_date, ExamSlot.start_time, Room.code)
        .join(ExamEntry, ExamEntry.exam_slot_id == ExamSlot.id)
        .join(ExamRoom, ExamRoom.exam_entry_id == ExamEntry.id)
        .join(Room, Room.id == ExamRoom.room_id)
        .where(ExamEntry.schedule_id == schedule.id, *([ExamSlot.id == slot_id] if slot_id else []))
        .distinct().order_by(ExamSlot.exam_date, ExamSlot.start_time, Room.code)).all()
    pages = []
    for sid, rid, *_ in pairs:
        m = seat_map(db, schedule, sid, rid)
        pages.append(SeatPage(
            exam_title=schedule.title, room_code=m.room.code, room_place=f"{m.room.building} · floor {m.room.floor}",
            when=f"{m.slot.day:%a %d %b %Y}\n{m.slot.start:%H:%M}–{m.slot.end:%H:%M}", rows=m.rows, cols=m.cols,
            seats=[SeatBox(s.row, s.col, s.seat_no, s.student_no or "", s.course_code) for s in m.seats],
            door_list=[(d.course_code, d.course_title, d.count, d.first, d.last) for d in m.door_list],
            invigilators=m.invigilators))
    return pages


def seat_plan_pdf(db: Session, schedule: ExamSchedule, slot_id: int | None = None) -> Response:
    data = render_seat_plans(seat_pages(db, schedule, slot_id), f"{schedule.title} seat plan")
    return pdf(data, safe_filename("seat-plan", schedule.title) + ".pdf")


# --- Duties --------------------------------------------------------------------------------------------

def roster_pdf(db: Session, schedule: ExamSchedule) -> Response:
    L = Loaded(db, schedule)
    rooms = {r.id: r.code for r in db.scalars(select(Room)).all()}
    names = {t.id: t.name for t in L.p.teachers}
    seated: dict[tuple[int, int], int] = defaultdict(int)
    courses: dict[tuple[int, int], list[str]] = defaultdict(list)
    for cid, alloc in L.alloc.items():
        s = L.assign.get(cid)
        for rid, n in alloc:
            seated[(s, rid)] += n
            courses[(s, rid)].append(L.p.course_by_id[cid].code)
    staff: dict[tuple[int, int], list] = defaultdict(list)
    for d in L.duties:
        staff[(d.slot, d.room_id)].append(d)
    rows = []
    for (s, rid) in sorted(seated, key=lambda k: (k[0], rooms.get(k[1], ""))):
        slot = L.p.slots[s]
        here = staff.get((s, rid), [])
        chief = next((names.get(d.teacher_id, "?") for d in here if d.chief), "—")
        rest = ", ".join(names.get(d.teacher_id, "?") for d in here if not d.chief)
        rows.append(RosterRow(f"{slot.day:%a %d %b} {slot.start:%H:%M}", rooms.get(rid, "?"),
                              ", ".join(sorted(courses[(s, rid)])), seated[(s, rid)], chief, rest or "—"))
    data = render_duty_roster(schedule.title, f"{schedule.title} · {_semester(db, schedule)}", rows)
    return pdf(data, safe_filename("invigilation", schedule.title) + ".pdf")


def teacher_duty_rows(db: Session, teacher_id: int, schedules: list[ExamSchedule]):
    """(schedule, slot, room, duty, courses, co-invigilators) for a teacher, in date order."""
    out = []
    for schedule in schedules:
        slot_by_id = {s.id: s for s in schedule.slots}
        if not slot_by_id:
            continue
        duties = db.scalars(select(InvigilatorDuty).where(InvigilatorDuty.exam_slot_id.in_(slot_by_id))).all()
        mine = [d for d in duties if d.teacher_id == teacher_id]
        if not mine:
            continue
        users = {u.id: u.full_name for u in db.scalars(select(User).where(
            User.id.in_({d.teacher_id for d in duties}))).all()}
        room_courses = defaultdict(list)
        for entry_slot, rid, code, n in db.execute(
                select(ExamEntry.exam_slot_id, ExamRoom.room_id, Course.code, ExamRoom.allocated_seats)
                .join(ExamRoom, ExamRoom.exam_entry_id == ExamEntry.id).join(Course, Course.id == ExamEntry.course_id)
                .where(ExamEntry.schedule_id == schedule.id)).all():
            room_courses[(entry_slot, rid)].append((code, n))
        for d in mine:
            others = [users.get(x.teacher_id, "?") for x in duties
                      if x.exam_slot_id == d.exam_slot_id and x.room_id == d.room_id and x.id != d.id]
            out.append((schedule, slot_by_id[d.exam_slot_id], db.get(Room, d.room_id), d,
                        room_courses[(d.exam_slot_id, d.room_id)], others))
    out.sort(key=lambda r: (r[1].exam_date, r[1].start_time))
    return out


def teacher_duties_pdf(db: Session, teacher: User, schedules: list[ExamSchedule]) -> Response:
    rows = []
    for schedule, slot, room, d, courses, others in teacher_duty_rows(db, teacher.id, schedules):
        rows.append((f"{slot.exam_date:%a %d %b} {slot.start_time:%H:%M}–{slot.end_time:%H:%M}",
                     f"{room.code} · {room.building.replace('Academic Building', 'AB')}",
                     "Chief" if d.duty_role == DutyRole.CHIEF else "Assistant",
                     ", ".join(f"{c} ({n})" for c, n in courses), ", ".join(others) or "—"))
    titles = sorted({s.title for s in schedules})
    data = render_teacher_duties(teacher.full_name, " · ".join(titles) or "No published exams", rows)
    return pdf(data, safe_filename("duties", teacher.full_name) + ".pdf")


# --- Admit cards ----------------------------------------------------------------------------------------

def admit_cards(db: Session, schedule: ExamSchedule, student_ids: list[int] | None = None) -> list[AdmitCardData]:
    stmt = select(AdmitCard).where(AdmitCard.schedule_id == schedule.id)
    if student_ids is not None:
        stmt = stmt.where(AdmitCard.student_id.in_(student_ids))
    cards = {c.student_id: c for c in db.scalars(stmt).all()}
    if not cards:
        return []
    rows = db.execute(
        select(SeatPlan.student_id, ExamSlot.exam_date, ExamSlot.start_time, ExamSlot.end_time, Course.code,
               Course.title, Room.code, SeatPlan.seat_no)
        .join(ExamEntry, ExamEntry.id == SeatPlan.exam_entry_id)
        .join(ExamSlot, ExamSlot.id == ExamEntry.exam_slot_id)
        .join(Course, Course.id == ExamEntry.course_id)
        .join(ExamRoom, ExamRoom.id == SeatPlan.exam_room_id)
        .join(Room, Room.id == ExamRoom.room_id)
        .where(ExamEntry.schedule_id == schedule.id, SeatPlan.student_id.in_(cards))).all()
    exams: dict[int, list[AdmitExam]] = defaultdict(list)
    for sid, d, a, b, code, title, room, seat in rows:
        exams[sid].append(AdmitExam(d, a, b, code, title, room, seat))
    retakes: dict[int, list[str]] = defaultdict(list)
    for sid, code in db.execute(
            select(Enrollment.student_id, Course.code).join(CourseOffering, CourseOffering.id == Enrollment.offering_id)
            .join(Course, Course.id == CourseOffering.course_id)
            .where(Enrollment.student_id.in_(cards), Enrollment.enroll_type == EnrollType.RETAKE,
                   CourseOffering.semester_id == schedule.semester_id)).all():
        retakes[sid].append(code)
    people = db.execute(
        select(User, StudentProfile, Section, Batch, Department)
        .join(StudentProfile, StudentProfile.user_id == User.id)
        .join(Section, Section.id == StudentProfile.section_id).join(Batch, Batch.id == Section.batch_id)
        .join(Department, Department.id == Batch.department_id)
        .where(User.id.in_(cards)).order_by(StudentProfile.student_no)).all()
    sem = _semester(db, schedule)
    out = []
    for u, sp, sec, batch, dept in people:
        card = cards[u.id]
        out.append(AdmitCardData(
            serial=card.serial_no, student_name=u.full_name, student_name_bn=u.full_name_bn, student_no=sp.student_no,
            section=f"{batch.code} {sec.name}", department=dept.name, semester=sem, exam_title=schedule.title,
            exam_type=TYPE_LABEL.get(schedule.exam_type.value, schedule.exam_type.value),
            verify_url=verify_url(card.serial_no),
            exams=sorted(exams[u.id], key=lambda e: (e.day, e.start)), retakes=sorted(retakes[u.id])))
    return out


def admit_cards_pdf(db: Session, schedule: ExamSchedule, student_ids: list[int] | None, name: str) -> Response:
    return pdf(render_admit_cards(admit_cards(db, schedule, student_ids)), safe_filename("admit-card", name) + ".pdf")
