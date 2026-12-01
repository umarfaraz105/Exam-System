import { describe, expect, it } from "vitest";
import { entriesChanged, needsReview, reviewReasons, rowIssues } from "./issues";
import type { Entry, Violation } from "./types";

const e = (o: Partial<Entry> = {}): Entry => ({ course_code: "CSE301", date: "2026-11-02", shift: "MORNING", confidence: 1, ...o });

describe("review rules", () => {
  it("flags low confidence, missing date or session", () => {
    expect(needsReview(e())).toBe(false);
    expect(needsReview(e({ low_confidence: true }))).toBe(true);
    expect(needsReview(e({ date: null }))).toBe(true);
    expect(reviewReasons(e({ shift: null, confidence: 0.5 }))).toEqual(["session missing", "low OCR confidence (50%)"]);
  });

  it("maps violations to rows by entry index or course code, split by severity", () => {
    const vs: Violation[] = [
      { rule: "complete_entries", message: "m1", severity: "error", entry_index: 1, course_code: "ECE301" },
      { rule: "one_paper_per_day", message: "m2", severity: "error", course_code: "CSE301" },
      { rule: "min_gap_between_papers", message: "m3", severity: "warning", course_code: "CSE301", usn: "U1" },
    ];
    const r0 = rowIssues(e(), 0, vs);
    expect(r0.errors.map((v) => v.message)).toEqual(["m2"]);
    expect(r0.warnings).toHaveLength(1);
    expect(rowIssues(e({ course_code: "ECE301" }), 1, vs).errors.map((v) => v.message)).toEqual(["m1"]);
  });

  it("detects edits", () => {
    expect(entriesChanged([e()], [e()])).toBe(false);
    expect(entriesChanged([e()], [e({ date: "2026-11-03" })])).toBe(true);
  });
});
