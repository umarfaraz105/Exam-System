"""PDF renderer tests (ReportLab). Pure unit tests: no database, no network, no system libraries.

Every report is rendered with data shaped exactly like the services produce, then read back with pdfplumber to check
content, pagination, page numbering, orientation and that no text ever spills past the page margins.
"""

import io
import re
import sys
import threading
import time
from typing import Any

import pdfplumber

from app.core.pdf import MARGIN_X, get_renderer

INST = "KLE Technological University"
YEAR = "2026-27"
NAMES = ["Aarav Patil", "Meera Kulkarni", "Sneha R. Hegde", "Rohan Deshpande", "Ananya Joshi"]


# ------------------------------------------------------------------ data builders (same shapes as the services)


def tt_rows(n: int) -> list[dict[str, Any]]:
    return [
        {
            "date": f"2026-11-{2 + i // 2:02d}",
            "session": "FN" if i % 2 == 0 else "AN",
            "start_time": "09:30" if i % 2 == 0 else "14:00",
            "end_time": "12:30" if i % 2 == 0 else "17:00",
            "course_code": f"21ECSC{300 + i}",
            "name": f"Subject {i} & Applications",
            "department": "CSE",
            "semester": (i % 8) + 1,
            "students": 20 + i,
        }
        for i in range(n)
    ]


def block(i: int, rows: int = 6, cols: int = 5, fill: float = 1.0) -> dict[str, Any]:
    grid: list[list[Any]] = [[None] * cols for _ in range(rows)]
    students = []
    n = 0
    for r in range(1, rows + 1):
        for c in range(1, cols + 1):
            n += 1
            if (n % 10) / 10 < fill:
                s = {
                    "usn": f"1KE23CS{i:02d}{n:03d}"[:10],
                    "display_id": f"1KE23CS{i:02d}{n:03d}"[:10],
                    "course": "21ECSC301" if n % 2 else "21ECSC302",
                    "row": r,
                    "col": c,
                    "name": NAMES[n % len(NAMES)],
                }
                grid[r - 1][c - 1] = s
                students.append(s)
    return {
        "id": i,
        "block_no": i,
        "date": "2026-11-02",
        "session": "FN",
        "room_no": f"R{100 + i}",
        "building": "Main Building",
        "count": len(students),
        "courses": sorted({s["course"] for s in students}),
        "students": students,
        "grid": grid,
    }


def seats(n: int) -> list[dict[str, Any]]:
    return [
        {
            "date": f"2026-11-{2 + i % 25:02d}",
            "session": "FN",
            "start_time": "09:30",
            "end_time": "12:30",
            "course_code": f"21ECSC{300 + i}",
            "building": "Main Building",
            "room_no": "R101",
            "block_no": 3,
            "row": 2,
            "col": 4,
        }
        for i in range(n)
    ]


def ticket(i: int, n_seats: int = 5) -> dict[str, Any]:
    return {
        "usn": f"1KE23CS{i:03d}",
        "display_id": f"1KE23CS{i:03d}",
        "name": NAMES[i % len(NAMES)],
        "department": "CSE",
        "seats": seats(n_seats),
    }


def duty_sessions(n_sessions: int, n_rows: int) -> list[dict[str, Any]]:
    return [
        {
            "date": f"2026-11-{2 + i:02d}",
            "session": "FN",
            "rows": [
                {
                    "duty_label": "Supervisor",
                    "name": NAMES[j % len(NAMES)],
                    "department": None if j % 3 == 0 else "ECE",
                    "where": f"Block {j} · Main Building R{100 + j}",
                }
                for j in range(n_rows)
            ],
        }
        for i in range(n_sessions)
    ]


# ------------------------------------------------------------------ helpers


def pages_text(pdf: bytes) -> list[str]:
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        return [(p.extract_text() or "") for p in doc.pages]


def check_pdf(pdf: bytes, *, landscape: bool = False) -> list[str]:
    """Structural checks that must hold for every report; returns the text of each page."""
    assert pdf[:5] == b"%PDF-" and pdf.rstrip().endswith(b"%%EOF")
    texts = []
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        total = len(doc.pages)
        assert total >= 1
        for n, page in enumerate(doc.pages, start=1):
            assert (page.width > page.height) == landscape
            text = page.extract_text() or ""
            texts.append(text)
            assert f"Page {n} of {total}" in text  # footer + page numbering on every page
            assert INST in text  # running header / footer carry the institution
            for ch in page.chars:  # nothing may spill past the margins or off the page
                assert ch["x0"] >= MARGIN_X - 1.5, (n, ch["text"], ch["x0"])
                assert ch["x1"] <= page.width - MARGIN_X + 1.5, (n, ch["text"], ch["x1"])
                assert 0 <= ch["top"] and ch["bottom"] <= page.height
    return texts


