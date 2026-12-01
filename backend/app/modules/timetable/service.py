"""Timetable engine service: drafts (auto/upload), validation, publish, postponement, emergency holidays."""

import csv
import io
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import delete, func, insert, or_, select
from sqlalchemy.orm import Session

from app.core.cache import invalidate_prefix
from app.core.rules_store import load_rules
from app.core.storage import get_storage
from app.models import (
    Course,
    CourseAlias,
    CourseRegistration,
    DraftSource,
    DraftStatus,
    Exam,
    ExamSession,
    Holiday,
    Notification,
    Role,
    Room,
    Shift,
    Student,
    TimetableDraft,
    User,
)
from app.modules.audit import service as audit
from app.modules.timetable import coverage, csv_import, ocr, solver, table_ocr, terms
from app.modules.timetable.params import course_params
from app.modules.timetable.rules import CourseInfo, Placed, TimetableContext, run_rules


class ConflictError(Exception):
    """Operation cannot be done without breaking a hard rule; carries a report."""

    def __init__(self, message: str, report: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.report = report or {}


# ---------- context loading ----------


def _alias_terms(session: Session, inst: int) -> list[terms.Alias]:
    return [
        terms.Alias(a.old_code, a.new_code, a.effective_from_year)
        for a in session.scalars(select(CourseAlias).where(CourseAlias.institution_id == inst))
    ]


def load_enrolment(
    session: Session, inst: int, year: str, with_prior_backlog: bool = False
) -> dict[str, set[str]]:
    """course_code -> usn for APPROVED registrations. Codes are resolved through aliases, so a
    student registered under an old code is counted under the code the timetable uses. With no
    aliases this is the plain grouping it always was."""
    aliases = _alias_terms(session, inst)
    start_year = int(year[:4]) if aliases else 0
    out: dict[str, set[str]] = defaultdict(set)
    year_clause = CourseRegistration.academic_year == year
    if with_prior_backlog:
        # Semester drafts: a failed paper from an earlier year still clashes with this year's papers.
        year_clause = or_(
            year_clause,
            (CourseRegistration.academic_year < year)
            & CourseRegistration.registration_type.in_(sorted(terms.BACKLOG_TYPES)),
        )
    for code, usn in session.execute(
        select(CourseRegistration.course_code, CourseRegistration.usn).where(
            CourseRegistration.institution_id == inst,
            year_clause,
            CourseRegistration.status == "APPROVED",
        )
    ):
        out[terms.canonical_code(code, start_year, aliases) if aliases else code].add(usn)
    return out


def load_term_regs(session: Session, inst: int, year: str) -> list[terms.Reg]:
    """Phase 12B: APPROVED registrations as Reg rows, codes resolved through aliases.

    Regular rows come from the draft's year. Backlog and repeat rows come from every earlier year:
    a failed paper stays pending until it is cleared, so it is not tied to one year (confirmed in
    ADR 0019 D4). The overlap rule and backlog placement both use this union."""
    aliases = _alias_terms(session, inst)
    start_year = int(year[:4])
    out: list[terms.Reg] = []
    for usn, code, sem, rtype in session.execute(
        select(
            CourseRegistration.usn,
            CourseRegistration.course_code,
            CourseRegistration.semester,
            CourseRegistration.registration_type,
        ).where(
            CourseRegistration.institution_id == inst,
            CourseRegistration.status == "APPROVED",
            or_(
                CourseRegistration.academic_year == year,
                (CourseRegistration.academic_year < year)
                & (CourseRegistration.registration_type.in_(sorted(terms.BACKLOG_TYPES))),
            ),
        )
    ):
        if sem < 1:
            continue
        out.append(
            terms.Reg(
                usn,
                terms.canonical_code(code, start_year, aliases),
                int(sem),
                (rtype or terms.REGULAR).upper(),
            )
        )
    return out


def load_courses(session: Session, inst: int) -> dict[str, CourseInfo]:
    return {
        c.course_code: CourseInfo(c.course_code, c.name, c.credits, c.is_design, c.marks)
        for c in session.scalars(select(Course).where(Course.institution_id == inst))
    }


def load_holidays(session: Session, inst: int) -> set[date]:
    return set(session.scalars(select(Holiday.date).where(Holiday.institution_id == inst)))


def slot_capacity(session: Session, inst: int) -> int:
    return int(
        session.scalar(
            select(
                func.coalesce(func.sum(func.coalesce(Room.usable_capacity, Room.capacity)), 0)
            ).where(Room.institution_id == inst)
        )
        or 0
    )


def min_gap(cfg: dict[str, str]) -> int:
    """Soft minimum gap in days (0 when the rule is disabled)."""
    if cfg.get("rule.min_gap_between_papers.enabled", "true").lower() != "true":
        return 0
    return max(0, int(cfg.get("exam.min_gap_days", "1")))


def blocked_weekdays(cfg: dict[str, str]) -> set[int]:
    if cfg.get("rule.no_exam_on_weekdays.enabled", "true").lower() != "true":
        return set()
    return {int(x) for x in cfg.get("rule.no_exam_on_weekdays.days", "6").split(",") if x.strip()}


def allowed_dates(cfg: dict[str, str], start: date, end: date, holidays: set[date]) -> list[date]:
    skip = blocked_weekdays(cfg)
    days, d = [], start
    while d <= end:
        if d.weekday() not in skip and d not in holidays:
            days.append(d)
        d += timedelta(days=1)
    return days


def _parse_iso(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)) if v else None
    except ValueError:
        return None


