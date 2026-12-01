# Business rules

Every rule has an on/off switch `rule.<key>.enabled` (default `true`) plus its own config keys, all editable in
Settings -> Rules (`PUT /api/v1/admin/rules/{key}`). Defaults live in `backend/app/core/rules_store.py`.

## Timetable rules (Engine 1) — `backend/app/modules/timetable/rules/builtin.py`
| Rule key | What it enforces | Config keys (default) |
|---|---|---|
| `one_paper_per_day` | No student has more than N papers on one date (so no AM + PM double on one day) | `exam.max_papers_per_day` (1) |
| `all_courses_scheduled` | Every course with registrations has a slot | - |
| `no_duplicate_course` | A course appears once | - |
| `known_course` | Course code exists (Course Code is the key, never the name) | - |
| `complete_entries` | Each entry has a valid date and shift (OCR gaps must be filled in review) | - |
| `slot_capacity` | Students in one shift <= total room capacity | - |
| `no_exam_on_holiday` | Nothing on a declared holiday | - |
| `min_gap_between_papers` | **SOFT** (warning, never blocks publish): min free days between a student's papers; every back-to-back case is listed per student | `exam.min_gap_days` (1; 0 = allow back-to-back, e.g. ISA); disable with `rule.min_gap_between_papers.enabled` |
| `no_exam_on_weekdays` | Nothing on configured weekdays (worked example in ADDING_A_RULE.md) | `rule.no_exam_on_weekdays.days` (6 = Sunday) |

The auto-generate solver enforces one-paper-per-day (as max 1), capacity, holidays and blocked weekdays natively;
the rule engine then re-validates every result, and re-validates after every manual edit and before publish.

## Credits -> duration / marks — `backend/app/modules/timetable/params.py`
Never hardcoded; read only from config:
| Course | Duration key (default) | Marks key (default) |
|---|---|---|
| credits <= `exam.credits_short_max` (2) | `exam.duration.standard_2cr` (2h) | `exam.marks.2cr` (60) |
| credits > that | `exam.duration.standard_3cr` (3h) | `exam.marks.3cr` (100) |
| design paper (`is_design`) | `exam.duration.design` (4h) | `exam.marks.design` (100) |

## Hard vs soft
HARD (block publish): never two papers for a student on the same day or in the same session, capacity, holidays,
blocked weekdays, completeness. SOFT (warnings): minimum gap. If the exam window is too short for the soft gap, the
solver still returns a timetable and the validation report lists every back-to-back student/course pair.
The gap counts calendar days: gap 1 means consecutive dates are flagged, a Sunday in between counts as a free day.

## Session times (admin-editable table, not a rule key)
`exam_session` holds FN (MORNING) and AN (AFTERNOON) start times, seeded 09:30 / 14:00. Edit with
`PUT /admin/sessions/{FN|AN}`; `apply_to_published=true` also re-times already published exams.
End time = start + exam duration (derived from credits via the config above; 3 credits = 180 min).
(Confirm the actual times with the exam cell before going live.)

## Postponement rules
A postponed exam moves to a **later date**. Same-day moves need ALL of: `exam.allow_same_day_postponement=true`,
`same_day_override=true` on the request, a reason (>= 3 chars), a different session, no student clash that day, and
room capacity. Every override is audited (`exam.postpone.same_day_override`). Gap warnings never block a move; they are
reported per move as `back_to_back_students`.

## Seating rules (Phase 4 / 4a) — `backend/app/modules/seating/engine.py`
| Rule | Kind | Setting (default) |
|---|---|---|
| No two adjacent students (left/right and front/back) share a course; the same elective code is the same course | **HARD**, never relaxed silently | - |
| Once a course starts it fills consecutive blocks until done, then the next course starts; blocks are used in order without gaps | **HARD** | - |
| Same-branch neighbours are minimised, reported, never forbidden | SOFT | `seating.minimize_same_branch` (true, on/off), `seating.branch_penalty_weight` (1.0) |
| Empty seats are left empty rather than breaking the hard rule | by design | - |
| Same-course adjacency as a last resort | **admin toggle, default OFF** | `seating.allow_same_course_adjacency_last_resort` (false) |
| Max blocks usable in one session | limit | `seating.max_blocks_per_session` (200) |

