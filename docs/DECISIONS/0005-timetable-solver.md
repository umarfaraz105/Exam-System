# ADR-0005 Timetable solver: OR-Tools CP-SAT
Context: assign each course a (date, shift) so conflicting courses never share a date, with room-capacity limits, holidays and blocked weekdays; must scale to 10,000 students and be extensible.
Decision: CP-SAT with boolean x[course, slot], pairwise date-conflict constraints from shared students, per-slot capacity, minimise last exam day then pack early. The rule engine independently re-validates every result.
Alternatives: greedy + backtracking (simple but no optimality, fragile with capacity); DSATUR graph colouring (fast but capacity/shift awkward).
Consequences: dependable and fast (10k students / 77 courses: ~1.7 s, see docs/BENCHMARKS.md); infeasibility is explained from lower bounds (clique size, per-student load, capacity). Optimality proofs can use the whole time limit; a FEASIBLE solution is accepted then. Solver natively supports max 1 paper/day; larger `exam.max_papers_per_day` values are honoured by validation only.
