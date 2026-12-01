"""Credits -> (duration, marks). Values come ONLY from RuleConfig keys (never hardcoded)."""


def exam_params(credits: int, is_design: bool, cfg: dict[str, str]) -> tuple[float, int]:
    """Return (duration_hours, max_marks).

    design -> exam.duration.design / exam.marks.design
    credits <= exam.credits_short_max -> *.2cr keys, else *.3cr keys.
    """
    if is_design:
        return float(cfg["exam.duration.design"]), int(cfg["exam.marks.design"])
    short = credits <= int(cfg["exam.credits_short_max"])
    dur = cfg["exam.duration.standard_2cr" if short else "exam.duration.standard_3cr"]
    marks = cfg["exam.marks.2cr" if short else "exam.marks.3cr"]
    return float(dur), int(marks)


def course_params(
    credits: int, is_design: bool, marks: int | None, cfg: dict[str, str]
) -> tuple[float, int, str]:
    """Return (duration_hours, max_marks, source) for one course.

    Phase 12B (decision 19): when the course has printed marks, the duration comes from
    timetable.duration_by_marks. Design courses keep the design rule. Anything else falls back to
    exam_params, so a course without marks gets exactly the credits-rule result it always had.
    source is "marks" | "design" | "credits" and is used for the duration warning.
    """
    import json

    if not is_design and marks is not None:
        by_marks = json.loads(cfg.get("timetable.duration_by_marks", "{}") or "{}")
        if str(marks) in by_marks:
            return float(by_marks[str(marks)]), int(marks), "marks"
    dur, max_marks = exam_params(credits, is_design, cfg)
    if not is_design and marks is not None:
        return dur, int(marks), "marks-fallback"
    return dur, max_marks, "design" if is_design else "credits"
