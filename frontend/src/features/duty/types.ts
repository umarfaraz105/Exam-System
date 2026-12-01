export type DutyType = "DCS" | "SQUAD" | "RELIEVER" | "SUPERVISOR";
export const DUTY_ORDER: DutyType[] = ["DCS", "SQUAD", "RELIEVER", "SUPERVISOR"];
export const DUTY_LABEL: Record<DutyType, string> = { DCS: "DCS", SQUAD: "Squad", RELIEVER: "Reliever", SUPERVISOR: "Supervisor" };

export interface SessionStatus {
  date: string; shift: string; session: "FN" | "AN"; blocks: number;
  required: Record<DutyType, number>; filled: Record<DutyType, number>; unfilled: Partial<Record<DutyType, number>>;
  ok: boolean; people_available: number; people_on_leave: number; explanation: string;
}
export interface Violation { rule: string; severity: "error" | "warning"; message: string; date?: string; shift?: string; faculty_id?: number; block_no?: number }
export interface Fairness {
  people: number; total_duties: number; min: number; max: number; mean: number; stdev: number; spread: number; cap: number;
  mode: "seniority_first" | "balanced"; senior_third_mean: number; junior_third_mean: number; without_duty: string[];
}
export interface DutyPlan {
  id: number; academic_year: string; status: "PENDING" | "RUNNING" | "READY" | "FAILED" | "PUBLISHED" | "CLEARED";
  progress: number; stale: boolean; stale_reason: string | null; error: string | null;
  summary: { ok: boolean; sessions: SessionStatus[]; fairness: Fairness;
    validation: { ok: boolean; errors: number; warnings: number; violations: Violation[] } } | null;
}
export interface RosterAssignment { faculty_id: number; name: string; duty_type: DutyType; block_id: number | null; block_no: number | null; scope: string | null }
export interface Roster { date: string; shift: string; session: string; blocks: { block_id: number; block_no: number; label: string }[]; assignments: RosterAssignment[] }
export interface FacultyLoad { faculty_id: number; name: string; department: string | null; years: number; is_phd: boolean; is_hod: boolean; is_dean: boolean; total: number; DCS: number; SQUAD: number; RELIEVER: number; SUPERVISOR: number }
export interface FacultyRow { id: number; name: string; department: string | null; years: number; is_phd: boolean; is_hod: boolean; is_dean: boolean }
export interface LeaveRow { id: number; faculty_id: number; name: string; start_date: string; end_date: string; reason: string | null }
export interface MyDuty { id: number; duty_type: DutyType; date: string; session: string; start_time: string | null; end_time: string | null; block_no: number | null; room_no: string | null; building: string | null; scope: string | null }