**Soft rule (same branch).** Two mechanisms, both inside the hard rules: (1) when a lane needs its next course, candidates are scored `size_share - weight x branch_overlap(candidate, other lane's course)` (weight 0 = largest first); (2) a swap pass exchanges two students of the SAME course inside a block when that removes a same-branch adjacency, so the course layout and the hard rules cannot change. The weight is a genuine trade-off: higher weights avoid same-branch pairings harder but can cost blocks (measured in BENCHMARKS.md). The report lists every remaining same-branch adjacency (hall, session, block, seats, USNs, branch) for the exam cell.

**Empty seats.** Every seat is accounted for per hall and session: seated + `no_partner` (only one course left, its lane has no partner) + `tail` (unused end of the last block) + `unusable` (blocked benches) = rows x columns. The report states the reason per hall and suggests fixes: move a smaller course into the session (with candidate courses), add N rooms, enable the last-resort toggle, restore blocked seats.

**Last resort.** Only when it is ON **and** the session does not fit strictly, the engine re-runs letting both lanes stream the same course. Every same-course adjacent pair is listed in the report (section `last_resort`), counted in the plan summary and shown as a banner, and written to the audit log (`seating.last_resort_adjacency` when generated, counts again on `seating.plan.confirm`). If the session already fits, the toggle changes nothing. If it still does not fit, it stays infeasible with an honest note.

## Room availability and capacity (Phase 4a)
Defaults: every room is available in every session; capacity = rows x columns. Exceptions live in the halls schema:
`room.usable_capacity` (broken benches / reserved seats, NULL = all seats) and `room_availability` (per room, per date + session: `available` flag, optional `usable_capacity` for that session only, note). Precedence: session row > room override > rows x columns. Blocked seats are the LAST cells in row-major order (the back of the room). Rooms marked unavailable are skipped for that session (the remaining rooms stay consecutive). Any change flags affected confirmed plans stale (seats are kept until regenerated) and prevents confirming an older READY plan (plan signature includes room settings). The timetable capacity rule (`slot_capacity`) uses the room-level usable capacity. Real availability data can be loaded into these two places later without touching the engine.

## Registration rules (Phase 2)
`registration_type` REGULAR (default) / BACKLOG / REPEAT. Semester != student's current semester: REGULAR -> WARNING
(HOD must confirm; admin sees it), BACKLOG/REPEAT -> accepted silently. HODs: own department only. ADMIN: any
department or all departments. Only `status = APPROVED` registrations count anywhere (timetable, status).

## Scheduling / postponement config — `timetable/service.py`
| Key | Default | Meaning |
|---|---|---|
| `exam.allow_same_day_postponement` | false | Allows an explicit admin same-day override (e.g. FN -> AN) |
| `exam.reschedule_horizon_days` | 30 | How far auto-reschedule looks for a free slot |
| `timetable.ocr_low_confidence` | 0.8 | OCR cells below this are highlighted |
| `timetable.solver_time_limit_s` | 20 | Solver time limit |

## Duty rules (Engine 3, Phase 5) — `backend/app/modules/duty/engine.py`, `rules.py`
Per exam session (date + shift) the engine fills roles most-responsible first from the people still free in that session:

| Role | Who may hold it | How many | Setting (default) |
|---|---|---|---|
| DCS | **only Deans and HODs** | `duty.dcs_count` (1) | |
| SQUAD | senior faculty **or PhD** (`years >= duty.senior_min_years`, or `is_phd`) | ONE squad of `duty.squad_size` (2). No roaming/video squads. | `duty.senior_min_years` (10) |
| RELIEVER | any faculty | 1 per `duty.blocks_per_reliever` (5) blocks; consecutive groups; partial group rounds per `duty.reliever_rounding` (`ceil`: 20 -> 4, 23 -> 5; `floor`: 23 -> 4) | |
| SUPERVISOR | any faculty | exactly 1 per block | |

Always: a person has at most one duty per session, and nobody on APPROVED leave is used (`faculty_leave`).
**Seniority vs fairness** (`duty.allocation_mode`): `seniority_first` (default) takes the most experienced people first for each role (ties by fewer duties, then id) but with a SOFT per-person cap `ceil(total duties / people) + duty.fairness_slack`; people over the cap are used only when nobody under it can take the role. `balanced` takes whoever has the fewest duties so far (seniority breaks ties). The soft cap is a preference, NOT a guarantee: restricted roles (DCS needs a Dean/HOD) and per-session availability can push someone above it (measured in BENCHMARKS.md).
If a role cannot be filled the roster is still built, the shortfall is listed per role (`unfilled`) with an explanation (people needed vs available, on leave, what to change), and publishing is blocked.

