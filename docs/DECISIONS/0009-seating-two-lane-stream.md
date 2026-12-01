# ADR-0009 Seating: two-lane checkerboard stream
Context: alternate seating (no same-course neighbours), continuous block filling per subject, thousands of students, and exact explanations when it does not fit.
Decision: colour room cells like a chessboard; two lanes each stream one course at a time; a lane switches course only when its course is finished. Pure, deterministic, O(N). Plan data goes to Storage; confirm bulk-writes.
Alternatives: CP-SAT / ILP seat assignment (exact but slow at 10,000 students and unnecessary: the structure guarantees the hard rules by construction); random swap local search (no guarantees, hard to explain); interleaving by index (breaks block completion).
Consequences: hard rules hold by construction and are proved by property tests; the cost is possible empty seats when one course is left (reported); branch mixing is a heuristic (department pairing), not a guarantee.
