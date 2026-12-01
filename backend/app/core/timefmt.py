"""The one place where a time of day or an exam session is turned into text a person reads (Phase 10D).

People see 12-hour times (`9:30 AM`, `2:00 PM`) and "AM session" / "PM session". Machines keep 24-hour `HH:MM`, the enum
values `MORNING` / `AFTERNOON` and the codes `FN` / `AN` (API fields, database, CSV import and export, idempotency keys):
never pass a display string back into those. No screen, PDF, order template or notification formats a time on its own.

`frontend/src/lib/time.ts` has the same three functions; both are tested against `shared/time_format_cases.json`.
"""

from __future__ import annotations

import re
from datetime import datetime, time

_HHMM = re.compile(r"^(\d{1,2}):(\d{2})(?::\d{2})?$")
_AM = {"MORNING", "FN", "AM"}
_PM = {"AFTERNOON", "AN", "PM"}


def fmt_time(t: time | datetime | str | None) -> str:
    """`9:30 AM`, `12:00 PM` (noon), `12:00 AM` (midnight). None or empty gives ''. A value that is not a time is returned as is."""
    if t is None or t == "":
        return ""
    if isinstance(t, (time, datetime)):
        hour, minute = t.hour, t.minute
    else:
        m = _HHMM.match(str(t).strip())
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            return str(t)
        hour, minute = int(m.group(1)), int(m.group(2))
    return f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


def fmt_range(start: time | datetime | str | None, end: time | datetime | str | None) -> str:
    """`9:30 AM – 12:30 PM`; only the start when there is no end; '' when there is no start."""
    s = fmt_time(start)
    if not s:
        return ""
    e = fmt_time(end)
    return f"{s} – {e}" if e else s


def session_label(shift: object, short: bool = False) -> str:
    """`AM session` / `PM session` (or `AM` / `PM` when short) for MORNING/FN and AFTERNOON/AN. Unknown text is returned as is, None gives ''."""
    if shift is None or shift == "":
        return ""
    raw = str(getattr(shift, "value", shift))
    key = raw.strip().upper()
    part = "AM" if key in _AM else "PM" if key in _PM else None
    if part is None:
        return raw
    return part if short else f"{part} session"
