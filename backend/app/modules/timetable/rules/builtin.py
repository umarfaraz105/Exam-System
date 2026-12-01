"""Built-in timetable rules. Each class is independent; register with @register_rule."""

from collections import defaultdict
from datetime import date

from app.modules.timetable.rules.base import Rule, TimetableContext, Violation, register_rule


@register_rule
class OnePaperPerDay(Rule):
    key = "one_paper_per_day"
    params = ("exam.max_papers_per_day",)
    description = "No student writes more than N papers on one day (default 1; also blocks an AM paper plus a PM paper on the same day)"

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        limit = int(ctx.cfg.get("exam.max_papers_per_day", "1"))
        by_day: dict[date, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        for p in ctx.placements:
            for usn in ctx.enrolment.get(p.course_code, ()):
                by_day[p.date][usn].append(p.course_code)
        out = []
        for d in sorted(by_day):
            for usn in sorted(by_day[d]):
                courses = by_day[d][usn]
                if len(courses) > limit:
                    out.append(
                        Violation(
                            self.key,
                            f"{usn} has {len(courses)} papers on {d}: {', '.join(sorted(courses))}",
                            usn=usn,
                            date=d.isoformat(),
                            course_code=sorted(courses)[0],
                        )
                    )
        return out


@register_rule
class MinGapBetweenPapers(Rule):
    """SOFT rule: warns (never blocks publish) when a student has papers closer than exam.min_gap_days."""

    key = "min_gap_between_papers"
    severity = "soft"
    params = ("exam.min_gap_days",)
    description = (
        "Soft: minimum free days between a student's papers (default 1 = no back-to-back days)"
    )

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        gap = int(ctx.cfg.get("exam.min_gap_days", "1"))
        if gap <= 0:
            return []
        per_student: dict[str, list[tuple[date, str]]] = defaultdict(list)
        for p in ctx.placements:
            for usn in ctx.enrolment.get(p.course_code, ()):
                per_student[usn].append((p.date, p.course_code))
        out = []
        for usn in sorted(per_student):
            papers = sorted(per_student[usn])
            for (d1, c1), (d2, c2) in zip(papers, papers[1:], strict=False):
                diff = (d2 - d1).days
                if 1 <= diff <= gap:
                    out.append(
                        Violation(
                            self.key,
                            f"{usn} has back-to-back papers: {c1} on {d1} and {c2} on {d2} "
                            f"({diff - 1} free day(s), minimum {gap})",
                            usn=usn,
                            course_code=c2,
                            date=d2.isoformat(),
                            severity="warning",
                        )
                    )
        return out


@register_rule
class AllCoursesScheduled(Rule):
    key = "all_courses_scheduled"
    description = "Every course with registrations has an exam slot"

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        placed = {p.course_code for p in ctx.placements} | {c for _, c in ctx.incomplete}
        return [
            Violation(
                self.key, f"Course {c} has registrations but is not on the timetable", course_code=c
            )
            for c in sorted(ctx.expected_courses - placed)
        ]


@register_rule
class NoDuplicateCourse(Rule):
    key = "no_duplicate_course"
    description = "A course appears at most once"

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        seen: dict[str, int] = {}
        out = []
        for p in ctx.placements:
            if p.course_code in seen:
                out.append(
                    Violation(
                        self.key,
                        f"Course {p.course_code} is scheduled more than once "
                        f"(entries {seen[p.course_code]} and {p.index})",
                        course_code=p.course_code,
                        entry_index=p.index,
                    )
                )
            else:
                seen[p.course_code] = p.index
        return out


@register_rule
class KnownCourse(Rule):
    key = "known_course"
    description = "Every scheduled course code exists in the course table"

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        return [
            Violation(
                self.key,
                f"Unknown course code {p.course_code}",
                course_code=p.course_code,
                entry_index=p.index,
            )
            for p in ctx.placements
            if p.course_code not in ctx.courses
        ]


@register_rule
class CompleteEntries(Rule):
    key = "complete_entries"
    description = "Every entry has a valid date and shift"

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        return [
            Violation(
                self.key,
                f"Entry for {c} is missing a valid date or shift",
                course_code=c,
                entry_index=i,
            )
            for i, c in ctx.incomplete
        ]


@register_rule
class SlotCapacity(Rule):
    key = "slot_capacity"
    description = "Students writing in one shift fit in the available rooms"

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        if ctx.slot_capacity <= 0:
            return []
        load: dict[tuple[date, str], int] = defaultdict(int)
        for p in ctx.placements:
            load[(p.date, p.shift.value)] += len(ctx.enrolment.get(p.course_code, ()))
        return [
            Violation(
                self.key,
                f"{d} {s}: {n} students exceed room capacity {ctx.slot_capacity}",
                date=d.isoformat(),
            )
            for (d, s), n in sorted(load.items())
            if n > ctx.slot_capacity
        ]


@register_rule
class NoExamOnHoliday(Rule):
    key = "no_exam_on_holiday"
    description = "No exam on a declared holiday"

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        return [
            Violation(
                self.key,
                f"{p.course_code} is on holiday {p.date}",
                course_code=p.course_code,
                date=p.date.isoformat(),
                entry_index=p.index,
            )
            for p in ctx.placements
            if p.date in ctx.holidays
        ]


@register_rule
class NoExamOnWeekdays(Rule):
    """Worked example for docs/ADDING_A_RULE.md: block exams on configured weekdays (0=Mon .. 6=Sun)."""

    key = "no_exam_on_weekdays"
    params = ("rule.no_exam_on_weekdays.days",)
    description = "No exam on the configured weekdays (default Sunday)"
    config_defaults = {
        "rule.no_exam_on_weekdays.days": (
            "6",
            "Comma-separated weekdays with no exams (0=Mon..6=Sun)",
        )
    }

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        blocked = {
            int(x)
            for x in ctx.cfg.get("rule.no_exam_on_weekdays.days", "6").split(",")
            if x.strip()
        }
        return [
            Violation(
                self.key,
                f"{p.course_code} is on {p.date:%A} {p.date}",
                course_code=p.course_code,
                date=p.date.isoformat(),
                entry_index=p.index,
            )
            for p in ctx.placements
            if p.date.weekday() in blocked
        ]


@register_rule
class NoExamOnHoliday(Rule):
    key = "no_exam_on_holiday"
    description = "No exam is scheduled on a declared government or state holiday"

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        return [
            Violation(
                self.key,
                f"{p.course_code} is scheduled on {p.date} which is a declared government holiday",
                course_code=p.course_code,
                date=p.date.isoformat(),
                entry_index=p.index,
            )
            for p in ctx.placements
            if p.date in ctx.holidays
        ]
