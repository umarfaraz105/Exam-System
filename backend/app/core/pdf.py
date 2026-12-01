"""PdfRenderer implementation: ReportLab (pure Python, no system libraries needed).

Every report is a small builder function that receives the same context dict the former HTML templates got and returns
a ReportLab story. All reports share one look: a running header (red rule, KLE badge, institution, report label) and a
footer (institution, generation date, "Page N of M") drawn on every page, section titles, zebra-striped tables whose
header row repeats on continuation pages, and signature blocks.

Fonts: DejaVu Sans (regular + bold) is bundled in `app/assets/fonts`, so output is identical on Windows, macOS, Linux and
Docker and covers accented Latin, Greek, Cyrillic and symbols such as the "front of the room" arrow.

All dynamic text is XML-escaped before it reaches a Paragraph (the PDF equivalent of HTML autoescaping).
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Sequence
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    HRFlowable,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from app.core.timefmt import fmt_range, session_label

# ------------------------------------------------------------------ design tokens

RED = colors.HexColor("#C8102E")
INK = colors.HexColor("#2B2B2B")
HEADING = colors.HexColor("#111111")
MUTED = colors.HexColor("#8A8A8A")
HEAD_BG = colors.HexColor("#F8F8F8")
ZEBRA = colors.HexColor("#F7F7F7")
RULE = colors.HexColor("#DDDDDD")
ROW_RULE = colors.HexColor("#E8E8E8")
GRID_LINE = colors.HexColor("#BBBBBB")
EMPTY_CELL = colors.HexColor("#F5F5F5")
SIGN_LINE = colors.HexColor("#999999")

MARGIN_X = 12 * mm
MARGIN_TOP = 26 * mm  # room for the running header
MARGIN_BOTTOM = 16 * mm  # room for the footer
PORTRAIT = A4
LANDSCAPE = landscape(A4)

FONT = "ExamSans"
FONT_BOLD = "ExamSans-Bold"
_FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


@lru_cache(maxsize=1)
def _register_fonts() -> tuple[str, str]:
    """Register the bundled DejaVu fonts once; fall back to built-in Helvetica if the files are missing."""
    regular, bold = _FONT_DIR / "DejaVuSans.ttf", _FONT_DIR / "DejaVuSans-Bold.ttf"
    if regular.is_file() and bold.is_file():
        pdfmetrics.registerFont(TTFont(FONT, str(regular)))
        pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold)))
        pdfmetrics.registerFontFamily(
            FONT, normal=FONT, bold=FONT_BOLD, italic=FONT, boldItalic=FONT_BOLD
        )
        return FONT, FONT_BOLD
    return "Helvetica", "Helvetica-Bold"


def _text(value: Any) -> str:
    """XML-escape any value for use inside a Paragraph; None becomes an empty string."""
    if value is None:
        return ""
    return escape(_CONTROL_CHARS.sub("", str(value)))


@lru_cache(maxsize=1)
def _styles() -> dict[str, ParagraphStyle]:
    regular, bold = _register_fonts()
    base = ParagraphStyle("base", fontName=regular, fontSize=8.5, leading=11, textColor=INK)
    return {
        "base": base,
        "title": ParagraphStyle(
            "title", parent=base, fontName=bold, fontSize=15, leading=19, textColor=HEADING
        ),
        "sub": ParagraphStyle(
            "sub", parent=base, fontSize=7.5, leading=10, textColor=MUTED, spaceBefore=1.5 * mm
        ),
        "h3": ParagraphStyle(
            "h3",
            parent=base,
            fontName=bold,
            fontSize=10.5,
            leading=14,
            textColor=HEADING,
            spaceBefore=5 * mm,
            spaceAfter=2 * mm,
            keepWithNext=1,
        ),
        "th": ParagraphStyle(
            "th", parent=base, fontName=bold, fontSize=7, leading=9, textColor=MUTED
        ),
        "td": base,
        "td_bold": ParagraphStyle("td_bold", parent=base, fontName=bold, textColor=HEADING),
        "muted": ParagraphStyle("muted", parent=base, textColor=MUTED),
        "note": ParagraphStyle("note", parent=base, textColor=MUTED, spaceBefore=4 * mm),
        "front": ParagraphStyle(
            "front",
            parent=base,
            fontSize=7.5,
            textColor=MUTED,
            alignment=TA_CENTER,
            spaceBefore=1.5 * mm,
        ),
        "sign": ParagraphStyle("sign", parent=base, alignment=TA_CENTER),
        "ticket_big": ParagraphStyle(
            "ticket_big", parent=base, fontName=bold, fontSize=13, leading=16, textColor=HEADING
        ),
        "ticket_right": ParagraphStyle(
            "ticket_right", parent=base, fontSize=8.5, leading=11, alignment=TA_RIGHT
        ),
        "ticket_right_big": ParagraphStyle(
            "ticket_right_big",
            parent=base,
            fontName=bold,
            fontSize=13,
            leading=16,
            textColor=HEADING,
            alignment=TA_RIGHT,
        ),
        "ticket_right_muted": ParagraphStyle(
            "ticket_right_muted", parent=base, textColor=MUTED, alignment=TA_RIGHT
        ),
    }


# ------------------------------------------------------------------ page chrome (header / footer / numbering)


_LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "brand" / "kle-logo.png"
_LOGO_ASPECT = 668 / 642  # width / height of the logo image


def _draw_badge(c: Any, x: float, y: float, w: float, h: float) -> None:
    """The official KLE Tech logo, scaled to height `h` (aspect preserved). Falls back to a plain red tile if the file is missing."""
    c.saveState()
    if _LOGO_PATH.exists():
        c.drawImage(
            str(_LOGO_PATH),
            x,
            y,
            width=h * _LOGO_ASPECT,
            height=h,
            mask="auto",
            preserveAspectRatio=True,
        )
    else:  # pragma: no cover
        c.setFillColor(RED)
        c.roundRect(x, y, w, h, 1.5 * mm, stroke=0, fill=1)
    c.restoreState()


class _Badge(Flowable):  # type: ignore[misc,unused-ignore]
    def __init__(self, w: float = 7.3 * mm, h: float = 7 * mm) -> None:
        super().__init__()
        self.width, self.height = w, h

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:  # noqa: N803
        return self.width, self.height

    def draw(self) -> None:
        _draw_badge(self.canv, 0, 0, self.width, self.height)


class _Chrome(NamedTuple):
    institution: str
    label: str
    generated: str


class _NumberedCanvas(Canvas):  # type: ignore[misc,unused-ignore]
    """Two-pass canvas: pages are held until the end so the footer can print 'Page N of M'."""

    def __init__(self, *args: Any, chrome: _Chrome, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._chrome = chrome
        self._saved_states: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802
        self._saved_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_states)
        for state in self._saved_states:
            self.__dict__.update(state)
            self._draw_chrome(total)
            super().showPage()
        super().save()

    def _draw_chrome(self, total: int) -> None:
        regular, bold = _register_fonts()
        width, height = self._pagesize
        left, right = MARGIN_X, width - MARGIN_X
        chrome = self._chrome

        # header: red rule, badge, institution (left), report label (right)
        rule_y = height - 9 * mm
        self.saveState()
        self.setStrokeColor(RED)
        self.setLineWidth(2.2)
        self.line(left, rule_y, right, rule_y)
        badge_h = 7 * mm
        _draw_badge(self, left, rule_y - 2.5 * mm - badge_h, 7.3 * mm, badge_h)
        base_y = rule_y - 2.5 * mm - badge_h / 2 - 3
        self.setFillColor(HEADING)
        self.setFont(bold, 9.5)
        self.drawString(left + 10 * mm, base_y, _fit(chrome.institution, bold, 9.5, width * 0.55))
        self.setFillColor(MUTED)
        self.setFont(regular, 8)
        self.drawRightString(right, base_y, _fit(chrome.label, regular, 8, width * 0.35))

        # footer: hairline, institution, generated date, page number
        self.setStrokeColor(RULE)
        self.setLineWidth(0.5)
        self.line(left, 12 * mm, right, 12 * mm)
        self.setFillColor(MUTED)
        self.setFont(regular, 7.5)
        self.drawString(left, 8 * mm, _fit(chrome.institution, regular, 7.5, width * 0.4))
        self.drawCentredString(width / 2, 8 * mm, f"Generated {chrome.generated}")
        self.drawRightString(right, 8 * mm, f"Page {self._pageNumber} of {total}")
        self.restoreState()


def _fit(text: str, font: str, size: float, max_width: float) -> str:
    """Trim text with an ellipsis so a very long institution name can never overrun the header."""
    text = _CONTROL_CHARS.sub("", text)
    if pdfmetrics.stringWidth(text, font, size) <= max_width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > max_width:
        text = text[:-1]
    return text.rstrip() + "…"


# ------------------------------------------------------------------ building blocks


class _Report(NamedTuple):
    title: str
    label: str
    pagesize: tuple[float, float]
    story: list[Any]


def _frame_width(pagesize: tuple[float, float]) -> float:
    return float(pagesize[0] - 2 * MARGIN_X)


def _title_block(title: str, sub: str) -> list[Any]:
    s = _styles()
    return [
        Paragraph(_text(title), s["title"]),
        Paragraph(_text(sub.upper()), s["sub"]),
        Spacer(1, 2.5 * mm),
        HRFlowable(width="100%", thickness=0.5, color=RULE, spaceAfter=3 * mm),
    ]


def _empty(message: str) -> Paragraph:
    return Paragraph(_text(message), _styles()["muted"])


def _data_table(
    header: Sequence[str],
    rows: Sequence[Sequence[Any]],
    fractions: Sequence[float],
    width: float,
    *,
    bold_cols: Sequence[int] = (),
    nowrap: Sequence[int] = (),
    box_cols: Sequence[int] = (),
    min_row_height: float | None = None,
) -> Table:
    """A zebra-striped table with a repeating header row. `fractions` are column widths as parts of `width`.

    `nowrap` columns (codes, USNs, dates) are widened to fit their longest value so they never break mid-code;
    the other columns give up the space proportionally. `box_cols` get ruled cell borders (write-in columns)."""
    s = _styles()
    regular, bold = _register_fonts()
    data: list[list[Any]] = [[Paragraph(_text(h).upper(), s["th"]) for h in header]]
    for row in rows:
        data.append(
            [
                Paragraph(_text(v), s["td_bold"] if i in bold_cols else s["td"])
                for i, v in enumerate(row)
            ]
        )
    total = sum(fractions)
    col_widths = _fit_columns(
        [width * f / total for f in fractions], rows, nowrap, bold_cols, regular, bold, width,
        header=header,
    )
    table = Table(
        data,
        colWidths=col_widths,
        rowHeights=[None] + [min_row_height] * len(rows) if min_row_height else None,
        repeatRows=1,
    )
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("LINEBELOW", (0, 0), (-1, 0), 0.7, RULE),
        ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
        ("VALIGN", (0, 1), (-1, -1), "MIDDLE" if min_row_height else "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2 * mm),
        ("TOPPADDING", (0, 0), (-1, 0), 2 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 2 * mm),
        ("TOPPADDING", (0, 1), (-1, -1), 1.6 * mm),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 1.6 * mm),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, ROW_RULE),
    ]
    if rows:
        style.append(("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]))
        for col in box_cols:
            style.append(("LINEBEFORE", (col, 1), (col, -1), 0.4, GRID_LINE))
            style.append(("LINEAFTER", (col, 1), (col, -1), 0.4, GRID_LINE))
    table.setStyle(TableStyle(style))
    return table


def _fit_columns(
    widths: list[float],
    rows: Sequence[Sequence[Any]],
    nowrap: Sequence[int],
    bold_cols: Sequence[int],
    regular: str,
    bold: str,
    total: float,
    header: Sequence[str] = (),
) -> list[float]:
    """Grow `nowrap` columns to their text width (plus cell padding), shrinking the rest to keep the total.
    Every column is also guaranteed to fit its header label on one line."""
    pad = 4 * mm + 2  # left + right cell padding and a hair of slack
    # First pass: enforce header minimums for every column.
    hdr_min: dict[int, float] = {}
    for i, h in enumerate(header):
        need = pdfmetrics.stringWidth(h.upper(), bold, 7) + pad
        if need > widths[i]:
            hdr_min[i] = need
    if hdr_min:
        flexible = [j for j in range(len(widths)) if j not in hdr_min]
        spare = total - sum(hdr_min.values()) - sum(widths[j] for j in flexible if j not in hdr_min)
        # Recompute starting widths so header minimums are respected.
        widths = list(widths)
        for j, need in hdr_min.items():
            widths[j] = need
        # Shrink flexible columns proportionally to give up the space consumed by header expansion.
        old_flex = sum(widths[j] for j in flexible)
        new_spare = total - sum(widths[j] for j in range(len(widths)) if j not in flexible)
        if flexible and old_flex > 0 and new_spare > 0:
            scale = new_spare / old_flex
            for j in flexible:
                widths[j] *= scale
    if not nowrap or not rows:
        return widths
    # Second pass: nowrap data columns must fit their longest value.
    fixed: dict[int, float] = {}
    for i in nowrap:
        font = bold if i in bold_cols else regular
        need = max(pdfmetrics.stringWidth(str(r[i]), font, 8.5) for r in rows) + pad
        fixed[i] = max(widths[i], need)
    flexible = [i for i in range(len(widths)) if i not in fixed]
    spare = total - sum(fixed.values())
    old = sum(widths[i] for i in flexible)
    if flexible and spare > 0 and old > 0:
        scale = spare / old
        return [fixed.get(i, widths[i] * scale) for i in range(len(widths))]
    return [fixed.get(i, widths[i]) for i in range(len(widths))]


def _signatures(labels: Sequence[str], width: float, *, keep: bool = True) -> Flowable:
    """Signature lines pushed to the left/right edges (space-between).

    `keep=True` keeps the block on one page; pass False when nesting it inside another table cell."""
    s = _styles()
    n = len(labels)
    sign_w = 55 * mm
    gap = (width - n * sign_w) / (n - 1) if n > 1 else 0
    widths: list[float] = []
    cells_top: list[Any] = []
    cells: list[Any] = []
    for i, label in enumerate(labels):
        if i:
            widths.append(gap)
            cells_top.append("")
            cells.append("")
        widths.append(sign_w)
        cells_top.append("")
        cells.append(Paragraph(_text(label), s["sign"]))
    table = Table([cells_top, cells], colWidths=widths, rowHeights=[12 * mm, None])
    cmds: list[Any] = [
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 1), (-1, 1), 1 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]
    for i in range(n):
        col = i * 2
        cmds.append(("LINEABOVE", (col, 1), (col, 1), 0.6, SIGN_LINE))
    table.setStyle(TableStyle(cmds))
    return KeepTogether([table]) if keep else table


def _meta_line(*parts: Any) -> str:
    return " · ".join(str(p) for p in parts if p not in (None, ""))


# ------------------------------------------------------------------ seating grid


def _seat_grid(grid: Sequence[Sequence[Any]], width: float, available_height: float) -> Flowable:
    """Room layout: one cell per seat, USN in bold with the course below; empty seats shown greyed out."""
    regular, bold = _register_fonts()
    rows = len(grid)
    cols = max((len(r) for r in grid), default=0)
    if not rows or not cols:
        return _empty("No room layout available.")
    col_w = width / cols
    pad = 0.8 * mm
    avail_w = col_w - 2 * pad - 1.2
    usns = [str(c["display_id"]) for r in grid for c in r if c]
    courses = [str(c["course"]) for r in grid for c in r if c]
    widest_usn = max((pdfmetrics.stringWidth(u, bold, 1) for u in usns), default=1.0)
    usn_size = max(4.5, min(7.5, avail_w / max(widest_usn, 0.1)))
    cell_style = ParagraphStyle(
        "cell",
        fontName=regular,
        fontSize=usn_size - 0.5,
        leading=usn_size + 1.2,
        alignment=TA_CENTER,
        textColor=INK,
    )
    empty_style = ParagraphStyle(
        "cell_empty", parent=cell_style, textColor=colors.HexColor("#BBBBBB")
    )
    data: list[list[Any]] = []
    empties: list[tuple[int, int]] = []
    for ri, row in enumerate(grid):
        out: list[Any] = []
        for ci in range(cols):
            cell = row[ci] if ci < len(row) else None
            if cell:
                out.append(
                    Paragraph(
                        f'<font name="{bold}" size="{usn_size:.1f}" color="#111111">'
                        f"{_text(cell['display_id'])}</font><br/>{_text(cell['course'])}",
                        cell_style,
                    )
                )
            else:
                out.append(Paragraph("–", empty_style))
                empties.append((ci, ri))
        data.append(out)
    # Normal rooms fit USN + course on one line each; very wide rooms (up to 50 columns are allowed) wrap inside the
    # cell, so make sure the row is tall enough for every wrapped line instead of letting text spill over.
    leading = usn_size + 1.2
    usn_lines = max(
        (-(-pdfmetrics.stringWidth(u, bold, usn_size) // avail_w) for u in usns), default=1
    )
    course_lines = max(
        (-(-pdfmetrics.stringWidth(c, regular, usn_size - 0.5) // avail_w) for c in courses),
        default=1,
    )
    needed = (max(usn_lines, 1) + max(course_lines, 1)) * leading + 1.5 * mm
    row_h = max(needed, 6.5 * mm, min(11 * mm, available_height / rows))
    table = Table(data, colWidths=[col_w] * cols, rowHeights=[row_h] * rows)
    style: list[Any] = [
        ("GRID", (0, 0), (-1, -1), 0.5, GRID_LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), pad),
        ("RIGHTPADDING", (0, 0), (-1, -1), pad),
        ("TOPPADDING", (0, 0), (-1, -1), 0.6 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6 * mm),
    ]
    style += [("BACKGROUND", (ci, ri), (ci, ri), EMPTY_CELL) for ci, ri in empties]
    table.setStyle(TableStyle(style))
    return table


def _seating_sections(
    blocks: Sequence[dict[str, Any]],
    pagesize: tuple[float, float],
    default_date: Any = None,
    default_session: Any = None,
) -> list[Any]:
    """One page per block: title, meta line, seat grid, 'front of the room', course list."""
    s = _styles()
    width = _frame_width(pagesize)
    frame_h = pagesize[1] - MARGIN_TOP - MARGIN_BOTTOM
    story: list[Any] = []
    for i, b in enumerate(blocks):
        if i:
            story.append(PageBreak())
        story += _title_block(
            f"Seating chart · block {b['block_no']}",
            _meta_line(
                b.get("date") or default_date,
                _sess(b.get("session") or default_session),
                f"room {b['room_no']}, {b['building']}",
                f"{b['count']} students",
            ),
        )
        story.append(_seat_grid(b["grid"], width, frame_h - 48 * mm))
        story.append(Paragraph("▲ front of the room", s["front"]))
        story.append(
            Paragraph(f"Courses: {_text(', '.join(str(c) for c in b['courses']))}", s["note"])
        )
    return story


# ------------------------------------------------------------------ reports


def _timetable_table(rows: list[Any], width: float) -> Any:
    return _data_table(
        ["Date", "Session", "Time", "Course", "Course name", "Dept", "Sem.", "No."],
        [
            [
                r["date"],
                _sess(r["session"]),
                _time_range(r.get("start_time"), r.get("end_time")),
                r["course_code"],
                r["name"],
                r.get("department") or "-",
                r["semester"] if r.get("semester") else "-",
                r["students"],
            ]
            for r in rows
        ],
        [0.12, 0.09, 0.19, 0.13, 0.27, 0.07, 0.05, 0.08],
        width,
        bold_cols=(3,),
        nowrap=(0, 1, 2, 3),
    )


def _timetable(ctx: dict[str, Any]) -> _Report:
    s = _styles()
    width = _frame_width(PORTRAIT)
    year = ctx["academic_year"]
    sections = ctx.get("sections") or []
    rows = ctx.get("rows") or []

    if sections:
        # Semester-wise or year-wise: each section gets a heading and its own table.
        story = _title_block(
            "Final examination timetable",
            _meta_line(ctx["institution"], f"Academic year {year}"),
        )
        for i, sec in enumerate(sections):
            if i:
                story.append(PageBreak())
            story.append(Paragraph(_text(sec["label"]), s["h3"]))
            if sec["rows"]:
                story.append(_timetable_table(sec["rows"], width))
            else:
                story.append(_empty("No exams for this group."))
        if not sections:
            story.append(_empty("No published timetable for this academic year."))
    elif rows:
        # Flat list (legacy / no grouping info).
        story = _title_block(
            "Final examination timetable",
            _meta_line(ctx["institution"], f"Academic year {year}"),
        )
        story.append(_timetable_table(rows, width))
    else:
        story = _title_block(
            "Final examination timetable",
            _meta_line(ctx["institution"], f"Academic year {year}"),
        )
        story.append(_empty("No published timetable for this academic year."))

    story.append(_signatures(["Exam Section", "Principal"], width))
    return _Report(
        "Final examination timetable", f"Examination timetable · {year}", PORTRAIT, story
    )


def _time_range(start: Any, end: Any, empty: str = "") -> str:
    """12-hour display range for a machine `HH:MM` pair (the context keeps 24-hour; only the drawn text changes)."""
    return fmt_range(start, end) or empty


def _sess(value: Any) -> str:
    """`AM` / `PM` for a session code (FN / AN / MORNING / AFTERNOON); the codes are never drawn."""
    return session_label(value, short=True)


def _duty_roster(ctx: dict[str, Any]) -> _Report:
    s = _styles()
    width = _frame_width(PORTRAIT)
    year = ctx["academic_year"]
    story = _title_block(
        "Invigilation duty roster", _meta_line(ctx["institution"], f"Academic year {year}")
    )
    sessions = ctx.get("sessions") or []
    if sessions:
        for sess in sessions:
            story.append(Paragraph(_text(f"{sess['date']} · {_sess(sess['session'])}"), s["h3"]))
            story.append(
                _data_table(
                    ["Duty", "Faculty", "Department", "Block / room / scope"],
                    [
                        [r["duty_label"], r["name"], r.get("department") or "-", r["where"]]
                        for r in sess["rows"]
                    ],
                    [0.22, 0.28, 0.20, 0.30],
                    width,
                    bold_cols=(1,),
                )
            )
    else:
        story.append(_empty("No published duty roster for this academic year."))
    story.append(_signatures(["Exam Section", "Principal"], width))
    return _Report("Invigilation duty roster", f"Duty roster · {year}", PORTRAIT, story)


def _attendance(ctx: dict[str, Any]) -> _Report:
    s = _styles()
    width = _frame_width(PORTRAIT)
    story: list[Any] = []
    blocks = ctx.get("blocks") or []
    for i, b in enumerate(blocks):
        if i:
            story.append(PageBreak())
        story += _title_block(
            f"Attendance sheet · block {b['block_no']}",
            _meta_line(
                b["date"],
                _sess(b["session"]),
                f"room {b['room_no']}, {b['building']}",
                f"{b['count']} students",
            ),
        )
        story.append(
            _data_table(
                ["#", "Seat", "SRN", "Name", "Course", "Answer book no.", "Signature"],
                [
                    [
                        n,
                        f"R{st['row']}-S{st['col']}",
                        st["display_id"],
                        st["name"],
                        st["course"],
                        "",
                        "",
                    ]
                    for n, st in enumerate(b["students"], start=1)
                ],
                [0.06, 0.10, 0.17, 0.25, 0.12, 0.15, 0.15],
                width,
                bold_cols=(2,),
                nowrap=(0, 1, 2, 4),
                box_cols=(5, 6),
                min_row_height=7.5 * mm,
            )
        )
        story.append(
            Paragraph("Present: ______ &nbsp; Absent: ______ &nbsp; Malpractice: ______", s["note"])
        )
        story.append(_signatures(["Room supervisor", "Chief superintendent"], width))
    if not blocks:
        story.append(_empty("No seated students in this session."))
    return _Report("Attendance sheets", "Attendance sheets", PORTRAIT, story)


def _seating(ctx: dict[str, Any]) -> _Report:
    blocks = ctx.get("blocks") or []
    if blocks:
        story = _seating_sections(blocks, LANDSCAPE)
    else:
        story = [_empty("No confirmed seating for this academic year.")]
    return _Report("Seating charts", "Seating charts", LANDSCAPE, story)


def _seating_chart(ctx: dict[str, Any]) -> _Report:
    story = _seating_sections(ctx["blocks"], LANDSCAPE, ctx.get("date"), ctx.get("session"))
    label = _meta_line("Seating chart", ctx.get("date"), _sess(ctx.get("session")))
    return _Report("Seating charts", label, LANDSCAPE, story)


def _hall_ticket_card(t: dict[str, Any], institution: str, year: str, width: float) -> Flowable:
    s = _styles()
    fractions = [0.12, 0.10, 0.20, 0.13, 0.20, 0.08, 0.17]
    col_w = [width * f for f in fractions]
    inner_w = width - 8 * mm

    left = Table(
        [
            [
                _Badge(),
                [
                    Paragraph("Hall ticket", s["ticket_big"]),
                    Paragraph(_text(_meta_line(institution, year).upper()), s["sub"]),
                ],
            ]
        ],
        colWidths=[14 * mm, inner_w * 0.5 - 14 * mm],
    )
    left.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    right = [
        Paragraph(_text(t["display_id"]), s["ticket_right_big"]),
        Paragraph(_text(t["name"]), s["ticket_right"]),
        Paragraph(_text(t["department"]), s["ticket_right_muted"]),
    ]
    head = Table([[left, right]], colWidths=[inner_w * 0.5, inner_w * 0.5])
    head.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    header = ["Date", "Session", "Time", "Course", "Building / room", "Block", "Seat"]
    data: list[list[Any]] = [[head] + [""] * 6]
    data.append([Paragraph(h.upper(), s["th"]) for h in header])
    for seat in t["seats"]:
        data.append(
            [
                Paragraph(_text(seat["date"]), s["td"]),
                Paragraph(_text(_sess(seat["session"])), s["td"]),
                Paragraph(
                    _text(_time_range(seat.get("start_time"), seat.get("end_time"), "-")), s["td"]
                ),
                Paragraph(
                    _text(
                        seat["course_code"]
                        + (
                            f" (formerly {', '.join(seat['formerly'])})"
                            if seat.get("formerly")
                            else ""
                        )
                    ),
                    s["td_bold"],
                ),
                Paragraph(_text(f"{seat['building']} / {seat['room_no']}"), s["td"]),
                Paragraph(_text(seat["block_no"]), s["td"]),
                Paragraph(_text(f"Row {seat['row']}, seat {seat['col']}"), s["td"]),
            ]
        )
    data.append([_signatures(["Student", "Exam Section"], inner_w, keep=False)] + [""] * 6)
    last = len(data) - 1
    table = Table(data, colWidths=col_w, repeatRows=2)
    table.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, RULE),
                ("LINEABOVE", (0, 0), (-1, 0), 2.25, RED),
                ("SPAN", (0, 0), (-1, 0)),
                ("SPAN", (0, last), (-1, last)),
                ("LEFTPADDING", (0, 0), (-1, -1), 2 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2 * mm),
                ("TOPPADDING", (0, 0), (-1, 0), 4 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 4 * mm),
                ("LEFTPADDING", (0, 0), (0, 0), 4 * mm),
                ("LEFTPADDING", (0, last), (0, last), 4 * mm),
                ("BACKGROUND", (0, 1), (-1, 1), HEAD_BG),
                ("LINEBELOW", (0, 1), (-1, 1), 0.7, RULE),
                ("VALIGN", (0, 1), (-1, -2), "TOP"),
                ("TOPPADDING", (0, 1), (-1, -2), 1.6 * mm),
                ("BOTTOMPADDING", (0, 1), (-1, -2), 1.6 * mm),
                ("LINEBELOW", (0, 2), (-1, -2), 0.4, ROW_RULE),
                ("TOPPADDING", (0, last), (-1, last), 0),
                ("BOTTOMPADDING", (0, last), (-1, last), 3 * mm),
            ]
        )
    )
    return table


def _hall_ticket(ctx: dict[str, Any]) -> _Report:
    width = _frame_width(PORTRAIT)
    year = ctx["academic_year"]
    tickets = ctx.get("tickets") or []
    story: list[Any] = []
    for t in tickets:
        story.append(KeepTogether([_hall_ticket_card(t, ctx["institution"], year, width)]))
        story.append(Spacer(1, 6 * mm))
    if not tickets:
        story.append(_empty("No seats allocated yet."))
    return _Report("Hall tickets", f"Hall tickets · {year}", PORTRAIT, story)


def _order(ctx: dict[str, Any]) -> _Report:
    """A formal order: HTML from an (admin-replaceable) Jinja2 template, drawn through the safe HTML subset."""
    from app.core.html_pdf import Converter  # local: only orders need it

    regular, bold = _register_fonts()
    story = Converter(_frame_width(PORTRAIT), regular, bold).convert(str(ctx.get("html", "")))
    return _Report(
        str(ctx.get("title") or "Order"),
        str(ctx.get("label") or "Order"),
        PORTRAIT,
        story or [_empty(" ")],
    )


_REPORTS: dict[str, Callable[[dict[str, Any]], _Report]] = {
    "timetable": _timetable,
    "duty_roster": _duty_roster,
    "attendance": _attendance,
    "seating": _seating,
    "seating_chart": _seating_chart,
    "hall_ticket": _hall_ticket,
    "order": _order,
}


# ------------------------------------------------------------------ renderer


class ReportLabRenderer:
    """Turns a named report plus its context dict into PDF bytes."""

    def render(self, report: str, context: dict[str, Any]) -> bytes:
        try:
            builder = _REPORTS[report]
        except KeyError:
            raise ValueError(
                f"Unknown PDF report {report!r}; expected one of {sorted(_REPORTS)}"
            ) from None
        institution = str(context.get("institution") or "Exam Section")
        built = builder({**context, "institution": institution})
        chrome = _Chrome(institution, built.label, datetime.now().strftime("%d %b %Y"))

        buf = io.BytesIO()
        doc = BaseDocTemplate(
            buf,
            pagesize=built.pagesize,
            leftMargin=MARGIN_X,
            rightMargin=MARGIN_X,
            topMargin=MARGIN_TOP,
            bottomMargin=MARGIN_BOTTOM,
            title=built.title,
            author=institution,
            subject=built.label,
            creator="Exam Management System",
            pageCompression=1,
        )
        frame = Frame(
            doc.leftMargin,
            doc.bottomMargin,
            doc.width,
            doc.height,
            id="body",
            leftPadding=0,
            rightPadding=0,
            topPadding=0,
            bottomPadding=0,
        )
        doc.addPageTemplates([PageTemplate(id="main", frames=[frame])])
        doc.build(
            built.story,
            canvasmaker=lambda *a, **kw: _NumberedCanvas(*a, chrome=chrome, **kw),
        )
        return buf.getvalue()


def get_renderer() -> ReportLabRenderer:
    return ReportLabRenderer()