Sanity rules (each has `duty.rule.<key>.enabled`, default true). Errors block publishing, warnings only inform:
| Rule | Severity | Checks |
|---|---|---|
| `one_supervisor_per_block` | error | every block has exactly one supervisor |
| `reliever_ratio` | error | relievers == required count for the block total |
| `single_squad` | error | exactly `duty.squad_size` squad members |
| `dcs_dean_hod_only` | error | DCS count and holders are Dean/HOD |
| `squad_senior_or_phd` | error | squad members are senior or PhD |
| `no_double_duty_in_shift` | error | nobody exceeds `duty.max_duties_per_shift` (1) in one shift |
| `respect_leave` | error | nobody on approved leave is assigned |
| `fair_distribution` | warning | max - min duties <= `duty.fairness_max_spread` (3) |
The engine itself never assigns two duties in one shift; `duty.max_duties_per_shift` is enforced by the rule so a roster edited later (exchange, Phase 6) is checked against the configured limit. `eligible()` in `engine.py` is the single eligibility function Phase 6 reuses.

## Later phases (keys already declared, implemented in Phase 7)
`notify.reminder_evening_hour` (18), `notify.reminder_hours_before` (2).

## Rule catalog and severity (wireframe build)
Each timetable rule declares `severity` ("hard" blocks publishing, "soft" is reported only) and `params` (the config keys it reads). The Rules screen lists them with their on/off switch, parameter inputs and a change history from the audit log. `min_gap_between_papers` is soft; the others are hard.

Presets: "Standard rules" is built in and restores every default. Other presets are snapshots saved by an admin and loaded in one step; loading is audited with the list of changed keys.

Duty exchange rules (Phase 6, `exchange/service.py`): a peer must be eligible for the duty type (DCS: Dean or HOD; squad: PhD or senior by `duty.senior_min_years`; supervisor and reliever: anyone), must not already hold `duty.max_duties_per_shift` duties in that session, and must not be on approved leave that day. The same checks run again at Principal approval.

## Complete configuration key list
Generated from `DEFAULT_RULES` with every module loaded; every key is editable on the Rules screen ("Other configuration values") or with `PUT /admin/rules/{key}`.

