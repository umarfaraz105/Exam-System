/**
 * The one place where a time of day or an exam session becomes text a person reads (Phase 10D).
 * Same three functions and same output as backend/app/core/timefmt.py; both are tested against shared/time_format_cases.json.
 * API values stay 24-hour `HH:MM`, `MORNING`/`AFTERNOON` and `FN`/`AN`; only what is drawn on screen goes through here.
 * No component may format a time or a session itself (a test enforces that).
 */
const HHMM = /^(\d{1,2}):(\d{2})(?::\d{2})?$/;
const AM = new Set(["MORNING", "FN", "AM"]);
const PM = new Set(["AFTERNOON", "AN", "PM"]);

/** `9:30 AM`, `12:00 PM` (noon), `12:00 AM` (midnight); '' for null or empty; anything that is not a time is returned as is. */
export function fmtTime(t: string | null | undefined): string {
  if (t == null || t === "") return "";
  const m = HHMM.exec(String(t).trim());
  if (!m || Number(m[1]) > 23 || Number(m[2]) > 59) return String(t);
  const hour = Number(m[1]);
  return `${hour % 12 || 12}:${m[2]} ${hour < 12 ? "AM" : "PM"}`;
}

/** `9:30 AM – 12:30 PM`; only the start when there is no end; '' when there is no start. */
export function fmtRange(start: string | null | undefined, end: string | null | undefined): string {
  const s = fmtTime(start);
  if (!s) return "";
  const e = fmtTime(end);
  return e ? `${s} – ${e}` : s;
}

/** `AM session` / `PM session` (`AM` / `PM` when short) for MORNING/FN and AFTERNOON/AN; unknown text is returned as is, null gives ''. */
export function sessionLabel(shift: string | null | undefined, short = false): string {
  if (shift == null || shift === "") return "";
  const key = String(shift).trim().toUpperCase();
  const part = AM.has(key) ? "AM" : PM.has(key) ? "PM" : null;
  if (part === null) return String(shift);
  return short ? part : `${part} session`;
}

/** Today's date as YYYY-MM-DD in the browser's local time zone (not UTC, which shifts the day late at night in India). */
export function localDateISO(d: Date = new Date()): string {
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${month}-${day}`;
}
