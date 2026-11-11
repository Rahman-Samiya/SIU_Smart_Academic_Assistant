"""Weekly routine grid as an A4 landscape PDF (one page per section, teacher or room).

fpdf2 with HarfBuzz text shaping (uharfbuzz) renders Bangla conjuncts correctly with
the bundled Hind Siliguri font, without any system libraries.
"""
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fpdf import FPDF

from app.schemas.routine import DayOut, SlotOut

HERE = Path(__file__).parent
FONTS = HERE / "fonts"
LOGO = HERE / "assets" / "siu-logo.png"

# Design tokens (same palette as the web app).
NAVY = (14, 35, 65)
MUTED = (85, 102, 121)
LINE = (215, 224, 222)
SKY_SOFT = (224, 239, 249)
SKY = (24, 131, 196)
GREEN_SOFT = (225, 242, 232)
GREEN = (28, 132, 71)
SUNKEN = (243, 246, 245)
DANGER = (194, 65, 45)


@dataclass
class GridItem:
    day: int
    start: int  # slot index
    span: int
    title: str  # e.g. "CSE-301"
    lines: list[str]  # e.g. ["Room 402", "Abdur Rahim"]
    lab: bool = False
    conflict: bool = False


@dataclass
class GridPage:
    title: str
    subtitle: str
    items: list[GridItem] = field(default_factory=list)


class RoutinePDF(FPDF):
    def __init__(self, footer_text: str, orientation: str = "L"):
        super().__init__(orientation=orientation, unit="mm", format="A4")
        self.footer_text = footer_text
        for style, weight in (("", "Regular"), ("B", "Bold")):
            self.add_font("Hind", style=style, fname=str(FONTS / f"HindSiliguri-{weight}.ttf"))
        self.add_font("HindSemi", style="", fname=str(FONTS / "HindSiliguri-SemiBold.ttf"))
        self.set_text_shaping(True)
        self.set_auto_page_break(False)
        self.set_margins(12, 10, 12)

    def footer(self) -> None:
        self.set_y(-9)
        self.set_font("Hind", size=7.5)
        self.set_text_color(*MUTED)
        self.cell(0, 4, self.footer_text, align="L")
        self.set_x(-40)
        self.cell(28, 4, f"Page {self.page_no()}", align="R")


def render_routine_pdf(pages: list[GridPage], days: list[DayOut], slots: list[SlotOut], semester: str) -> bytes:
    now = datetime.now(ZoneInfo("Asia/Dhaka"))
    pdf = RoutinePDF(f"SIU Smart Academic Assistant · {semester} class routine · generated {now:%d %b %Y, %H:%M}")
    work_days = [d for d in days if d.working]
    for page in pages or [GridPage("Class routine", "No classes")]:
        _page(pdf, page, work_days, slots)
    return bytes(pdf.output())