def build_context(
    session: Session, inst: int, year: str, entries: list[dict[str, Any]], scope: str = ""
) -> TimetableContext:
    cfg = load_rules(session, inst)
    enrol = load_enrolment(session, inst, year, with_prior_backlog=bool(scope and scope.isdigit()))
    placements, incomplete = [], []
    for i, e in enumerate(entries):
        d = _parse_iso(e.get("date"))
        sh = Shift(e["shift"]) if e.get("shift") in Shift.__members__ else None
        if d and sh:
            placements.append(Placed(i, str(e["course_code"]).upper(), d, sh))
        else:
            incomplete.append((i, str(e["course_code"]).upper()))
    return TimetableContext(
        placements,
        enrol,
        load_courses(session, inst),
        load_holidays(session, inst),
        slot_capacity(session, inst),
        cfg,
        set(enrol),
        incomplete,
    )


def student_pairs(session: Session) -> list[tuple[str, int]]:
    """Every (department, semester) that has students. These are the semesters a draft must cover."""
    rows = session.execute(select(Student.department, Student.semester).distinct()).all()
    return [(str(dept), int(sem)) for dept, sem in rows]


def validate_entries(
    session: Session, inst: int, year: str, entries: list[dict[str, Any]], scope: str = ""
) -> dict[str, Any]:
    report = run_rules(build_context(session, inst, year, entries, scope))
    report["coverage"] = coverage.compute_coverage(entries, student_pairs(session))
    return report


# ---------- drafts ----------


def create_auto_draft(
    session: Session, user: User, year: str, start: date, end: date, scope: str = ""
) -> TimetableDraft:
    d = TimetableDraft(
        institution_id=user.institution_id,
        academic_year=year,
        scope=scope,
        source=DraftSource.AUTO,
        created_by=user.id,
        params={"start_date": start.isoformat(), "end_date": end.isoformat()},
    )
    session.add(d)
    session.flush()
    audit.record(session, user, "timetable.draft.auto", f"timetable_draft:{d.id}", None, d.params)
    session.commit()
    return d


def create_upload_draft(
    session: Session,
    user: User,
    year: str,
    filename: str,
    data: bytes,
    scope: str = "",
    department: str = "",
    semesters: list[int] | None = None,
    base_draft_id: int | None = None,
) -> TimetableDraft:
    """Upload a timetable file. department/semesters restrict the CSV rows accepted.
    base_draft_id appends this file to an existing draft: its rows for the same department and
    semester are replaced, and every other row is kept."""
    ext = filename.lower().rsplit(".", 1)[-1]
    params: dict[str, Any] = {"filename": filename}
    if department.strip():
        params["department"] = department.strip()
    if semesters:
        params["semesters"] = sorted(set(semesters))
    if base_draft_id is not None:
        params["base_draft_id"] = base_draft_id
    d = TimetableDraft(
        institution_id=user.institution_id,
        academic_year=year,
        scope=scope,
        source=DraftSource.UPLOAD,
        created_by=user.id,
        params=params,
    )
    session.add(d)
    session.flush()
    d.storage_key = get_storage().save(f"timetable/{user.institution_id}/{d.id}.{ext}", data)
    audit.record(
        session,
        user,
        "timetable.draft.upload",
        f"timetable_draft:{d.id}",
        None,
        {"filename": filename},
    )
    session.commit()
    return d


def _progress(session: Session, d: TimetableDraft, pct: int) -> None:
    d.progress = pct
    session.commit()


def run_draft_job(session: Session, draft_id: int, ocr_engine: Any | None = None) -> TimetableDraft:
    """Background job body. Idempotent: READY/PUBLISHED drafts are returned unchanged; failures can be retried."""
    d = session.get(TimetableDraft, draft_id)
    if d is None:
        raise ValueError(f"draft {draft_id} not found")
    if d.status in (DraftStatus.READY, DraftStatus.PUBLISHED, DraftStatus.SUPERSEDED):
        return d
    d.status, d.error = DraftStatus.RUNNING, None
    _progress(session, d, 5)
    try:
        entries = (
            _auto_entries(session, d)
            if d.source == DraftSource.AUTO
            else _upload_entries(session, d, ocr_engine)
        )
    except (ConflictError, ValueError) as exc:
        d.status, d.error = DraftStatus.FAILED, str(exc)
        session.commit()
        return d
    base = None
    try:
        if d.source == DraftSource.UPLOAD:
            entries, base = _merge_base(session, d, entries)
    except ValueError as exc:
        d.status, d.error = DraftStatus.FAILED, str(exc)
        session.commit()
        return d
    d.entries = entries
    _progress(session, d, 80)
    d.validation = validate_entries(session, d.institution_id, d.academic_year, entries, d.scope)
    d.status, d.progress = DraftStatus.READY, 100
    if base is not None:
        base.status = DraftStatus.SUPERSEDED
    session.commit()
    return d


