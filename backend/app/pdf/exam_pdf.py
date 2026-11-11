"""Exam documents: routine, seat plans (one page per room and slot), duty roster,
a teacher's duty sheet and admit cards (one A4 page each, with a verification QR code).

Same fonts and palette as the class routine PDF (fpdf2 + HarfBuzz, Hind Siliguri).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import segno

from app.pdf.routine_pdf import GREEN, GREEN_SOFT, LINE, LOGO, MUTED, NAVY, SKY, SKY_SOFT, SUNKEN, RoutinePDF

SUN = (242, 178, 27)
SUN_SOFT = (253, 243, 214)
WHITE = (255, 255, 255)
COURSE_TONES = [(SKY_SOFT, SKY), (GREEN_SOFT, GREEN), (SUN_SOFT, (176, 122, 0))]


def _now() -> datetime:
    return datetime.now(ZoneInfo("Asia/Dhaka"))


def _hm(t: time) -> str:
    return f"{t:%H:%M}"


def _header(pdf: RoutinePDF, title: str, subtitle: str, right: str | None = None) -> float:
    left = pdf.l_margin
    if LOGO.exists():
        pdf.image(str(LOGO), x=left, y=9, w=14, h=14)
    pdf.set_xy(left + 17, 9.5)
    pdf.set_font("Hind", "B", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 4.5, "SYLHET INTERNATIONAL UNIVERSITY")
    pdf.set_xy(left + 17, 14)
    pdf.set_font("Hind", "B", 15)
    pdf.set_text_color(*NAVY)
    pdf.cell(pdf.w - pdf.r_margin - left - 17 - (50 if right else 0), 7, title)
    pdf.set_xy(left + 17, 21)
    pdf.set_font("Hind", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 4.5, subtitle)
    if right:
        pdf.set_xy(pdf.w - pdf.r_margin - 60, 11)
        pdf.set_font("HindSemi", size=9)
        pdf.set_text_color(*NAVY)
        pdf.multi_cell(60, 4.5, right, align="R")
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.3)
    pdf.line(left, 28, pdf.w - pdf.r_margin, 28)
    return 32


def _fit(pdf: RoutinePDF, text: str, width: float) -> str:
    if pdf.get_string_width(text) <= width:
        return text
    while text and pdf.get_string_width(text + "…") > width:
        text = text[:-1]
    return text + "…"


# --- Exam routine ----------------------------------------------------------------------------------------

@dataclass
class RoutineCell:
    code: str
    title: str
    rooms: str
    students: int


@dataclass
class RoutineRow:
    day: date
    start: time
    end: time
    cells: dict[str, list[RoutineCell]]  # batch -> exams


def render_exam_routine(title: str, subtitle: str, batches: list[str], rows: list[RoutineRow],
                        notes: list[str]) -> bytes:
    pdf = RoutinePDF(f"SIU Smart Academic Assistant · {title} · generated {_now():%d %b %Y, %H:%M}")
    left, right = pdf.l_margin, pdf.w - pdf.r_margin
    date_w = 38
    col_w = (right - left - date_w) / max(1, len(batches))

    def head() -> float:
        pdf.add_page()
        y = _header(pdf, title, subtitle)
        pdf.set_fill_color(*NAVY)
        pdf.rect(left, y, right - left, 8, style="F")
        pdf.set_text_color(*WHITE)
        pdf.set_font("HindSemi", size=9)
        pdf.set_xy(left + 2, y + 1.6)
        pdf.cell(date_w - 2, 5, "Date & time")
        for i, b in enumerate(batches):
            pdf.set_xy(left + date_w + i * col_w, y + 1.6)
            pdf.cell(col_w, 5, b, align="C")
        return y + 8

    y = head()
    for k, r in enumerate(rows):
        lines = max([len(v) for v in r.cells.values()] + [1])
        h = max(13, 4 + lines * 10)
        if y + h > pdf.h - 24:
            y = head()
        pdf.set_fill_color(*(SUNKEN if k % 2 else WHITE))
        pdf.set_draw_color(*LINE)
        pdf.rect(left, y, right - left, h, style="DF")
        pdf.set_xy(left + 2, y + 2)
        pdf.set_font("Hind", "B", 9.5)
        pdf.set_text_color(*NAVY)
        pdf.cell(date_w - 3, 4.5, f"{r.day:%a, %d %b %Y}")
        pdf.set_xy(left + 2, y + 6.5)
        pdf.set_font("Hind", size=8.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(date_w - 3, 4.5, f"{_hm(r.start)} – {_hm(r.end)}")
        for i, b in enumerate(batches):
            x = left + date_w + i * col_w
            pdf.line(x, y, x, y + h)
            for j, c in enumerate(r.cells.get(b, [])):
                cy = y + 2 + j * 10
                pdf.set_xy(x + 2, cy)
                pdf.set_font("Hind", "B", 9)
                pdf.set_text_color(*NAVY)
                pdf.cell(col_w - 4, 4.2, _fit(pdf, f"{c.code} · {c.title}", col_w - 4))
                pdf.set_xy(x + 2, cy + 4.2)
                pdf.set_font("Hind", size=7.5)
                pdf.set_text_color(*MUTED)
                pdf.cell(col_w - 4, 3.8, _fit(pdf, f"{c.students} students · {c.rooms}", col_w - 4))
        y += h
    if not rows:
        pdf.set_xy(left, y + 6)
        pdf.set_font("Hind", size=10)
        pdf.cell(0, 6, "No exams scheduled.")
    y += 6
    pdf.set_font("Hind", size=8.5)
    pdf.set_text_color(*MUTED)
    for n in notes:
        if y > pdf.h - 16:
            break
        pdf.set_xy(left, y)
        pdf.cell(0, 4.5, f"•  {n}")
        y += 4.8
    return bytes(pdf.output())


# --- Seat plans ---------------------------------------------------------------------------------------------

@dataclass
class SeatBox:
    row: int
    col: int
    seat_no: str
    student_no: str
    course_code: str


@dataclass
class SeatPage:
    exam_title: str
    room_code: str
    room_place: str  # building · floor
    when: str  # "Tue 01 Dec 2026 · 10:00–12:00"
    rows: int
    cols: int
    seats: list[SeatBox]
    door_list: list[tuple[str, str, int, str, str]]  # code, title, count, first, last
    invigilators: list[str]


def render_seat_plans(pages: list[SeatPage], footer: str) -> bytes:
    pdf = RoutinePDF(f"SIU Smart Academic Assistant · {footer} · generated {_now():%d %b %Y, %H:%M}", "P")
    for pg in pages or []:
        _seat_page(pdf, pg)
    if not pages:
        pdf.add_page()
        _header(pdf, "Seat plan", "No seats yet")
    return bytes(pdf.output())


def _seat_page(pdf: RoutinePDF, pg: SeatPage) -> None:
    pdf.add_page()
    left, right = pdf.l_margin, pdf.w - pdf.r_margin
    y = _header(pdf, f"Room {pg.room_code} · seat plan", f"{pg.exam_title} · {pg.room_place}", pg.when)
    tones = {c[0]: COURSE_TONES[i % len(COURSE_TONES)] for i, c in enumerate(pg.door_list)}

    # Front of the room.
    pdf.set_fill_color(*NAVY)
    pdf.rect(left + 30, y, right - left - 60, 6, style="F", round_corners=True, corner_radius=1)
    pdf.set_xy(left + 30, y + 0.8)
    pdf.set_font("HindSemi", size=8)
    pdf.set_text_color(*WHITE)
    pdf.cell(right - left - 60, 4.5, "FRONT  ·  board and invigilator desk", align="C")
    y += 10

    gap = 2.2
    aisle = 4 if pg.cols >= 6 else 0
    cols_w = right - left - 8 - aisle * (pg.cols // 2 - 1 if pg.cols >= 6 else 0)
    box_w = min(24, (cols_w - gap * (pg.cols - 1)) / pg.cols)
    box_h = min(15, (pdf.h - y - 75) / max(1, pg.rows) - gap)
    total_w = pg.cols * box_w + (pg.cols - 1) * gap + (aisle * (pg.cols // 2 - 1) if pg.cols >= 6 else 0)
    x0 = left + 8 + (cols_w - total_w) / 2 + (aisle * (pg.cols // 2 - 1) if pg.cols >= 6 else 0) / 2

    def col_x(c: int) -> float:
        extra = (c // 2) * aisle if pg.cols >= 6 else 0  # an aisle after every bench of two
        return x0 + c * (box_w + gap) + extra

    by_pos = {(s.row, s.col): s for s in pg.seats}
    for r in range(pg.rows):
        by = y + r * (box_h + gap)
        pdf.set_xy(left, by + box_h / 2 - 2)
        pdf.set_font("HindSemi", size=8)
        pdf.set_text_color(*MUTED)
        pdf.cell(6, 4, chr(65 + r) if r < 26 else str(r + 1), align="C")
        for c in range(pg.cols):
            bx = col_x(c)
            s = by_pos.get((r, c))
            if s is None:
                pdf.set_draw_color(*LINE)
                pdf.set_fill_color(*WHITE)
                pdf.rect(bx, by, box_w, box_h, style="D", round_corners=True, corner_radius=1)
                continue
            fill, edge = tones.get(s.course_code, COURSE_TONES[0])
            pdf.set_fill_color(*fill)
            pdf.set_draw_color(*edge)
            pdf.set_line_width(0.3)
            pdf.rect(bx, by, box_w, box_h, style="DF", round_corners=True, corner_radius=1)
            pdf.set_xy(bx + 1, by + 0.8)
            pdf.set_font("Hind", size=6.5)
            pdf.set_text_color(*MUTED)
            pdf.cell(box_w - 2, 3, s.seat_no)
            pdf.set_xy(bx + 1, by + box_h / 2 - 2.2)
            pdf.set_font("Hind", "B", 7.5 if box_w > 18 else 6.5)
            pdf.set_text_color(*NAVY)
            pdf.cell(box_w - 2, 4, _fit(pdf, s.student_no, box_w - 2), align="C")
            pdf.set_xy(bx + 1, by + box_h - 4)
            pdf.set_font("Hind", size=6)
            pdf.set_text_color(*edge)
            pdf.cell(box_w - 2, 3, s.course_code, align="C")
    pdf.set_line_width(0.2)
    y += pg.rows * (box_h + gap) + 6

    # Door list.
    pdf.set_xy(left, y)
    pdf.set_font("HindSemi", size=10)
    pdf.set_text_color(*NAVY)
    pdf.cell(0, 5, "Door list")
    y += 6
    widths = [28, 78, 18, 28, 28]
    heads = ["Course", "Title", "Students", "From ID", "To ID"]
    pdf.set_fill_color(*SUNKEN)
    pdf.rect(left, y, sum(widths), 6, style="F")
    x = left
    pdf.set_font("HindSemi", size=8)
    pdf.set_text_color(*MUTED)
    for w, h in zip(widths, heads):
        pdf.set_xy(x + 1.5, y + 1)
        pdf.cell(w - 2, 4, h)
        x += w
    y += 6
    pdf.set_font("Hind", size=8.5)
    pdf.set_text_color(*NAVY)
    for code, title, count, first, last in pg.door_list:
        x = left
        for w, v in zip(widths, [code, title, str(count), first, last]):
            pdf.set_xy(x + 1.5, y + 1)
            pdf.cell(w - 2, 4.5, _fit(pdf, v, w - 3))
            x += w
        pdf.set_draw_color(*LINE)
        pdf.line(left, y + 6, left + sum(widths), y + 6)
        y += 6
    y += 4
    pdf.set_xy(left, y)
    pdf.set_font("Hind", size=9)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 5, "Invigilators: " + (", ".join(pg.invigilators) or "not assigned"))
    pdf.set_xy(right - 60, pdf.h - 24)
    pdf.set_draw_color(*MUTED)
    pdf.line(right - 60, pdf.h - 25, right, pdf.h - 25)
    pdf.cell(60, 4, "Chief invigilator", align="C")


# --- Duty roster ------------------------------------------------------------------------------------------------

@dataclass
class RosterRow:
    when: str
    room: str
    courses: str
    students: int
    chief: str
    assistants: str


def render_duty_roster(title: str, subtitle: str, rows: list[RosterRow]) -> bytes:
    pdf = RoutinePDF(f"SIU Smart Academic Assistant · {title} · invigilation roster · {_now():%d %b %Y}", "P")
    left = pdf.l_margin
    widths = [38, 18, 48, 15, 33, 34]
    heads = ["Date & time", "Room", "Courses", "Seated", "Chief", "Assistant(s)"]

    def head() -> float:
        pdf.add_page()
        y = _header(pdf, "Invigilation roster", subtitle)
        pdf.set_fill_color(*NAVY)
        pdf.rect(left, y, sum(widths), 7, style="F")
        pdf.set_font("HindSemi", size=8.5)
        pdf.set_text_color(*WHITE)
        x = left
        for w, h in zip(widths, heads):
            pdf.set_xy(x + 1.5, y + 1.3)
            pdf.cell(w - 2, 4.5, h)
            x += w
        return y + 7

    y = head()
    last = None
    for k, r in enumerate(rows):
        if y > pdf.h - 20:
            y, last = head(), None
        if r.when != last:
            pdf.set_draw_color(*NAVY)
            pdf.set_line_width(0.35)
            pdf.line(left, y, left + sum(widths), y)
            pdf.set_line_width(0.2)
        pdf.set_fill_color(*(SUNKEN if k % 2 else WHITE))
        pdf.rect(left, y, sum(widths), 7, style="F")
        x = left
        vals = [r.when if r.when != last else "", r.room, r.courses, str(r.students), r.chief, r.assistants]
        for i, (w, v) in enumerate(zip(widths, vals)):
            pdf.set_xy(x + 1.5, y + 1.3)
            pdf.set_font("Hind", "B" if i in (0, 4) else "", 8)
            pdf.set_text_color(*(NAVY if i != 3 else MUTED))
            pdf.cell(w - 2, 4.5, _fit(pdf, v, w - 3))
            x += w
        last = r.when
        y += 7
    if not rows:
        pdf.set_xy(left, y + 4)
        pdf.set_font("Hind", size=10)
        pdf.cell(0, 6, "No duties assigned.")
    return bytes(pdf.output())


# --- Teacher's duty sheet ---------------------------------------------------------------------------------------

def render_teacher_duties(name: str, subtitle: str, rows: list[tuple[str, str, str, str, str]]) -> bytes:
    """rows: (date & time, room & place, role, courses, co-invigilators)."""
    pdf = RoutinePDF(f"SIU Smart Academic Assistant · invigilation duties of {name} · {_now():%d %b %Y}", "P")
    pdf.add_page()
    left = pdf.l_margin
    y = _header(pdf, f"Invigilation duties · {name}", subtitle)
    widths = [42, 36, 18, 46, 44]
    heads = ["Date & time", "Room", "Role", "Courses", "With"]
    pdf.set_fill_color(*NAVY)
    pdf.rect(left, y, sum(widths), 7, style="F")
    pdf.set_font("HindSemi", size=8.5)
    pdf.set_text_color(*WHITE)
    x = left
    for w, h in zip(widths, heads):
        pdf.set_xy(x + 1.5, y + 1.3)
        pdf.cell(w - 2, 4.5, h)
        x += w
    y += 7
    for k, row in enumerate(rows):
        if y > pdf.h - 30:
            pdf.add_page()
            y = 20
        pdf.set_fill_color(*(SUNKEN if k % 2 else WHITE))
        pdf.rect(left, y, sum(widths), 8, style="F")
        x = left
        for i, (w, v) in enumerate(zip(widths, row)):
            pdf.set_xy(x + 1.5, y + 1.6)
            pdf.set_font("Hind", "B" if i == 0 else "", 8.5)
            pdf.set_text_color(*NAVY)
            pdf.cell(w - 2, 4.5, _fit(pdf, v, w - 3))
            x += w
        y += 8
    if not rows:
        pdf.set_xy(left, y + 4)
        pdf.set_font("Hind", size=10)
        pdf.cell(0, 6, "No invigilation duties.")
    y += 8
    pdf.set_font("Hind", size=8.5)
    pdf.set_text_color(*MUTED)
    for n in ["Please reach the exam room 20 minutes before the start.",
              "The chief invigilator collects question papers from the exam office and returns answer scripts."]:
        pdf.set_xy(left, y)
        pdf.cell(0, 4.5, f"•  {n}")
        y += 5
    return bytes(pdf.output())


# --- Admit cards ----------------------------------------------------------------------------------------------

@dataclass
class AdmitExam:
    day: date
    start: time
    end: time
    code: str
    title: str
    room: str
    seat: str


@dataclass
class AdmitCardData:
    serial: str
    student_name: str
    student_name_bn: str | None
    student_no: str
    section: str
    department: str
    semester: str
    exam_title: str
    exam_type: str
    verify_url: str
    exams: list[AdmitExam] = field(default_factory=list)
    retakes: list[str] = field(default_factory=list)


RULES = [
    "Bring this admit card and your university ID card to every exam.",
    "Be seated 15 minutes before the exam starts. No entry after the first 30 minutes.",
    "Mobile phones, smart watches and notes are not allowed in the exam room.",
    "Sit only in the seat shown for each exam. The room and seat can differ from exam to exam.",
]


def _qr(pdf: RoutinePDF, data: str, x: float, y: float, size: float) -> None:
    q = segno.make(data, error="m")
    matrix = [list(row) for row in q.matrix]
    n = len(matrix) + 2  # quiet zone of one module each side
    cell = size / n
    pdf.set_fill_color(*WHITE)
    pdf.rect(x, y, size, size, style="F")
    pdf.set_fill_color(*NAVY)
    for r, row in enumerate(matrix):
        c = 0
        while c < len(row):
            if row[c]:
                start = c
                while c < len(row) and row[c]:
                    c += 1
                pdf.rect(x + (start + 1) * cell, y + (r + 1) * cell, (c - start) * cell + 0.01, cell + 0.01, style="F")
            else:
                c += 1


def render_admit_cards(cards: list[AdmitCardData]) -> bytes:
    pdf = RoutinePDF(f"SIU Smart Academic Assistant · admit card · generated {_now():%d %b %Y, %H:%M}", "P")
    for card in cards:
        _admit_page(pdf, card)
    if not cards:
        pdf.add_page()
        _header(pdf, "Admit cards", "No students")
    return bytes(pdf.output())


def _admit_page(pdf: RoutinePDF, c: AdmitCardData) -> None:
    pdf.add_page()
    left, right = pdf.l_margin, pdf.w - pdf.r_margin
    width = right - left

    # Band: crest + university + document name.
    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, pdf.w, 34, style="F")
    pdf.set_fill_color(*SUN)
    pdf.rect(0, 34, pdf.w, 1.4, style="F")
    if LOGO.exists():
        pdf.set_fill_color(*WHITE)
        pdf.ellipse(left - 1, 6, 22, 22, style="F")
        pdf.image(str(LOGO), x=left + 1, y=8, w=18, h=18)
    pdf.set_xy(left + 26, 8)
    pdf.set_font("Hind", "B", 15)
    pdf.set_text_color(*WHITE)
    pdf.cell(0, 7, "Sylhet International University")
    pdf.set_xy(left + 26, 15)
    pdf.set_font("Hind", size=10)
    pdf.cell(0, 5, "সিলেট ইন্টারন্যাশনাল ইউনিভার্সিটি  ·  Sylhet, Bangladesh")
    pdf.set_xy(left + 26, 22)
    pdf.set_font("HindSemi", size=10)
    pdf.set_text_color(*SUN)
    pdf.cell(0, 5, f"ADMIT CARD  ·  {c.exam_type.upper()} EXAMINATION  ·  {c.semester.upper()}")

    # Student block with photo box and QR.
    y = 44
    pdf.set_xy(left, y)
    pdf.set_font("Hind", "B", 14)
    pdf.set_text_color(*NAVY)
    pdf.cell(width - 70, 7, _fit(pdf, c.exam_title, width - 70))
    y += 10
    fields = [("Name", c.student_name + (f"  ·  {c.student_name_bn}" if c.student_name_bn else "")),
              ("Student ID", c.student_no), ("Batch & section", c.section), ("Department", c.department)]
    if c.retakes:
        fields.append(("Retake", ", ".join(c.retakes)))
    for k, v in fields:
        pdf.set_xy(left, y)
        pdf.set_font("Hind", size=8.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(32, 6, k.upper())
        pdf.set_font("Hind", "B", 10.5)
        pdf.set_text_color(*NAVY)
        pdf.cell(width - 32 - 70, 6, _fit(pdf, v, width - 32 - 72))
        y += 7

    photo_x = right - 32
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.3)
    pdf.set_dash_pattern(dash=1.2, gap=1)
    pdf.rect(photo_x, 44, 32, 38)
    pdf.set_dash_pattern()
    pdf.set_xy(photo_x, 60)
    pdf.set_font("Hind", size=7.5)
    pdf.set_text_color(*MUTED)
    pdf.cell(32, 4, "Paste photo", align="C")
    _qr(pdf, c.verify_url, right - 66, 44, 30)
    pdf.set_xy(right - 68, 75)
    pdf.set_font("Hind", size=6.5)
    pdf.cell(34, 3.5, "Scan to verify", align="C")

    # Exam table.
    y = max(y, 86) + 4
    widths = [34, 24, 26, 62, 20, 20]
    heads = ["Date", "Time", "Course", "Title", "Room", "Seat"]
    scale = width / sum(widths)
    widths = [w * scale for w in widths]
    pdf.set_fill_color(*SUNKEN)
    pdf.rect(left, y, width, 7, style="F")
    x = left
    pdf.set_font("HindSemi", size=8.5)
    pdf.set_text_color(*MUTED)
    for w, h in zip(widths, heads):
        pdf.set_xy(x + 2, y + 1.3)
        pdf.cell(w - 3, 4.5, h)
        x += w
    y += 7
    for k, e in enumerate(c.exams):
        pdf.set_fill_color(*(WHITE if k % 2 == 0 else (250, 251, 251)))
        pdf.rect(left, y, width, 8, style="F")
        vals = [f"{e.day:%a, %d %b %Y}", f"{_hm(e.start)}–{_hm(e.end)}", e.code, e.title, e.room, e.seat]
        x = left
        for i, (w, v) in enumerate(zip(widths, vals)):
            pdf.set_xy(x + 2, y + 1.7)
            pdf.set_font("Hind", "B" if i in (0, 2, 5) else "", 9)
            pdf.set_text_color(*NAVY)
            pdf.cell(w - 3, 4.5, _fit(pdf, v, w - 4))
            x += w
        pdf.set_draw_color(*LINE)
        pdf.line(left, y + 8, right, y + 8)
        y += 8

    # Rules.
    y += 7
    pdf.set_xy(left, y)
    pdf.set_font("HindSemi", size=10)
    pdf.set_text_color(*NAVY)
    pdf.cell(0, 5, "Instructions")
    y += 6
    pdf.set_font("Hind", size=8.8)
    pdf.set_text_color(*MUTED)
    for i, rule in enumerate(RULES, start=1):
        pdf.set_xy(left, y)
        pdf.cell(0, 4.6, f"{i}.  {rule}")
        y += 5.2

    # Signatures and serial.
    sy = pdf.h - 36
    pdf.set_draw_color(*MUTED)
    for x, label in ((left, "Student's signature"), (right - 60, "Controller of Examinations")):
        pdf.line(x, sy, x + 60, sy)
        pdf.set_xy(x, sy + 1)
        pdf.set_font("Hind", size=8.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(60, 4.5, label, align="C")
    pdf.set_fill_color(*SUNKEN)
    pdf.rect(left, pdf.h - 24, width, 9, style="F", round_corners=True, corner_radius=1.5)
    pdf.set_xy(left + 3, pdf.h - 22)
    pdf.set_font("Hind", size=8.5)
    pdf.set_text_color(*NAVY)
    pdf.cell(width / 2, 5, f"Serial  {c.serial}")
    pdf.set_xy(left + width / 2, pdf.h - 22)
    pdf.cell(width / 2 - 3, 5, _fit(pdf, c.verify_url, width / 2 - 4), align="R")
