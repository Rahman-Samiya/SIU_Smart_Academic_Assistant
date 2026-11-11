"""Question paper and answer key PDFs (A4 portrait), in the usual exam-hall layout:
university header, course block, instructions, then groups by question type with marks
in the right margin. Bangla text is shaped with HarfBuzz like the other PDFs."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from app.pdf.routine_pdf import LINE, LOGO, MUTED, NAVY, SUNKEN, RoutinePDF

GROUP_TITLE = {"mcq": "Multiple choice questions", "short": "Short questions", "long": "Broad questions"}
GROUP_NOTE = {"mcq": "Choose the correct answer.", "short": "Answer briefly.", "long": "Answer in detail."}


@dataclass
class PaperQuestion:
    number: int
    q_type: str
    body: str
    options: list[str] | None
    marks: float
    answer: str | None = None
    solution: str | None = None


@dataclass
class PaperDoc:
    university: str
    department: str
    exam_title: str
    course: str
    set_label: str
    duration_min: int | None
    total_marks: float
    questions: list[PaperQuestion]


def _fmt(m: float) -> str:
    return f"{m:g}"


def _header(pdf: RoutinePDF, d: PaperDoc, key: bool) -> None:
    pdf.add_page()
    w = pdf.w - pdf.l_margin - pdf.r_margin
    if LOGO.exists():
        pdf.image(str(LOGO), x=pdf.w / 2 - 8, y=10, w=16, h=16)
    pdf.set_y(28)
    pdf.set_font("Hind", "B", 14)
    pdf.set_text_color(*NAVY)
    pdf.cell(w, 6, d.university, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Hind", size=10)
    pdf.set_text_color(*MUTED)
    pdf.cell(w, 5, d.department, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Hind", "B", 11)
    pdf.set_text_color(*NAVY)
    pdf.cell(w, 6, d.exam_title + ("  ·  ANSWER KEY" if key else ""), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    y = pdf.get_y()
    pdf.set_fill_color(*SUNKEN)
    pdf.rect(pdf.l_margin, y, w, 15, style="F", round_corners=True, corner_radius=1.5)
    pdf.set_xy(pdf.l_margin + 3, y + 2)
    pdf.set_font("Hind", "B", 10)
    pdf.cell(w * 0.62, 5, d.course)
    pdf.set_font("HindSemi", size=10)
    pdf.cell(w * 0.38 - 6, 5, f"SET {d.set_label}", align="R")
    pdf.set_xy(pdf.l_margin + 3, y + 8)
    pdf.set_font("Hind", size=9.5)
    pdf.set_text_color(*MUTED)
    time_txt = f"Time: {d.duration_min // 60} h {d.duration_min % 60:02d} min" if d.duration_min else ""
    pdf.cell(w * 0.62, 5, time_txt)
    pdf.cell(w * 0.38 - 6, 5, f"Full marks: {_fmt(d.total_marks)}", align="R")
    pdf.set_y(y + 18)
    if not key:
        pdf.set_font("Hind", size=9)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(w, 4.6, "Answer all questions. The figures in the right margin show full marks. "
                                "Use of mobile phones is strictly prohibited.", align="C",
                       new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)


def _group_head(pdf: RoutinePDF, letter: str, q_type: str, items: list[PaperQuestion], key: bool) -> None:
    w = pdf.w - pdf.l_margin - pdf.r_margin
    if pdf.get_y() > pdf.h - 45:
        pdf.add_page()
    pdf.ln(2)
    marks = items[0].marks
    same = all(q.marks == marks for q in items)
    total = sum(q.marks for q in items)
    pdf.set_draw_color(*LINE)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + w, pdf.get_y())
    pdf.ln(1.5)
    pdf.set_font("Hind", "B", 11)
    pdf.set_text_color(*NAVY)
    pdf.cell(w * 0.7, 6, f"Group {letter}: {GROUP_TITLE.get(q_type, q_type)}")
    pdf.set_font("Hind", size=9.5)
    calc = f"{len(items)} × {_fmt(marks)} = {_fmt(total)}" if same else _fmt(total)
    pdf.cell(w * 0.3, 6, calc, align="R", new_x="LMARGIN", new_y="NEXT")
    if not key:
        pdf.set_font("Hind", size=9)
        pdf.set_text_color(*MUTED)
        pdf.cell(w, 4.5, GROUP_NOTE.get(q_type, ""), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def _question(pdf: RoutinePDF, q: PaperQuestion, key: bool) -> None:
    w = pdf.w - pdf.l_margin - pdf.r_margin
    num_w, marks_w = 9, 12
    if pdf.get_y() > pdf.h - 30:
        pdf.add_page()
    y = pdf.get_y()
    pdf.set_font("Hind", "B", 10.5)
    pdf.set_text_color(*NAVY)
    pdf.set_xy(pdf.l_margin, y)
    pdf.cell(num_w, 5.4, f"{q.number}.")
    if q.q_type != "mcq" or key:
        pdf.set_xy(pdf.l_margin + w - marks_w, y)
        pdf.set_font("Hind", size=10)
        pdf.cell(marks_w, 5.4, _fmt(q.marks), align="R")
    pdf.set_xy(pdf.l_margin + num_w, y)
    pdf.set_font("Hind", size=10.5)
    pdf.multi_cell(w - num_w - marks_w - 2, 5.4, q.body, align="L", new_x="LMARGIN", new_y="NEXT")
    if q.options and not key:
        col = (w - num_w) / 2
        for i, opt in enumerate(q.options):
            if i % 2 == 0:
                row_y = pdf.get_y()
            pdf.set_xy(pdf.l_margin + num_w + (i % 2) * col, row_y)
            pdf.set_font("Hind", size=10)
            pdf.multi_cell(col - 3, 5, f"({chr(97 + i)}) {opt}", new_x="RIGHT", new_y="TOP")
            if i % 2 == 1 or i == len(q.options) - 1:
                pdf.set_y(row_y + 5.4)
    if key:
        pdf.set_x(pdf.l_margin + num_w)
        if q.answer:
            pdf.set_font("Hind", "B", 10)
            pdf.set_text_color(28, 132, 71)
            ans = q.answer
            if q.options and q.answer in q.options:
                ans = f"({chr(97 + q.options.index(q.answer))}) {q.answer}"
        else:
            pdf.set_font("Hind", size=9.5)
            pdf.set_text_color(*MUTED)
            ans = "no model answer in the bank; mark by judgement"
        pdf.multi_cell(w - num_w, 5.2, f"Answer: {ans}", align="L", new_x="LMARGIN", new_y="NEXT")
        if q.solution:
            pdf.set_x(pdf.l_margin + num_w)
            pdf.set_font("Hind", size=9.5)
            pdf.set_text_color(*MUTED)
            pdf.multi_cell(w - num_w, 4.8, q.solution, align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2.2)


def render_paper(d: PaperDoc, *, key: bool = False) -> bytes:
    now = datetime.now(ZoneInfo("Asia/Dhaka"))
    footer = (f"{d.course} · Set {d.set_label}" + (" · answer key (confidential)" if key else "")
              + f" · {now:%d %b %Y}")
    pdf = RoutinePDF(footer, "P")
    pdf.set_auto_page_break(True, margin=16)
    _header(pdf, d, key)
    groups: list[tuple[str, list[PaperQuestion]]] = []
    for q in d.questions:
        if not groups or groups[-1][0] != q.q_type:
            groups.append((q.q_type, []))
        groups[-1][1].append(q)
    for i, (q_type, qs) in enumerate(groups):
        _group_head(pdf, chr(65 + i), q_type, qs, key)
        for q in qs:
            _question(pdf, q, key)
    return bytes(pdf.output())