def render(report: str, ctx: dict[str, Any]) -> bytes:
    return get_renderer().render(report, {"institution": INST, **ctx})


# ------------------------------------------------------------------ per-report tests


def test_timetable_content_and_pagination() -> None:
    rows = tt_rows(80)
    pdf = render("timetable", {"academic_year": YEAR, "rows": rows})
    texts = check_pdf(pdf)
    assert len(texts) > 1  # 80 rows paginate
    full = "\n".join(texts)
    assert "Final examination timetable" in full and "ACADEMIC YEAR 2026-27" in full
    for r in rows:
        assert r["course_code"] in full, r["course_code"]  # codes never break across lines
    assert "9:30 AM – 12:30 PM" in full and "2:00 PM – 5:00 PM" in full
    assert "Subject 3 & Applications" in full  # ampersand escaped, not swallowed
    assert all("DATE" in t and "COURSE" in t for t in texts)  # header row repeats on every page
    assert "Exam Section" in texts[-1] and "Principal" in texts[-1]


def test_table_headers_are_never_split_mid_word() -> None:
    """A narrow column must not break a header label like SESSION into 'SESSIO' / 'N'."""
    tt = check_pdf(render("timetable", {"academic_year": YEAR, "rows": tt_rows(3)}))[0]
    for h in ["DATE", "SESSION", "TIME", "COURSE", "COURSE NAME", "DEPT", "SEM.", "NO."]:
        assert h in tt, h
    duty = check_pdf(
        render("duty_roster", {"academic_year": YEAR, "sessions": duty_sessions(1, 2)})
    )[0]
    for h in ["DUTY", "FACULTY", "DEPARTMENT", "BLOCK / ROOM / SCOPE"]:
        assert h in duty, h
    att = check_pdf(render("attendance", {"blocks": [block(1, 2, 2)]}))[0]
    for h in ["SEAT", "USN", "NAME", "COURSE", "ANSWER BOOK", "SIGNATURE"]:
        assert h in att, h
    tix = check_pdf(render("hall_ticket", {"academic_year": YEAR, "tickets": [ticket(1)]}))[0]
    for h in ["DATE", "SESSION", "TIME", "COURSE", "BUILDING / ROOM", "BLOCK", "SEAT"]:
        assert h in tix, h


def test_timetable_empty_state() -> None:
    texts = check_pdf(render("timetable", {"academic_year": YEAR, "rows": []}))
    assert "No published timetable for this academic year." in texts[0]
    assert "Exam Section" in texts[0] and "Principal" in texts[0]


def test_timetable_missing_end_time() -> None:
    rows = tt_rows(1)
    rows[0]["end_time"] = ""
    texts = check_pdf(render("timetable", {"academic_year": YEAR, "rows": rows}))
    assert "9:30 AM" in texts[0] and "9:30 AM –" not in texts[0]


def test_duty_roster_groups_and_empty_state() -> None:
    sessions = duty_sessions(6, 14)
    texts = check_pdf(render("duty_roster", {"academic_year": YEAR, "sessions": sessions}))
    full = "\n".join(texts)
    assert "Invigilation duty roster" in full
    for s in sessions:
        assert f"{s['date']} · {'AM' if s['session'] == 'FN' else 'PM'}" in full
    assert "Block 13 · Main Building R113" in full
    assert (
        "Supervisor Aarav Patil - Block 0 · Main Building R100" in full
    )  # missing department shows "-"
    assert "No published" not in full
    empty = check_pdf(render("duty_roster", {"academic_year": YEAR, "sessions": []}))
    assert "No published duty roster for this academic year." in empty[0]


def test_attendance_sheets() -> None:
    blocks = [block(1, 10, 6), block(2, 8, 5)]
    texts = check_pdf(render("attendance", {"blocks": blocks}))
    full = "\n".join(texts)
    for b in blocks:
        assert f"Attendance sheet · block {b['block_no']}" in full
        assert f"{b['count']} STUDENTS" in full
        for s in b["students"]:
            assert s["usn"] in full, s["usn"]
    assert "Present: ______" in full and "Malpractice: ______" in full
    assert "Room supervisor" in full and "Chief superintendent" in full
    assert "R1-S1" in full  # seat label format
    # each block starts on a fresh page, and long blocks repeat the table header
    firsts = [i for i, t in enumerate(texts) if "Attendance sheet · block" in t]
    assert len(firsts) == 2
    assert all("ANSWER BOOK" in t for t in texts if "R1-S1" in t or "R5-S" in t)


