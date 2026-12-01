# Adding a timetable rule

Rules are isolated plug-ins: add one file/class, touch nothing else. Existing rules, the solver and the API keep working.

## Steps
1. Create a class deriving `Rule` and decorate it with `@register_rule` (in `timetable/rules/builtin.py` or any module imported by `timetable/rules/__init__.py`).
2. Set `key` (unique, snake_case) and `description`.
3. Implement `validate(ctx) -> list[Violation]` using only the context (`placements`, `enrolment`, `courses`, `holidays`, `slot_capacity`, `cfg`).
4. Declare config in `config_defaults = {"<key>": (default, description)}`. The enable switch `rule.<key>.enabled` is added automatically.
5. Add a test, then document the rule in `docs/RULES.md`.
6. (Only if the solver/rescheduler must *avoid* the violation instead of just reporting it) encode it in `solver.py` / `service._find_slot`. Validation alone already blocks publish.

## Worked example: `no_exam_on_weekdays`
```python
@register_rule
class NoExamOnWeekdays(Rule):
    key = "no_exam_on_weekdays"
    description = "No exam on the configured weekdays (default Sunday)"
    config_defaults = {"rule.no_exam_on_weekdays.days": ("6", "Comma-separated weekdays with no exams (0=Mon..6=Sun)")}

    def validate(self, ctx: TimetableContext) -> list[Violation]:
        blocked = {int(x) for x in ctx.cfg.get("rule.no_exam_on_weekdays.days", "6").split(",") if x.strip()}
        return [Violation(self.key, f"{p.course_code} is on {p.date:%A} {p.date}", course_code=p.course_code,
                          date=p.date.isoformat(), entry_index=p.index)
                for p in ctx.placements if p.date.weekday() in blocked]
```
Result: the rule appears in `GET /admin/rules` (with its enable switch and `...days` key), runs in every validation,
can be disabled with `PUT /admin/rules/rule.no_exam_on_weekdays.enabled {"value":"false"}`, and shows up in
`validation.by_rule`. `tests/test_timetable.py::test_new_rule_plugs_in_without_touching_existing` registers a brand-new
rule at runtime to prove nothing else needs to change. Summer/backlog exams plug in the same way (new rules, new
`exam.*` config), without rewriting the engine.