def _page(pdf: RoutinePDF, page: GridPage, days: list[DayOut], slots: list[SlotOut]) -> None:
    pdf.add_page()
    left, right = pdf.l_margin, pdf.w - pdf.r_margin

    # Header: crest, university, title.
    if LOGO.exists():
        pdf.image(str(LOGO), x=left, y=9, w=14, h=14)
    pdf.set_xy(left + 17, 9.5)
    pdf.set_font("Hind", "B", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 4.5, "SYLHET INTERNATIONAL UNIVERSITY")
    pdf.set_xy(left + 17, 14)
    pdf.set_font("Hind", "B", 16)
    pdf.set_text_color(*NAVY)
    pdf.cell(0, 7, page.title)
    pdf.set_xy(left + 17, 21)
    pdf.set_font("Hind", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 4.5, page.subtitle)

    # Grid geometry.
    top = 30
    day_w, gap_w, head_h = 24, 5, 11
    breaks = sum(s.break_after for s in slots)
    slot_w = (right - left - day_w - breaks * gap_w) / max(1, len(slots))
    row_h = min(27, (pdf.h - top - head_h - 13) / max(1, len(days)))
    xs: list[float] = []
    x = left + day_w
    for s in slots:
        xs.append(x)
        x += slot_w + (gap_w if s.break_after else 0)

    # Column headings.
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.2)
    for s, sx in zip(slots, xs):
        pdf.set_fill_color(*SUNKEN)
        pdf.rect(sx, top, slot_w, head_h, style="DF")
        pdf.set_xy(sx, top + 1.2)
        pdf.set_font("HindSemi", size=8)
        pdf.set_text_color(*NAVY)
        pdf.cell(slot_w, 4, s.label, align="C")
        pdf.set_xy(sx, top + 5.4)
        pdf.set_font("Hind", size=7.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(slot_w, 4, f"{s.start:%H:%M}–{s.end:%H:%M}", align="C")
        if s.break_after:
            pdf.set_fill_color(*SUNKEN)
            pdf.rect(sx + slot_w, top, gap_w, head_h + row_h * len(days), style="F")
            with pdf.rotation(90, sx + slot_w + gap_w / 2 + 1.2, top + head_h + row_h * len(days) / 2):
                pdf.set_xy(sx + slot_w + gap_w / 2 - 12 + 1.2, top + head_h + row_h * len(days) / 2 - 2)
                pdf.set_font("Hind", size=7)
                pdf.cell(24, 4, "BREAK", align="C")

    # Day rows and empty cells.
    row_of = {d.day: i for i, d in enumerate(days)}
    for i, d in enumerate(days):
        y = top + head_h + i * row_h
        pdf.set_fill_color(*SUNKEN)
        pdf.rect(left, y, day_w, row_h, style="DF")
        pdf.set_xy(left + 2, y + row_h / 2 - 2.5)
        pdf.set_font("Hind", "B", 9.5)
        pdf.set_text_color(*NAVY)
        pdf.cell(day_w - 4, 5, d.name)
        for sx in xs:
            pdf.rect(sx, y, slot_w, row_h, style="D")

    # Classes (several in one cell are stacked: only happens when a routine has a clash).
    stacks: dict[tuple[int, int], list[GridItem]] = {}
    for it in page.items:
        if it.day in row_of and 0 <= it.start < len(slots):
            stacks.setdefault((it.day, it.start), []).append(it)
    for (day, start), items in stacks.items():
        y0 = top + head_h + row_of[day] * row_h
        h = row_h / len(items)
        for k, it in enumerate(items):
            end = min(len(slots) - 1, it.start + it.span - 1)
            x0 = xs[it.start] + 0.8
            w = xs[end] + slot_w - xs[it.start] - 1.6
            y = y0 + k * h + 0.8
            fill, edge = (GREEN_SOFT, GREEN) if it.lab else (SKY_SOFT, SKY)
            if it.conflict:
                fill, edge = ((250, 226, 221), DANGER)
            pdf.set_fill_color(*fill)
            pdf.set_draw_color(*edge)
            pdf.set_line_width(0.35)
            pdf.rect(x0, y, w, h - 1.6, style="DF", round_corners=True, corner_radius=1.2)
            pdf.set_fill_color(*edge)
            pdf.rect(x0, y, 1.1, h - 1.6, style="F")
            pdf.set_xy(x0 + 2.4, y + 1.2)
            pdf.set_font("Hind", "B", 9 if h > 14 else 7.5)
            pdf.set_text_color(*NAVY)
            pdf.cell(w - 3.5, 4.2, it.title + ("  · LAB" if it.lab else ""))
            pdf.set_font("Hind", size=7.5 if h > 14 else 6.5)
            pdf.set_text_color(*MUTED)
            line_h = 3.5
            for j, line in enumerate(it.lines):
                ly = y + 5.6 + j * line_h
                if ly + line_h > y + h - 1.6:
                    break
                pdf.set_xy(x0 + 2.4, ly)
                pdf.cell(w - 3.5, line_h, line)
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.2)