def test_attendance_header_repeats_across_pages() -> None:
    texts = check_pdf(render("attendance", {"blocks": [block(1, 20, 6)]}))
    assert len(texts) >= 2
    assert all("SIGNATURE" in t for t in texts)


def test_attendance_empty_state() -> None:
    texts = check_pdf(render("attendance", {"blocks": []}))
    assert "No seated students in this session." in texts[0]


def test_seating_report_is_landscape_with_every_seat() -> None:
    blocks = [block(1, 8, 10), block(2, 12, 8, fill=0.6)]
    texts = check_pdf(render("seating", {"blocks": blocks}), landscape=True)
    full = "\n".join(texts)
    assert len(texts) >= 2
    for b in blocks:
        assert f"Seating chart · block {b['block_no']}" in full
        for s in b["students"]:
            assert s["usn"] in full, s["usn"]
    assert "front of the room" in full and "Courses: 21ECSC301, 21ECSC302" in full


def test_seating_empty_state() -> None:
    texts = check_pdf(render("seating", {"blocks": []}), landscape=True)
    assert "No confirmed seating for this academic year." in texts[0]


def test_seating_chart_single_session() -> None:
    b = block(7, 8, 6)
    texts = check_pdf(
        render("seating_chart", {"date": "2026-11-02", "session": "FN", "blocks": [b]}),
        landscape=True,
    )
    assert "Seating chart · block 7" in texts[0]
    assert "2026-11-02 · AM" in texts[0]
    for s in b["students"]:
        assert s["usn"] in texts[0]


def card_titles(text: str) -> int:
    """Count ticket cards ('Hall ticket') without counting the running header 'Hall tickets · year'."""
    return len(re.findall(r"Hall ticket(?!s)", text))


def test_seating_chart_blocks_without_own_date_use_session_defaults() -> None:
    """The service's chart blocks carry no per-block date/session: the session-level values fill the title line."""
    b = block(3, 4, 4)
    for key in ("date", "session", "students"):
        del b[key]
    texts = check_pdf(
        render("seating_chart", {"date": "2026-11-05", "session": "AN", "blocks": [b]}),
        landscape=True,
    )
    assert "2026-11-05 · PM · ROOM R103" in texts[0]


def test_hall_tickets() -> None:
    tickets = [ticket(i) for i in range(1, 8)]
    texts = check_pdf(render("hall_ticket", {"academic_year": YEAR, "tickets": tickets}))
    full = "\n".join(texts)
    assert card_titles(full) == 7  # one title per ticket: no card is split across pages
    for t in tickets:
        assert t["usn"] in full and t["name"] in full
    assert full.count("Row 2, seat 4") == 35
    assert full.count("Student") >= 7 and full.count("Exam Section") >= 7
    assert "BLOCK" in full  # header not split mid-word by a narrow column


def test_hall_ticket_with_many_exams_splits_across_pages() -> None:
    texts = check_pdf(render("hall_ticket", {"academic_year": YEAR, "tickets": [ticket(1, 60)]}))
    assert len(texts) >= 2
    full = "\n".join(texts)
    assert "21ECSC359" in full  # last of 60 seats present
    assert all("DATE" in t for t in texts)  # table header repeats


def test_hall_ticket_empty_state() -> None:
    texts = check_pdf(render("hall_ticket", {"academic_year": YEAR, "tickets": []}))
    assert "No seats allocated yet." in texts[0]


def test_hall_ticket_missing_times_show_dash() -> None:
    t = ticket(1, 1)
    t["seats"][0]["start_time"] = None
    t["seats"][0]["end_time"] = None
    texts = check_pdf(render("hall_ticket", {"academic_year": YEAR, "tickets": [t]}))
    assert "2026-11-02 AM - 21ECSC300" in texts[0]


# ------------------------------------------------------------------ robustness


def test_markup_and_unicode_are_rendered_literally() -> None:
    evil = "<b>Bold</b> & <script>alert(1)</script> &amp; é ñ ü Ω"
    rows = tt_rows(1)
    rows[0]["name"] = evil
    texts = check_pdf(render("timetable", {"academic_year": YEAR, "rows": rows}))
    flat = " ".join(texts[0].split())
    assert "<b>Bold</b>" in flat and "<script>alert(1)</script>" in flat
    assert "&amp;" in flat and "é ñ ü Ω" in flat