| Key | Default | Meaning |
|---|---|---|
| `duty.allocation_mode` | `seniority_first` | seniority_first (seniors first, soft per-person cap) or balanced (fewest duties first) |
| `duty.blocks_per_reliever` | `5` | One reliever per N blocks |
| `duty.dcs_count` | `1` | DCS (Deans/HODs only) per session |
| `duty.fairness_max_spread` | `3` | WARN when the most and least loaded person differ by more than this |
| `duty.fairness_slack` | `0` | Extra duties above ceil(total/people) allowed before the soft cap applies |
| `duty.max_duties_per_shift` | `1` | Max duties per faculty per shift |
| `duty.reliever_rounding` | `ceil` | Relievers for a partial group of blocks: ceil (23 blocks -> 5) or floor (23 blocks -> 4) |
| `duty.rule.dcs_dean_hod_only.enabled` | `true` | Enable duty rule 'dcs_dean_hod_only': DCS goes only to Deans and HODs |
| `duty.rule.fair_distribution.enabled` | `true` | Enable duty rule 'fair_distribution': Spread between the most and least loaded person stays within duty.fairness_max_spread |
| `duty.rule.no_double_duty_in_shift.enabled` | `true` | Enable duty rule 'no_double_duty_in_shift': A person has at most duty.max_duties_per_shift duties in one date+shift |
| `duty.rule.one_supervisor_per_block.enabled` | `true` | Enable duty rule 'one_supervisor_per_block': Exactly one room supervisor per block |
| `duty.rule.reliever_ratio.enabled` | `true` | Enable duty rule 'reliever_ratio': One reliever per N blocks (N = duty.blocks_per_reliever) |
| `duty.rule.respect_leave.enabled` | `true` | Enable duty rule 'respect_leave': Nobody on approved leave is assigned |
| `duty.rule.single_squad.enabled` | `true` | Enable duty rule 'single_squad': Exactly one squad (squad_size members), no roaming/video squads |
| `duty.rule.squad_senior_or_phd.enabled` | `true` | Enable duty rule 'squad_senior_or_phd': Squad members are senior faculty or PhD |
| `duty.senior_min_years` | `10` | Years of experience that make a non-PhD faculty member eligible for the squad |
| `duty.squad_size` | `2` | Members of the single squad (only ONE squad is ever formed) |
| `exam.allow_same_day_postponement` | `false` | Allow an explicit admin override to postpone an exam within the same day (e.g. FN -> AN) |
| `exam.credits_short_max` | `2` | Courses with credits <= this use the short (2-credit) duration/marks |
| `exam.duration.design` | `4` | Duration hours for design papers |
| `exam.duration.standard_2cr` | `2` | Duration hours for short (<=2 credit) course |
| `exam.duration.standard_3cr` | `3` | Duration hours for 3+ credit course |
| `exam.marks.2cr` | `60` | Max marks for short (<=2 credit) course |
| `exam.marks.3cr` | `100` | Max marks for 3+ credit course |
| `exam.marks.design` | `100` | Max marks for design papers |
| `exam.max_papers_per_day` | `1` | Max papers per student per day (regular exams) |
| `exam.min_gap_days` | `1` | SOFT rule: min free days between a student's papers (1 = no back-to-back days, 0 = allow) |
| `backlog.min_break_minutes` | `90` | Backlog scheduling: minimum break between two papers of one student on the same day (assumed; confirm with the exam cell) |
| `backlog.gap_mode` | `FULL_DAY` | Backlog scheduling: what counts as a gap day. `FULL_DAY` = no paper that day; `FREE_SLOT` = a day with one paper and a usable free slot |
| `exam.reschedule_horizon_days` | `30` | How far ahead auto-reschedule searches for a free slot |
| `notify.batch_size` | `500` | Messages sent per dispatcher run (one run per minute = rate limit per minute) |
| `notify.max_attempts` | `5` | Delivery attempts before a message is dead-lettered (status DEAD) |
| `notify.reminder_evening_hour` | `18` | Evening-before reminder hour (24h) |
| `notify.reminder_hours_before` | `2` | Hours-before-start reminder |
| `notify.retry_base_seconds` | `60` | First retry delay; doubles on every further attempt |
| `orders.college_address` | `` | Address line printed in the order letterhead |
| `orders.reference_prefix` | `EXAM` | First part of every order number, e.g. EXAM/2025-26/SUP/0001 |
| `orders.report_minutes_before` | `30` | Supervision orders: minutes before a session faculty must report |
| `orders.signatory_name` | `` | Name printed in the signature block (empty = the Principal's account name) |
| `orders.signatory_title` | `Principal` | Title printed under the signatory's name |
| `rule.all_courses_scheduled.enabled` | `true` | Enable rule 'all_courses_scheduled': Every course with registrations has an exam slot |
| `rule.complete_entries.enabled` | `true` | Enable rule 'complete_entries': Every entry has a valid date and shift |
| `rule.known_course.enabled` | `true` | Enable rule 'known_course': Every scheduled course code exists in the course table |
| `rule.min_gap_between_papers.enabled` | `true` | Enable rule 'min_gap_between_papers': Soft: minimum free days between a student's papers (default 1 = no back-to-back days) |
| `rule.no_duplicate_course.enabled` | `true` | Enable rule 'no_duplicate_course': A course appears at most once |
| `rule.no_exam_on_holiday.enabled` | `true` | Enable rule 'no_exam_on_holiday': No exam on a declared holiday |
| `rule.no_exam_on_weekdays.days` | `6` | Comma-separated weekdays with no exams (0=Mon..6=Sun) |
| `rule.no_exam_on_weekdays.enabled` | `true` | Enable rule 'no_exam_on_weekdays': No exam on the configured weekdays (default Sunday) |
| `rule.one_paper_per_day.enabled` | `true` | Enable rule 'one_paper_per_day': No student writes more than N papers on one day (default 1; also blocks an AM paper plus a PM paper on the same day) |
| `rule.slot_capacity.enabled` | `true` | Enable rule 'slot_capacity': Students writing in one shift fit in the available rooms |
| `seating.allow_same_course_adjacency_last_resort` | `false` | Allow same-course neighbours ONLY when a session does not fit otherwise; every case is flagged in the report and audit log |
| `seating.branch_penalty_weight` | `1.0` | SOFT rule penalty weight when pairing courses (0 = ignore, higher = avoid same-branch pairings harder) |
| `seating.max_blocks_per_session` | `200` | Max blocks (rooms) usable in one exam session |
| `seating.minimize_same_branch` | `true` | SOFT rule on/off: minimise same-branch neighbours (reported, never forbidden) |
| `timetable.ocr_low_confidence` | `0.8` | OCR cells below this confidence are highlighted for review |
| `timetable.solver_time_limit_s` | `20` | Time limit for the timetable solver (seconds) |
