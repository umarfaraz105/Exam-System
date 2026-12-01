import type { StepStatus } from "../../components/ui";

export interface WorkflowStep { key: string; title: string; status: StepStatus; detail: string; link: string }
export interface DeptStatus { department: string; students: number; students_registered: number; status: "COMPLETE" | "PARTIAL" | "NOT_STARTED"; last_saved_at: string | null; hod: string | null }
export interface Warning { severity: "error" | "warning"; title: string; detail: string; link: string }
export interface Dashboard {
  academic_year: string; active: boolean; steps: WorkflowStep[];
  next_action: { step: string; title: string; text: string; cta: string; link: string } | null;
  departments: DeptStatus[]; warnings: Warning[];
}
export interface ReviewCourse {
  code: string; name: string; department: string; type: "THEORY" | "ELECTIVE" | "DESIGN"; credits: number; is_design: boolean; is_elective: boolean;
  duration_minutes: number; max_marks: number; students: number; mismatch: number;
  session: { date: string; session: "FN" | "AN" } | null; status: "VERIFIED" | "REVIEW_NEEDED"; issues: string[];
}
export interface Review { academic_year: string; totals: { students: number; courses: number; departments: number }; timetable_published: boolean; courses: ReviewCourse[] }
export interface Clashes { courses: { code: string; name: string }[]; matrix: (number | null)[][] }
export type SignOffs = Record<string, { done_by: string | null; done_at: string }>;
