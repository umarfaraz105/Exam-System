# reports module

Exports (Engine 4, first slice): CSV and PDF for the timetable, seating, duty roster, faculty workload, attendance sheets,
hall tickets, and a zip of all deliverables. PDFs are drawn with ReportLab by `app/core/pdf.py` (pure Python: no system libraries, same output on Windows, macOS,
Linux and Docker). All reports share one look: running header, footer with `Page N of M`, zebra tables whose header row
repeats on every page, and signature blocks. To change a layout, edit the matching builder in `app/core/pdf.py`
(`_timetable`, `_duty_roster`, `_attendance`, `_seating`, `_seating_chart`, `_hall_ticket`); fonts live in
`app/assets/fonts` (DejaVu Sans, bundled). `tests/test_pdf.py` renders every report and checks content, pagination and
margins.

- `service.py`: all exports; reads committed data only (published timetable, confirmed seating, published duty roster).
- `ops.py`: the exam-office hall checklist (ready, seating printed, attendance printed) stored in `hall_readiness`.
- `router.py`: `/reports/*`, `/ops/*`, `/me/hall-ticket.pdf`.
