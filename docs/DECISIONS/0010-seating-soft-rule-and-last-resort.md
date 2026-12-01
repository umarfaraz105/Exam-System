# ADR-0010 Soft same-branch rule, last-resort toggle, room availability data
Context: the exam cell accepted that same-department neighbours cannot be forbidden (infeasible for large departments) and wants: the soft rule tunable and fully reported, empty seats reported with reasons rather than silently breaking the hard rule, an admin last-resort toggle that is audited, and room availability that is data, not code.
Decisions:
- Hard rule stays on COURSE only. Branch is a soft objective with an on/off switch and a penalty weight used in course pairing; a same-course swap pass lowers the remaining adjacencies without touching the hard rules.
- Empty seats are accounted per block (no_partner / tail / unusable) and explained in a report with concrete fixes.
- Last resort is a second engine pass, used only if the strict pass does not fit and the toggle is ON; all-or-nothing per session; every pair listed, counted, bannered and audited.
- Availability lives in `room.usable_capacity` and `room_availability` (default = no row = available). A plan signature covers room settings so stale plans cannot be confirmed.
Alternatives: forbidding same-branch neighbours (infeasible); optimising seat assignment with CP-SAT (slow at 10,000 students, no hard-rule guarantee by construction); hardcoding all-rooms-available (the exam cell may load real data later).
Consequences: higher weights trade blocks for fewer adjacencies (measured); the report can be large (paged, CSV); availability changes require regenerating the plan.
