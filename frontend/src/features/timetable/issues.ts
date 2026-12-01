import type { Entry, Violation } from "./types";

export interface RowIssues { errors: Violation[]; warnings: Violation[] }

/**
 * Violations that belong to one grid row. A violation belongs to a row when it names that entry index, or
 * (for course-level rules such as one_paper_per_day) that entry's course code. Student-level warnings
 * (back-to-back papers) are summarised per course so a row never lists hundreds of students.
 */
export function rowIssues(entry: Entry, index: number, violations: Violation[]): RowIssues {
  const mine = violations.filter((v) => (v.entry_index !== undefined ? v.entry_index === index : v.course_code === entry.course_code));
  return { errors: mine.filter((v) => v.severity === "error"), warnings: mine.filter((v) => v.severity === "warning") };
}

/** Why a row needs human review. */
export function reviewReasons(e: Entry, threshold = 0.8): string[] {
  const r: string[] = [];
  if (!e.date) r.push("date missing");
  if (!e.shift) r.push("session missing");
  if ((e.confidence ?? 1) < threshold) r.push(`low OCR confidence (${Math.round((e.confidence ?? 0) * 100)}%)`);
  return r;
}

export const needsReview = (e: Entry): boolean => !!e.low_confidence || !e.date || !e.shift;

export function entriesChanged(a: Entry[], b: Entry[]): boolean {
  return a.length !== b.length || a.some((x, i) => x.course_code !== b[i].course_code || x.date !== b[i].date || x.shift !== b[i].shift);
}