def test_none_values_and_control_characters_do_not_crash() -> None:
    rows = tt_rows(2)
    rows[0]["department"] = None
    rows[1]["name"] = "Bad\x00name\x07 here"
    texts = check_pdf(render("timetable", {"academic_year": YEAR, "rows": rows}))
    assert "Badname here" in texts[0]


def test_very_long_unbroken_text_wraps_inside_its_cell() -> None:
    rows = tt_rows(1)
    rows[0]["name"] = "X" * 200
    rows[0]["department"] = "D" * 60
    check_pdf(render("timetable", {"academic_year": YEAR, "rows": rows}))
    d = duty_sessions(1, 1)
    d[0]["rows"][0]["where"] = "W" * 300
    check_pdf(render("duty_roster", {"academic_year": YEAR, "sessions": d}))


def test_very_long_institution_name_is_trimmed_in_header() -> None:
    long_name = "Karnataka Lingayat Education Society " * 6
    pdf = get_renderer().render(
        "timetable", {"institution": long_name, "academic_year": YEAR, "rows": tt_rows(3)}
    )
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        page = doc.pages[0]
        assert all(c["x1"] <= page.width - MARGIN_X + 1.5 for c in page.chars)
        assert "…" in (page.extract_text() or "")


def test_missing_institution_falls_back() -> None:
    pdf = get_renderer().render("timetable", {"institution": "", "academic_year": YEAR, "rows": []})
    assert "Exam Section" in pages_text(pdf)[0]


def test_seat_grid_realistic_shapes_keep_every_usn_intact() -> None:
    for rows, cols in [(1, 1), (3, 12), (30, 3), (12, 12), (15, 16)]:
        b = block(1, rows, cols)
        texts = check_pdf(render("seating", {"blocks": [b]}), landscape=True)
        full = "\n".join(texts)
        assert all(s["usn"] in full for s in b["students"]), (rows, cols)


def test_seat_grid_extreme_shapes_stay_inside_the_page() -> None:
    """Rooms may be up to 50 x 50: USNs may wrap inside narrow cells, but nothing may overflow or crash."""
    for rows, cols in [(3, 40), (30, 30), (50, 50)]:
        texts = check_pdf(render("seating", {"blocks": [block(1, rows, cols)]}), landscape=True)
        assert len(texts) <= 6, (rows, cols, len(texts))


def test_seat_grid_with_no_cells() -> None:
    b = block(1, 1, 1)
    b["grid"] = []
    b["students"] = []
    b["count"] = 0
    b["courses"] = []
    check_pdf(render("seating", {"blocks": [b]}), landscape=True)


def test_unknown_report_is_rejected() -> None:
    try:
        get_renderer().render("no_such_report", {})
    except ValueError as exc:
        assert "no_such_report" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_metadata() -> None:
    with pdfplumber.open(
        io.BytesIO(render("timetable", {"academic_year": YEAR, "rows": []}))
    ) as doc:
        meta = doc.metadata
    assert meta["Title"] == "Final examination timetable" and meta["Author"] == INST


def test_concurrent_rendering_is_safe() -> None:
    results: list[bytes] = []
    errors: list[BaseException] = []

    def work(i: int) -> None:
        try:
            results.append(render("attendance", {"blocks": [block(i, 6, 5)]}))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(1, 9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and len(results) == 8
    for pdf in results:
        check_pdf(pdf)


# ------------------------------------------------------------------ scale (matches the service-level size guards)


def test_four_hundred_block_seating_pdf_is_fast_enough() -> None:
    """SEATING_PDF_MAX_BLOCKS is 400: the largest synchronous export must stay quick."""
    blocks = [block(i, 8, 8) for i in range(1, 401)]
    start = time.perf_counter()
    pdf = render("seating", {"blocks": blocks})
    elapsed = time.perf_counter() - start
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        assert len(doc.pages) == 400
    assert elapsed < 60, f"took {elapsed:.1f}s"


def test_large_hall_ticket_batch() -> None:
    texts = check_pdf(
        render(
            "hall_ticket", {"academic_year": YEAR, "tickets": [ticket(i) for i in range(1, 201)]}
        )
    )
    assert card_titles("\n".join(texts)) == 200


def test_weasyprint_is_not_needed() -> None:
    render("timetable", {"academic_year": YEAR, "rows": tt_rows(2)})
    assert "weasyprint" not in sys.modules
