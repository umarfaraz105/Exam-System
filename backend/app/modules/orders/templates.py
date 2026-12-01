"""Order templates: built-in defaults in `app/templates/orders/*.html`, replaceable per institution by an admin upload
(stored in `order_template`, so every API replica sees the same version; no file volume needed).

Rendering is Jinja2 in a **sandbox** (`ImmutableSandboxedEnvironment`): templates cannot reach Python internals
(`__class__`, `__globals__`, ...), cannot change data, and see only plain dicts/lists/strings. HTML autoescaping is on
and undefined placeholders are errors (`StrictUndefined`), so a typo is caught when the template is uploaded, not when
300 orders are generated. The HTML output is then drawn by `app.core.html_pdf` (a safe subset; nothing is fetched).
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from jinja2 import FunctionLoader, StrictUndefined, TemplateError, TemplateSyntaxError
from jinja2.exceptions import SecurityError
from jinja2.sandbox import ImmutableSandboxedEnvironment
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.pdf import get_renderer
from app.models import OrderTemplate, OrderType

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "templates" / "orders"
NAMES = ("base", "supervision", "qp_setting", "valuation")
FOR_TYPE = {
    OrderType.SUPERVISION: "supervision",
    OrderType.QP_SETTING: "qp_setting",
    OrderType.VALUATION: "valuation",
}
TITLE = {
    OrderType.SUPERVISION: "Supervision duty order",
    OrderType.QP_SETTING: "Question paper setting order",
    OrderType.VALUATION: "Valuation order",
}
MAX_BYTES = 200_000


class TemplateInvalid(ValueError):
    """The uploaded template cannot be used; the message says why (with the line number when known)."""


def default_source(name: str) -> str:
    if name not in NAMES:
        raise KeyError(name)
    return (DEFAULT_DIR / f"{name}.html").read_text(encoding="utf-8")


def overrides(session: Session, inst: int) -> dict[str, OrderTemplate]:
    return {
        t.name: t
        for t in session.scalars(select(OrderTemplate).where(OrderTemplate.institution_id == inst))
    }


def sources(session: Session, inst: int, replace: dict[str, str] | None = None) -> dict[str, str]:
    """Effective source of every template (override if present, else default); `replace` simulates an upload."""
    over = overrides(session, inst)
    out = {n: (over[n].content if n in over else default_source(n)) for n in NAMES}
    out.update(replace or {})
    return out


def environment(srcs: dict[str, str]) -> ImmutableSandboxedEnvironment:
    def load(name: str) -> str | None:
        return srcs.get(name.removesuffix(".html"))

    return ImmutableSandboxedEnvironment(
        loader=FunctionLoader(load),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def template_hash(srcs: dict[str, str], otype: OrderType) -> str:
    """Changes whenever the order's template or the shared base changes (so orders are regenerated)."""
    h = hashlib.sha256()
    for n in ("base", FOR_TYPE[otype]):
        h.update(n.encode() + b"\0" + srcs[n].encode() + b"\0")
    return h.hexdigest()


def render_html(srcs: dict[str, str], otype: OrderType, ctx: dict[str, Any]) -> str:
    return environment(srcs).get_template(FOR_TYPE[otype] + ".html").render(**ctx)


def render_pdf(srcs: dict[str, str], otype: OrderType, ctx: dict[str, Any]) -> bytes:
    html = render_html(srcs, otype, ctx)
    return get_renderer().render(
        "order",
        {
            "html": html,
            "title": f"{TITLE[otype]} {ctx.get('order_no', '')}".strip(),
            "label": TITLE[otype],
            "institution": ctx.get("institution"),
        },
    )


# ------------------------------------------------------------------ sample data (validation + preview)


