/**
 * Month-grid helpers for the shared ExamCalendar (Phase 12B). Pure: no time or session formatting here
 * (those go through src/lib/time.ts). Dates are ISO `YYYY-MM-DD` strings built by hand, so no locale is involved.
 */

export type EventKind = "exam" | "duty" | "holiday";

export interface CalendarEvent {
  /** ISO date `YYYY-MM-DD`. */
  date: string;
  /** API value `MORNING` or `AFTERNOON` (absent for holidays). */
  shift?: string | null;
  /** Course code, duty label or holiday name. */
  title: string;
  /** 24-hour `HH:MM` start and end, formatted for display by the component. */
  start?: string | null;
  end?: string | null;
  kind: EventKind;
}

export interface Cell {
  iso: string;
  day: number;
  inMonth: boolean;
}

export const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;
export const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
] as const;

/** `YYYY-MM-DD` from calendar parts; `month` is 0-based. Pads with zeros, no Date formatting. */
export function isoOf(year: number, month: number, day: number): string {
  const m = String(month + 1).padStart(2, "0");
  const d = String(day).padStart(2, "0");
  return `${year}-${m}-${d}`;
}

/** Six-week grid (42 cells) that starts on the Sunday on or before the 1st. */
export function monthGrid(year: number, month: number): Cell[][] {
  const first = new Date(Date.UTC(year, month, 1));
  const lead = first.getUTCDay(); // Sunday = 0
  const cells: Cell[] = [];
  for (let i = 0; i < 42; i++) {
    const dt = new Date(Date.UTC(year, month, 1 - lead + i));
    const y = dt.getUTCFullYear();
    const m = dt.getUTCMonth();
    const d = dt.getUTCDate();
    cells.push({ iso: isoOf(y, m, d), day: d, inMonth: m === month });
  }
  const rows: Cell[][] = [];
  for (let r = 0; r < 6; r++) rows.push(cells.slice(r * 7, r * 7 + 7));
  return rows;
}

const SHIFT_ORDER: Record<string, number> = { MORNING: 0, AFTERNOON: 1 };

/** Events keyed by date, each day sorted: holidays first, then by shift (MORNING before AFTERNOON), then title. */
export function groupByDate(events: CalendarEvent[]): Record<string, CalendarEvent[]> {
  const out: Record<string, CalendarEvent[]> = {};
  for (const e of events) (out[e.date] ??= []).push(e);
  const rank = (e: CalendarEvent) => (e.kind === "holiday" ? -1 : SHIFT_ORDER[e.shift ?? ""] ?? 2);
  for (const day of Object.keys(out)) {
    out[day].sort((a, b) => rank(a) - rank(b) || a.title.localeCompare(b.title));
  }
  return out;
}

/** The month to show first: the month of the earliest event, else the given fallback. */
export function firstMonthWith(events: CalendarEvent[], fallback: { year: number; month: number }): { year: number; month: number } {
  if (events.length === 0) return fallback;
  const earliest = events.map((e) => e.date).sort()[0];
  return { year: Number(earliest.slice(0, 4)), month: Number(earliest.slice(5, 7)) - 1 };
}