def _selection(d: TimetableDraft) -> tuple[str, list[int]]:
    params = d.params or {}
    return str(params.get("department", "")), [int(x) for x in params.get("semesters", [])]


def _merge_base(
    session: Session, d: TimetableDraft, entries: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], TimetableDraft | None]:
    """Append mode: keep the base draft's rows except those for the same (department, semester)."""
    base_id = (d.params or {}).get("base_draft_id")
    if base_id is None:
        return entries, None
    base = session.get(TimetableDraft, base_id)
    if (
        base is None
        or base.institution_id != d.institution_id
        or base.academic_year != d.academic_year
    ):
        raise ValueError("The draft to add to was not found for this academic year")
    return coverage.merge_rows(base.entries or [], entries), base


def _registration_semesters(session: Session, d: TimetableDraft) -> dict[str, set[int]]:
    """Semesters each course is registered in for this year (drives the #backlog-candidate tag)."""
    out: dict[str, set[int]] = defaultdict(set)
    for code, sem in session.execute(
        select(CourseRegistration.course_code, CourseRegistration.semester).where(
            CourseRegistration.institution_id == d.institution_id,
            CourseRegistration.academic_year == d.academic_year,
        )
    ):
        out[code].add(sem)
    return dict(out)


def _check_ocr_accuracy(session: Session, d: TimetableDraft, accuracy: float) -> None:
    """Record the OCR accuracy estimate on the draft; alert active admins when it is below threshold."""
    from app.core.ocr_config import OCR_ACCURACY_THRESHOLD

    d.params = {**(d.params or {}), "ocr_accuracy": round(accuracy, 3)}
    if accuracy >= OCR_ACCURACY_THRESHOLD:
        return
    admins = session.scalars(
        select(User.id).where(
            User.institution_id == d.institution_id,
            User.role == Role.ADMIN,
            User.is_active.is_(True),
        )
    ).all()
    pct = round(accuracy * 100)
    for uid in admins:
        key = f"timetable-ocr-accuracy:{d.id}:{uid}"
        if (
            session.scalar(select(Notification.id).where(Notification.idempotency_key == key))
            is not None
        ):
            continue
        session.add(
            Notification(
                institution_id=d.institution_id,
                user_id=uid,
                type="timetable.ocr_low_accuracy",
                payload={
                    "draft_id": d.id,
                    "accuracy": round(accuracy, 3),
                    "threshold": OCR_ACCURACY_THRESHOLD,
                    "message": {
                        "title": "Timetable OCR accuracy is low",
                        "body": (
                            f"About {pct}% of the rows read from this timetable passed the checks "
                            f"(threshold {round(OCR_ACCURACY_THRESHOLD * 100)}%). Review every row before publishing."
                        ),
                    },
                },
                status="PENDING",
                idempotency_key=key,
            )
        )
    session.flush()


def _semester_entries(
    session: Session, d: TimetableDraft, cfg: dict[str, str]
) -> list[dict[str, Any]]:
    """Phase 12B: one semester (scope = semester number). Stage 1 solves REGULAR papers only.
    Stage 2 places BACKLOG/REPEAT papers into free slots without moving them. Unplaced backlog
    papers are stored on the draft and block publish until resolved."""
    assert d.params and d.scope
    term = terms.term_of(int(d.scope))
    regular, backlog = terms.split_for_term(
        load_term_regs(session, d.institution_id, d.academic_year), term
    )
    if not regular and not backlog:
        raise ConflictError(
            "No approved registrations for this semester; upload registrations first."
        )
    dates = allowed_dates(
        cfg,
        date.fromisoformat(d.params["start_date"]),
        date.fromisoformat(d.params["end_date"]),
        load_holidays(session, d.institution_id),
    )
    cap = slot_capacity(session, d.institution_id)
    _progress(session, d, 20)
    res = (
        solver.solve(
            regular,
            dates,
            cap,
            float(cfg["timetable.solver_time_limit_s"]),
            min_gap_days=min_gap(cfg),
        )
        if regular
        else solver.SolveResult("OPTIMAL")
    )
    if res.status not in ("OPTIMAL", "FEASIBLE"):
        raise ConflictError(res.explanation)
    reg_assign = {c: (dt, sh.value) for c, (dt, sh) in res.assignment.items()}
    slots = [(dt, sh.value) for dt in dates for sh in solver.SHIFTS]
    placed = terms.place_backlog(reg_assign, regular, backlog, slots, cap)
    clash = terms.overlaps(
        {c: s[0] for c, s in reg_assign.items()},
        regular,
        {c: s[0] for c, s in placed.assign.items()},
        backlog,
    )
    if clash:
        raise ConflictError(
            f"{len(clash)} student(s) would have a regular and a backlog paper on the same day",
            {"overlaps": [o.__dict__ | {"on": o.on.isoformat()} for o in clash]},
        )
    d.method = f"cp-sat:{res.status}+backlog"
    d.params = {
        **d.params,
        "stats": res.stats,
        "unfit_backlog": [
            {
                "course_code": u.course_code,
                "reason": u.reason,
                "nearest_free": (
                    {"date": u.nearest_free[0].isoformat(), "shift": u.nearest_free[1]}
                    if u.nearest_free
                    else None
                ),
            }
            for u in placed.unfit
        ],
    }
    out = [
        {
            "course_code": c,
            "date": dt.isoformat(),
            "shift": sh,
            "confidence": 1.0,
            "low_confidence": False,
            "source": "auto",
            "paper": "REGULAR",
        }
        for c, (dt, sh) in reg_assign.items()
    ] + [
        {
            "course_code": c,
            "date": dt.isoformat(),
            "shift": sh,
            "confidence": 1.0,
            "low_confidence": False,
            "source": "auto",
            "paper": "BACKLOG",
        }
        for c, (dt, sh) in placed.assign.items()
    ]
    return sorted(out, key=lambda e: (e["date"], e["shift"], e["course_code"]))


