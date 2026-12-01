export type Seat = [usn: string, course: string, row: number, col: number];
export type SeatTuple = Seat;
export interface SessionSummary {
  date: string; shift: "MORNING" | "AFTERNOON"; session: "FN" | "AN"; students: number;
  courses: { code: string; students: number }[]; blocks_needed: number; blocks_available: number; ok: boolean;
  explanation: string; wasted_seats: number; utilization: number; same_branch_neighbours: number;
  tail_seats?: number; unusable_seats?: number; last_resort_adjacencies?: number; last_resort_used?: boolean;
}
export interface PdfState { status: string; pages: number | null }
export interface Plan {
  id: number; academic_year: string; status: "PENDING" | "RUNNING" | "READY" | "FAILED" | "CONFIRMED" | "SUPERSEDED";
  progress: number; stale: boolean; stale_reason: string | null; error: string | null;
  summary: { ok: boolean; sessions: SessionSummary[]; infeasible_sessions: string[]; students_total: number;
    totals?: { same_branch_adjacencies: number; last_resort_adjacencies: number; empty_seats: number } } | null;
  pdfs: Record<string, PdfState>;
}
export interface PreviewBlock { block_no: number; building: string; room_no: string; rows: number; cols: number; count: number; courses: string[]; seats: SeatTuple[] }
export interface Preview { blocks_total: number; page: number; size: number; blocks: PreviewBlock[] }
export interface MySeat {
  course_code: string; date: string; session: string; start_time: string | null; end_time: string | null;
  block_no: number; room_no: string; building: string; row: number; col: number;
}
export type MySeatRow = MySeat;

export interface ReportOverview {
  totals: { same_branch: number; empty_seats: number; last_resort: number; empty_seat_total: number };
  settings: { minimize_same_branch: boolean; branch_penalty_weight: number; allow_same_course_adjacency_last_resort: boolean };
  suggestions: { date: string; session: string; kind: string; text: string; candidates?: { course_code: string; students: number; now_in: string }[] }[];
}
export type ReportSection = "same_branch" | "empty_seats" | "last_resort";
export interface ReportPage { total: number; page: number; size: number; items: Record<string, string | number | string[]>[] }
export interface RoomRow {
  id: number; building: string; room_no: string; rows: number; columns: number; capacity: number;
  usable_capacity: number | null; effective_capacity: number;
  available?: boolean; session_usable_capacity?: number | null; note?: string | null; source?: "default" | "room" | "session";
}
