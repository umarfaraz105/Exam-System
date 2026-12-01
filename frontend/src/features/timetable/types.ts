export type Shift = "MORNING" | "AFTERNOON";
export interface Entry {
  course_code: string; date: string | null; shift: Shift | null;
  confidence?: number; low_confidence?: boolean; edited?: boolean; source_text?: string;
}
export interface Violation {
  rule: string; message: string; severity: "error" | "warning";
  course_code?: string; usn?: string; date?: string; entry_index?: number;
}
export interface Report { ok: boolean; errors: number; warnings: number; violations: Violation[]; by_rule: Record<string, number>; }
export interface Draft {
  id: number; academic_year: string; source: "AUTO" | "UPLOAD"; status: "PENDING" | "RUNNING" | "READY" | "FAILED" | "PUBLISHED" | "SUPERSEDED";
  progress: number; method: string | null; error: string | null; validation: Report | null; params?: Record<string, unknown> | null;
  entries?: Entry[]; low_confidence_count?: number;
}