def _auto_entries(session: Session, d: TimetableDraft) -> list[dict[str, Any]]:
    assert d.params
    cfg = load_rules(session, d.institution_id)
    if d.scope and d.scope.isdigit():
        return _semester_entries(session, d, cfg)
    enrol = load_enrolment(session, d.institution_id, d.academic_year)
    if not enrol:
        raise ConflictError(
            "No course registrations for this academic year; upload registrations first."
        )
    dates = allowed_dates(
        cfg,
        date.fromisoformat(d.params["start_date"]),
        date.fromisoformat(d.params["end_date"]),
        load_holidays(session, d.institution_id),
    )
    _progress(session, d, 20)
    res = solver.solve(
        enrol,
        dates,
        slot_capacity(session, d.institution_id),
        float(cfg["timetable.solver_time_limit_s"]),
        min_gap_days=min_gap(cfg),
    )
    d.method = f"cp-sat:{res.status}"
    d.params = {**d.params, "stats": res.stats}
    if res.status not in ("OPTIMAL", "FEASIBLE"):
        raise ConflictError(res.explanation)
    return [
        {
            "course_code": c,
            "date": dt.isoformat(),
            "shift": sh.value,
            "confidence": 1.0,
            "low_confidence": False,
            "source": "auto",
        }
        for c, (dt, sh) in sorted(
            res.assignment.items(), key=lambda kv: (kv[1][0], kv[1][1].value, kv[0])
        )
    ]


def _upload_entries(
    session: Session, d: TimetableDraft, ocr_engine: Any | None
) -> list[dict[str, Any]]:
    assert d.storage_key
    data = get_storage().load(d.storage_key)
    cfg = load_rules(session, d.institution_id)
    known = set(load_courses(session, d.institution_id))
    if d.storage_key.endswith(".csv"):
        d.method = "csv"
        text = data.decode("utf-8-sig")
        header = next(csv.reader(io.StringIO(text)), [])
        if csv_import.detect_format(header) == "full":
            # Department-wise file: parsed directly, never through OCR. Any bad row rejects the file.
            parsed = csv_import.parse_full_csv(text, known_codes=known)
            if parsed.errors:
                raise ValueError(csv_import.summarize(parsed.errors))
            selection = _selection(d)
            issues = csv_import.restrict(parsed.rows, selection[0], selection[1])
            if issues:
                raise ValueError(csv_import.summarize(issues))
            return parsed.rows
        if _selection(d)[0] or _selection(d)[1]:
            raise ValueError(
                "Department and semester selection needs the department-wise CSV (10 columns)"
            )
        rows = csv.DictReader(io.StringIO(text))
        entries = []
        for r in rows:
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
            if "course_code" not in r:
                raise ValueError("CSV needs columns: course_code,date,shift")
            dt, sh = (
                ocr.parse_date(r.get("date", "")),
                ocr.parse_shift(r.get("shift", ""))
                or (
                    Shift(r["shift"].upper())
                    if r.get("shift", "").upper() in Shift.__members__
                    else None
                ),
            )
            entries.append(
                {
                    "course_code": r["course_code"].upper(),
                    "date": dt.isoformat() if dt else None,
                    "shift": sh.value if sh else None,
                    "confidence": 1.0 if dt and sh else 0.5,
                    "low_confidence": not (dt and sh),
                    "source": "csv",
                }
            )
        return entries
    _progress(session, d, 15)
    if _selection(d)[0] or _selection(d)[1]:
        # OCR rows carry no department or semester, so a filter cannot be applied to them.
        raise ValueError(
            "Department and semester selection works only with the department-wise CSV"
        )
    engine = ocr_engine
    if engine is None:
        from app.core.config import settings as _settings

        if _settings.ocr_engine == "v2":
            engine = ocr.OcrV2Engine(
                dpi=_settings.ocr_dpi, grid_success_threshold=_settings.ocr_grid_success_threshold
            )
    lines, method = ocr.extract_lines(data, engine)
    d.method = method
    accuracy = getattr(engine, "last_accuracy", None)
    if method == "ocr" and accuracy is not None:
        _check_ocr_accuracy(session, d, float(accuracy))
    if method == "ocr" and getattr(engine, "last_source", None) == "table":
        # Table OCR keeps structure: program, department, semester, times, joint and repeated papers.
        allow = json.loads(cfg["timetable.allow_list"])
        entries, import_log = table_ocr.plan_rows(
            getattr(engine, "last_rows", []),
            allow,
            known,
            academic_year=d.academic_year,
            registration_semesters=_registration_semesters(session, d),
            low_threshold=float(cfg["timetable.ocr_low_confidence"]),
        )
        d.params = {**(d.params or {}), "import_log": import_log}
        return entries
    _progress(session, d, 60)
    entries = ocr.parse_timetable_lines(
        lines,
        known,
        float(cfg["timetable.ocr_low_confidence"]),
        accept_pattern_codes=ocr.pattern_codes_allowed(ocr_engine) and method == "ocr",
    )
    if not entries:
        raise ValueError(
            "No course codes recognised in the uploaded timetable. Check the file or enter rows manually."
        )
    return entries


