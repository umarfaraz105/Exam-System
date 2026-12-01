import { useEffect, useMemo, useState } from "react";
import { type CalendarEvent, MONTHS, WEEKDAYS, firstMonthWith, groupByDate, monthGrid } from "../lib/calendar";
import { fmtRange, sessionLabel } from "../lib/time";

interface Props {
  /** Exams, duties and holidays. Refetch and pass the new list after publish, postponement or a holiday. */
  events: CalendarEvent[];
  title?: string;
}

/**
 * Shared month calendar (Phase 12B) for the student, faculty and HOD screens.
 * Presentational only: the caller fetches. Times and sessions go through src/lib/time.ts.
 */
export function ExamCalendar({ events, title = "Exam calendar" }: Props) {
  const fallback = useMemo(() => {
    const now = new Date();
    return { year: now.getFullYear(), month: now.getMonth() };
  }, []);
  const start = useMemo(() => firstMonthWith(events, fallback), [events, fallback]);
  const [cursor, setCursor] = useState(start);
  useEffect(() => setCursor(start), [start.year, start.month]);

  const grid = useMemo(() => monthGrid(cursor.year, cursor.month), [cursor]);
  const byDate = useMemo(() => groupByDate(events), [events]);

  const step = (delta: number) =>
    setCursor((c) => {
      const idx = c.year * 12 + c.month + delta;
      return { year: Math.floor(idx / 12), month: idx % 12 };
    });

  return (
    <section aria-label={title} className="space-y-3">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-semibold">{title}</h3>
        <div className="flex items-center gap-2">
          <button type="button" className="rounded border px-2 py-1 text-sm" onClick={() => step(-1)} aria-label="Previous month">
            ‹
          </button>
          <span className="min-w-[10rem] text-center text-sm font-medium" aria-live="polite">
            {`${MONTHS[cursor.month]} ${cursor.year}`}
          </span>
          <button type="button" className="rounded border px-2 py-1 text-sm" onClick={() => step(1)} aria-label="Next month">
            ›
          </button>
          <button type="button" className="rounded border px-2 py-1 text-sm" onClick={() => setCursor(fallback)}>
            Today
          </button>
        </div>
      </header>

      <div className="overflow-x-auto">
        <table className="w-full min-w-0 table-fixed border-collapse text-xs sm:min-w-[42rem] sm:text-sm">
          <thead>
            <tr>
              {WEEKDAYS.map((w) => (
                <th key={w} scope="col" className="border px-1 py-1 text-left font-medium">
                  {w}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {grid.map((row, r) => (
              <tr key={r}>
                {row.map((cell) => {
                  const dayEvents = byDate[cell.iso] ?? [];
                  return (
                    <td
                      key={cell.iso}
                      data-date={cell.iso}
                      className={`align-top border p-1 ${cell.inMonth ? "" : "text-gray-400"}`}
                    >
                      <div className="text-xs font-semibold">{cell.day}</div>
                      <ul className="space-y-0.5 sm:space-y-1">
                        {dayEvents.map((e, i) =>
                          e.kind === "holiday" ? (
                            <li key={`${e.kind}-${i}`} className="rounded bg-amber-100 px-1 text-xs">
                              {e.title}
                            </li>
                          ) : (
                            <li
                              key={`${e.kind}-${e.title}-${e.shift ?? ""}-${i}`}
                              className={`truncate rounded px-0.5 text-[10px] sm:px-1 sm:text-xs ${e.kind === "duty" ? "bg-sky-100" : "bg-emerald-100"}`}
                            >
                              <span className="font-medium">{e.title}</span>
                              {e.shift ? <span className="hidden sm:inline"> · {sessionLabel(e.shift, true)}</span> : null}
                              {e.start ? <span className="hidden text-gray-600 sm:block">{fmtRange(e.start, e.end)}</span> : null}
                            </li>
                          ),
                        )}
                      </ul>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