def sample_context(otype: OrderType) -> dict[str, Any]:
    common: dict[str, Any] = {
        "institution": "KLE Technological University",
        "college": {
            "name": "KLE Technological University",
            "address": "Dr. M. S. Sheshgiri Campus, Belagavi",
        },
        "academic_year": "2025-26",
        "order_no": "EXAM/2025-26/SUP/0001",
        "issue_date": "02 Nov 2026",
        "revision": 0,
        "revised": False,
        "faculty": {
            "name": "Dr. Sample Faculty",
            "department": "CSE",
            "email": "sample@demo.edu",
            "years": 12,
            "is_hod": False,
            "is_dean": False,
            "is_phd": True,
        },
        "signatory": {"name": "Principal", "title": "Principal"},
        "reference_prefix": "EXAM",
    }
    if otype == OrderType.SUPERVISION:
        duties = [
            {
                "date": "2026-11-02",
                "date_text": "02 Nov 2026",
                "day": "Monday",
                "session": "FN",
                "session_label": "AM session",
                "start_time": "09:30",
                "end_time": "12:30",
                "start_time_label": "9:30 AM",
                "end_time_label": "12:30 PM",
                "duty_type": "SUPERVISOR",
                "duty_label": "Room supervisor",
                "where": "Block 1 · EC E101",
                "block_no": 1,
                "room_no": "E101",
                "building": "EC",
                "scope": None,
            },
            {
                "date": "2026-11-04",
                "date_text": "04 Nov 2026",
                "day": "Wednesday",
                "session": "AN",
                "session_label": "PM session",
                "start_time": "14:00",
                "end_time": "17:00",
                "start_time_label": "2:00 PM",
                "end_time_label": "5:00 PM",
                "duty_type": "RELIEVER",
                "duty_label": "Reliever",
                "where": "Blocks 1-5",
                "block_no": None,
                "room_no": None,
                "building": None,
                "scope": "Blocks 1-5",
            },
        ]
        return {
            **common,
            "duties": duties,
            "total_duties": len(duties),
            "report_minutes_before": 30,
        }
    courses = [
        {
            "course_code": "CSE301",
            "course_name": "CSE Core 1",
            "department": "CSE",
            "credits": 4,
            "max_marks": 100,
            "duration": "3 h",
            "due_date": "20 Oct 2026",
            "remarks": "",
            "scripts": 110,
            "exam_date": "11 Nov 2026",
        },
    ]
    if otype == OrderType.QP_SETTING:
        return {
            **common,
            "order_no": "EXAM/2025-26/QPS/0001",
            "courses": courses,
            "total": len(courses),
        }
    return {
        **common,
        "order_no": "EXAM/2025-26/VAL/0001",
        "courses": courses,
        "total": len(courses),
        "total_scripts": 110,
    }


def validate(session: Session, inst: int, name: str, content: str) -> None:
    """Reject a template that does not parse, uses unknown placeholders, breaks the sandbox, or cannot be drawn."""
    if name not in NAMES:
        raise TemplateInvalid(f"Unknown template '{name}'. Templates: {', '.join(NAMES)}")
    if not content.strip():
        raise TemplateInvalid("The template is empty")
    if len(content.encode()) > MAX_BYTES:
        raise TemplateInvalid(f"The template is larger than {MAX_BYTES // 1000} kB")
    srcs = sources(session, inst, {name: content})
    types = [t for t, n in FOR_TYPE.items() if n == name] if name != "base" else list(FOR_TYPE)
    for otype in types:
        try:
            render_pdf(srcs, otype, sample_context(otype))
        except TemplateSyntaxError as exc:
            where = f" (in {exc.name or name}, line {exc.lineno})" if exc.lineno else ""
            raise TemplateInvalid(f"Syntax error{where}: {exc.message}") from exc
        except SecurityError as exc:
            raise TemplateInvalid(f"Not allowed in templates: {exc}") from exc
        except TemplateError as exc:  # UndefinedError and friends
            raise TemplateInvalid(f"{TITLE[otype]}: {exc}") from exc
        except (
            Exception
        ) as exc:  # the drawing step (e.g. malformed markup ReportLab cannot lay out)
            raise TemplateInvalid(
                f"{TITLE[otype]}: the template renders but cannot be drawn ({exc.__class__.__name__}: {exc})"
            ) from exc