def update_entries(
    session: Session, user: User, d: TimetableDraft, entries: list[dict[str, Any]]
) -> TimetableDraft:
    """Admin corrections from the review grid. Edited cells become confidence 1.0; revalidates."""
    if d.status != DraftStatus.READY:
        raise ConflictError(f"Draft is {d.status.value}; only READY drafts can be edited")
    before = {"entries": len(d.entries or [])}
    old = d.entries or []
    new = []
    for i, e in enumerate(entries):
        o = old[i] if i < len(old) else {}
        changed = any(str(e.get(k)) != str(o.get(k)) for k in ("course_code", "date", "shift"))
        new.append(
            {
                "course_code": str(e["course_code"]).upper(),
                "date": e.get("date"),
                "shift": e.get("shift"),
                "confidence": 1.0 if changed or not o else o.get("confidence", 1.0),
                "low_confidence": False if changed or not o else o.get("low_confidence", False),
                "edited": bool(changed or o.get("edited")),
            }
        )
    d.entries = new
    d.validation = validate_entries(session, d.institution_id, d.academic_year, new, d.scope)
    audit.record(
        session,
        user,
        "timetable.draft.edit",
        f"timetable_draft:{d.id}",
        before,
        {"entries": len(new)},
    )
    session.commit()
    return d


# ---------- notifications ----------


def _user_ids_for_usns(session: Session, usns: set[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    lst = sorted(usns)
    for i in range(0, len(lst), 5000):
        for uid, usn in session.execute(
            select(User.id, User.usn).where(User.usn.in_(lst[i : i + 5000]))
        ):
            if usn:
                out[usn] = uid
    return out


def queue_notifications(
    session: Session,
    inst: int,
    usns: set[str],
    ntype: str,
    payload: dict[str, Any],
    key_prefix: str,
) -> int:
    """Bulk-create PENDING notifications (delivery is Phase 7). Idempotent via unique idempotency_key."""
    uids = _user_ids_for_usns(session, usns)
    keys = {f"{key_prefix}:{uid}": uid for uid in uids.values()}
    existing: set[str] = set()
    kl = list(keys)
    for i in range(0, len(kl), 5000):
        existing |= set(
            session.scalars(
                select(Notification.idempotency_key).where(
                    Notification.idempotency_key.in_(kl[i : i + 5000])
                )
            )
        )
    rows = [
        {
            "institution_id": inst,
            "user_id": uid,
            "type": ntype,
            "payload": payload,
            "status": "PENDING",
            "idempotency_key": k,
        }
        for k, uid in keys.items()
        if k not in existing
    ]
    for i in range(0, len(rows), 5000):
        session.execute(insert(Notification), rows[i : i + 5000])
    return len(rows)


# ---------- publish ----------


DEFAULT_SESSIONS = {Shift.MORNING: time(9, 30), Shift.AFTERNOON: time(14, 0)}


def load_sessions(session: Session, inst: int) -> dict[Shift, time]:
    """Session start times from the admin-editable exam_session table (falls back to FN 09:30 / AN 14:00)."""
    rows = {
        r.shift: r.start_time
        for r in session.scalars(select(ExamSession).where(ExamSession.institution_id == inst))
    }
    return {sh: rows.get(sh, default) for sh, default in DEFAULT_SESSIONS.items()}


def update_session_time(
    session: Session, user: User, code: str, hhmm: str, apply_to_published: bool
) -> dict[str, Any]:
    """Edit a session start time (FN/AN). Optionally re-time already published exams of that shift."""
    shift = {"FN": Shift.MORNING, "AN": Shift.AFTERNOON}.get(code)
    if shift is None:
        raise LookupError("Unknown session code; use FN or AN")
    start = time(int(hhmm[:2]), int(hhmm[3:]))
    row = session.scalar(
        select(ExamSession).where(
            ExamSession.institution_id == user.institution_id, ExamSession.shift == shift
        )
    )
    before = {"start_time": row.start_time.strftime("%H:%M") if row else None}
    if row is None:
        session.add(
            ExamSession(
                institution_id=user.institution_id, code=code, shift=shift, start_time=start
            )
        )
    else:
        row.start_time = start
    affected = 0
    if apply_to_published:
        for e in session.scalars(
            select(Exam).where(Exam.institution_id == user.institution_id, Exam.shift == shift)
        ):
            e.start_time, e.end_time = start, end_time_of(start, e.duration_hours)
            affected += 1
    audit.record(
        session,
        user,
        "session.update",
        f"exam_session:{code}",
        before,
        {"start_time": hhmm, "applied_to_published_exams": affected},
    )
    session.commit()
    invalidate_prefix("timetable:")
    return {"code": code, "start_time": hhmm, "applied_to_published_exams": affected}


def end_time_of(start: time, duration_hours: float) -> time:
    """End time = start + exam duration (minutes derived from the credits config)."""
    return (
        datetime.combine(date.today(), start) + timedelta(minutes=round(duration_hours * 60))
    ).time()


def publish(
    session: Session, user: User, d: TimetableDraft, confirm_missing_semesters: bool = False
) -> dict[str, Any]:
    """Validate then write Exam rows (replacing the year's previous timetable) in one transaction. Idempotent.

    Refuses while a department/semester that has students has no exam, unless the admin confirms.
    """
    if d.status == DraftStatus.PUBLISHED:
        return {"status": "PUBLISHED", "exams": len(d.entries or []), "already_published": True}
    if d.status != DraftStatus.READY:
        raise ConflictError(f"Draft is {d.status.value}, not READY")

    # Check cycle status before publishing
    if d.scope:
        from app.core.cycle import Cycle
        from app.modules.cycle import service as cycle_service

        cycle_obj = Cycle(d.academic_year, d.scope)
        term = cycle_obj.term()
        if term:  # Only check if scope maps to a term
            try:
                cycle_service.verify_cycle_open(session, d.institution_id, d.academic_year, term)
            except cycle_service.ConflictError as exc:
                raise ConflictError(str(exc)) from exc

    unfit = (d.params or {}).get("unfit_backlog") or []
    if unfit:
        raise ConflictError(
            f"{len(unfit)} backlog paper(s) could not be placed; resolve them before publishing",
            {"unfit_backlog": unfit},
        )
    report = validate_entries(session, d.institution_id, d.academic_year, d.entries or [], d.scope)
    d.validation = report
    if not report["ok"]:
        session.commit()
        raise ConflictError("Timetable violates hard rules; fix them before publishing", report)
    gaps = report.get("coverage", {}).get("missing", [])
    if gaps and not confirm_missing_semesters:
        session.commit()
        raise ConflictError(
            f"{len(gaps)} department/semester pair(s) have students but no exam; "
            "confirm to publish without them",
            {"coverage": report["coverage"]},
        )
    if gaps:
        d.params = {**(d.params or {}), "coverage_confirmed_missing": gaps}
        audit.record(
            session,
            user,
            "timetable.publish.missing_confirmed",
            f"timetable_draft:{d.id}",
            None,
            {"missing": gaps},
        )
    cfg = load_rules(session, d.institution_id)
    courses = load_courses(session, d.institution_id)
    sessions = load_sessions(session, d.institution_id)
    removed = (
        session.scalar(
            select(func.count())
            .select_from(Exam)
            .where(
                Exam.institution_id == d.institution_id,
                Exam.academic_year == d.academic_year,
                Exam.scope == d.scope,
            )
        )
        or 0
    )
    session.execute(
        delete(Exam).where(
            Exam.institution_id == d.institution_id,
            Exam.academic_year == d.academic_year,
            Exam.scope == d.scope,
        )
    )
    rows = []
    duration_warnings: list[str] = []
    for e in d.entries or []:
        c = courses[e["course_code"]]
        dur, marks, dur_src = course_params(c.credits, c.is_design, c.marks, cfg)
        if dur_src in ("credits", "marks-fallback"):
            duration_warnings.append(c.code)
        sh = Shift(e["shift"])
        rows.append(
            {
                "institution_id": d.institution_id,
                "course_code": c.code,
                "date": date.fromisoformat(e["date"]),
                "shift": sh,
                "start_time": sessions[sh],
                "end_time": end_time_of(sessions[sh], dur),
                "duration_hours": dur,
                "max_marks": marks,
                "status": "PUBLISHED",
                "academic_year": d.academic_year,
                "scope": d.scope,
            }
        )
    if rows:
        session.execute(insert(Exam), rows)
    d.params = {**(d.params or {}), "duration_warnings": sorted(set(duration_warnings))}
    for other in session.scalars(
        select(TimetableDraft).where(
            TimetableDraft.institution_id == d.institution_id,
            TimetableDraft.academic_year == d.academic_year,
            TimetableDraft.status == DraftStatus.PUBLISHED,
        )
    ):
        other.status = DraftStatus.SUPERSEDED
    d.status = DraftStatus.PUBLISHED
    from app.modules.seating import (
        service as seating,  # local import: seating depends on this module
    )

    seating.mark_stale(session, d.institution_id, d.academic_year, "A new timetable was published")
    students = {
        u
        for c in {e["course_code"] for e in d.entries or []}
        for u in load_enrolment_cached(session, d, c)
    }
    notified = queue_notifications(
        session,
        d.institution_id,
        students,
        "TIMETABLE_PUBLISHED",
        {"academic_year": d.academic_year, "draft_id": d.id},
        f"tt-publish:{d.id}",
    )
    audit.record(
        session,
        user,
        "timetable.publish",
        f"timetable_draft:{d.id}",
        {"exams_replaced": removed},
        {"exams": len(rows), "notifications_queued": notified},
    )
    session.commit()
    invalidate_prefix("timetable:")
    from app.modules.notifications.tasks import (
        enqueue_reconcile,  # local: notifications reads exams
    )

    enqueue_reconcile(d.institution_id, d.academic_year)
    return {
        "status": "PUBLISHED",
        "exams": len(rows),
        "notifications_queued": notified,
        "duration_warnings": sorted(set(duration_warnings)),
    }


_enrol_memo: dict[int, dict[str, set[str]]] = {}


def load_enrolment_cached(session: Session, d: TimetableDraft, course: str) -> set[str]:
    """Per-publish memo (keyed by draft id, cleared at the end of the call chain by overwrite)."""
    if d.id not in _enrol_memo:
        _enrol_memo.clear()
        _enrol_memo[d.id] = load_enrolment(session, d.institution_id, d.academic_year)
    return _enrol_memo[d.id].get(course, set())


# ---------- postponement / holiday ----------


@dataclass
class Move:
    exam: Exam
    new_date: date
    new_shift: Shift


def _gap_clash(students: set[str], d: date, student_dates: dict[str, set[date]], gap: int) -> int:
    """Number of students who would have another paper within `gap` days of `d` (soft rule)."""
    if gap <= 0:
        return 0
    return sum(
        1 for u in students if any(1 <= abs((x - d).days) <= gap for x in student_dates.get(u, ()))
    )


def _find_slot(
    exam: Exam,
    enrol: dict[str, set[str]],
    day_students: dict[date, set[str]],
    load: dict[tuple[date, Shift], int],
    student_dates: dict[str, set[date]],
    cfg: dict[str, str],
    holidays: set[date],
    capacity: int,
    after: date,
) -> tuple[date, Shift, int] | None:
    """Earliest feasible slot strictly after `after`. Pass 1 also honours the soft gap; pass 2 relaxes it.

    Returns (date, shift, back_to_back_students) or None when no hard-feasible slot exists in the horizon.
    """
    skip, gap = blocked_weekdays(cfg), min_gap(cfg)
    students = enrol.get(exam.course_code, set())
    size = len(students)
    fallback: tuple[date, Shift, int] | None = None
    for k in range(1, int(cfg["exam.reschedule_horizon_days"]) + 1):
        d = after + timedelta(days=k)
        if d.weekday() in skip or d in holidays or students & day_students.get(d, set()):
            continue
        for sh in (Shift.MORNING, Shift.AFTERNOON):
            if capacity > 0 and load.get((d, sh), 0) + size > capacity:
                continue
            b2b = _gap_clash(students, d, student_dates, gap)
            if b2b == 0:
                return d, sh, 0
            if fallback is None:
                fallback = (d, sh, b2b)
            break
    return fallback


def reschedule(
    session: Session,
    user: User,
    exams: list[Exam],
    reason: str,
    action: str,
    target: tuple[date, Shift] | None = None,
    after: date | None = None,
    same_day_override: bool = False,
) -> list[dict[str, Any]]:
    """Move `exams` to `target` (manual) or each to the earliest feasible later slot (auto). All-or-nothing.

    Hard checks (block): holiday, blocked weekday, student clash that day, room capacity, new date must be later.
    Same-day moves need exam.allow_same_day_postponement=true AND an explicit override AND no clash.
    Soft gap violations never block; they are reported per move as back_to_back_students.
    """
    if not exams:
        return []
    inst, year_set = exams[0].institution_id, {e.academic_year for e in exams}
    cfg, holidays, cap = (
        load_rules(session, inst),
        load_holidays(session, inst),
        slot_capacity(session, inst),
    )
    sessions, gap = load_sessions(session, inst), min_gap(cfg)
    moving_ids = {e.id for e in exams}
    enrol: dict[str, set[str]] = {}
    for y in year_set:
        enrol.update(load_enrolment(session, inst, y))
    day_students: dict[date, set[str]] = defaultdict(set)
    student_dates: dict[str, set[date]] = defaultdict(set)
    load: dict[tuple[date, Shift], int] = defaultdict(int)
    for other in session.scalars(
        select(Exam).where(Exam.institution_id == inst, Exam.academic_year.in_(year_set))
    ):
        if other.id in moving_ids:
            continue
        usns = enrol.get(other.course_code, set())
        day_students[other.date] |= usns
        load[(other.date, other.shift)] += len(usns)
        for u in usns:
            student_dates[u].add(other.date)
    moves: list[tuple[Exam, date, Shift, int]] = []
    for e in sorted(exams, key=lambda x: (x.date, -len(enrol.get(x.course_code, set())))):
        students = enrol.get(e.course_code, set())
        if target:
            d, sh = target
            problems = []
            if d in holidays:
                problems.append(f"{d} is a holiday")
            if d.weekday() in blocked_weekdays(cfg):
                problems.append(f"{d:%A} is a no-exam weekday")
            if d < e.date:
                problems.append(f"new date must be later than the current date {e.date}")
            if d == e.date:
                if cfg.get("exam.allow_same_day_postponement", "false").lower() != "true":
                    problems.append(
                        "same-day postponement is disabled (setting exam.allow_same_day_postponement)"
                    )
                elif not same_day_override:
                    problems.append("same-day move needs an explicit same_day_override")
                elif sh == e.shift:
                    problems.append("the exam is already in that session")
            clash = students & day_students.get(d, set())
            if clash:
                problems.append(
                    f"{len(clash)} students already have a paper on {d} (e.g. {sorted(clash)[0]})"
                )
            if cap > 0 and load.get((d, sh), 0) + len(students) > cap:
                problems.append("room capacity exceeded for that session")
            if problems:
                raise ConflictError(
                    f"Cannot move {e.course_code} to {d} {sh.value}: " + "; ".join(problems)
                )
            b2b = _gap_clash(students, d, student_dates, gap)
            slot = (d, sh)
        else:
            found = _find_slot(
                e, enrol, day_students, load, student_dates, cfg, holidays, cap, after or e.date
            )
            if found is None:
                raise ConflictError(
                    f"No feasible slot for {e.course_code} within {cfg['exam.reschedule_horizon_days']} days; "
                    f"raise exam.reschedule_horizon_days or add exam days/rooms."
                )
            slot, b2b = (found[0], found[1]), found[2]
        day_students[slot[0]] |= students
        load[slot] += len(students)
        for u in students:
            student_dates[u].add(slot[0])
        moves.append((e, slot[0], slot[1], b2b))
    result = []
    for e, nd, ns, b2b in moves:
        before = {"date": e.date.isoformat(), "shift": e.shift.value}
        same_day = nd == e.date
        dur = e.duration_hours
        e.date, e.shift, e.start_time, e.status = nd, ns, sessions[ns], "RESCHEDULED"
        e.end_time = end_time_of(sessions[ns], dur)
        after_ = {"date": e.date.isoformat(), "shift": e.shift.value}
        audit.record(
            session,
            user,
            action,
            f"exam:{e.id}:{e.course_code}",
            before,
            {**after_, "reason": reason},
        )
        if same_day:
            audit.record(
                session,
                user,
                "exam.postpone.same_day_override",
                f"exam:{e.id}:{e.course_code}",
                before,
                {**after_, "reason": reason},
            )
        queue_notifications(
            session,
            inst,
            enrol.get(e.course_code, set()),
            "EXAM_RESCHEDULED",
            {"course_code": e.course_code, "from": before, "to": after_, "reason": reason},
            f"exam-moved:{e.id}:{e.date}:{e.shift.value}",
        )
        result.append(
            {
                "exam_id": e.id,
                "course_code": e.course_code,
                "from": before,
                "to": after_,
                "students_notified": len(enrol.get(e.course_code, set())),
                "back_to_back_students": b2b,
                "same_day_override": same_day,
            }
        )
    from app.modules.seating import (
        service as seating,  # local import: seating depends on this module
    )

    for y in year_set:
        seating.mark_stale(
            session,
            inst,
            y,
            f"Exam(s) rescheduled: {', '.join(sorted(e.course_code for e in exams))}",
            {e.course_code for e in exams},
        )
    session.commit()
    invalidate_prefix("timetable:")
    invalidate_prefix("seat:")
    from app.modules.notifications.tasks import (
        enqueue_reconcile,  # local: notifications reads exams
    )

    for y in year_set:
        enqueue_reconcile(inst, y)  # cancel reminders at the old times, create them at the new ones
    return result


def postpone(
    session: Session,
    user: User,
    year: str,
    course_codes: list[str],
    reason: str,
    new_date: date | None,
    new_shift: Shift | None,
    same_day_override: bool = False,
) -> list[dict[str, Any]]:
    exams = list(
        session.scalars(
            select(Exam).where(
                Exam.institution_id == user.institution_id,
                Exam.academic_year == year,
                Exam.course_code.in_(course_codes),
            )
        )
    )
    missing = set(course_codes) - {e.course_code for e in exams}
    if missing:
        raise LookupError(f"No published exam for: {', '.join(sorted(missing))}")
    if (new_date is None) != (new_shift is None):
        raise ValueError("Provide both new_date and new_shift, or neither (auto-reschedule)")
    if same_day_override and len(reason.strip()) < 3:
        raise ValueError("A same-day override requires a reason")
    if same_day_override and new_date is None:
        raise ValueError("same_day_override needs an explicit new_date and new_shift")
    target = (new_date, new_shift) if new_date and new_shift else None
    return reschedule(
        session, user, exams, reason, "exam.postpone", target, None, same_day_override
    )


def declare_holiday(session: Session, user: User, day: date, reason: str) -> dict[str, Any]:
    """Create the holiday (idempotent per date) and auto-reschedule every exam on that date."""
    existing = session.scalar(
        select(Holiday).where(Holiday.institution_id == user.institution_id, Holiday.date == day)
    )
    if existing is None:
        session.add(
            Holiday(
                institution_id=user.institution_id, date=day, reason=reason, declared_by=user.id
            )
        )
        session.flush()
        audit.record(session, user, "holiday.declare", f"holiday:{day}", None, {"reason": reason})
    exams = list(
        session.scalars(
            select(Exam).where(Exam.institution_id == user.institution_id, Exam.date == day)
        )
    )
    session.flush()
    moved = reschedule(
        session, user, exams, f"Emergency holiday: {reason}", "exam.holiday_reschedule", after=day
    )
    session.commit()
    return {"date": day.isoformat(), "already_declared": existing is not None, "rescheduled": moved}
