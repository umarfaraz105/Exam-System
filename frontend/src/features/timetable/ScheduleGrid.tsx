import { useMemo, useState, type DragEvent } from "react";
import { AlertIcon, cx } from "../../components/ui";
import type { Entry, Shift, Violation } from "./types";
import { sessionLabel } from "../../lib/time";
import { isHoliday, isWeekend } from "../../data/holidays";

export interface CourseMeta { name: string; students: number }
const SHIFTS: { id: Shift; label: string; time: string }[] = [
  { id: "MORNING", label: sessionLabel("MORNING"), time: "09:00 AM - 12:00 PM" }, 
  { id: "AFTERNOON", label: sessionLabel("AFTERNOON"), time: "02:00 PM - 05:00 PM" }
];
const DAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Every date from start to end inclusive (ISO strings, UTC-safe). */
export function dateRange(start: string, end: string): string[] {
  const out: string[] = [];
  const d = new Date(`${start}T00:00:00Z`), e = new Date(`${end}T00:00:00Z`);
  for (let i = 0; d <= e && i < 120; i++) { out.push(d.toISOString().slice(0, 10)); d.setUTCDate(d.getUTCDate() + 1); }
  return out;
}

interface Props {
  entries: Entry[]; 
  dates: string[]; 
  meta: Record<string, CourseMeta>; 
  violations: Violation[];
  editable: boolean; 
  onMove: (index: number, date: string, shift: Shift) => void;
  fullscreen?: boolean;
  onToggleFullscreen?: () => void;
}

/**
 * Exam schedule grid (dates x AM/PM session). Cards can be dragged to another cell, or moved with the
 * keyboard (focus a card, press Enter to pick it up, then Enter on a target cell). Cards with a blocking
 * error are red and dashed; the server revalidates after every move.
 */
export function ScheduleGrid({ entries, dates, meta, violations, editable, onMove, fullscreen, onToggleFullscreen }: Props) {
  const [picked, setPicked] = useState<number | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const errorsOf = useMemo(() => {
    const m = new Map<string, Violation[]>();
    for (const v of violations) if (v.severity === "error" && v.course_code) m.set(v.course_code, [...(m.get(v.course_code) ?? []), v]);
    return m;
  }, [violations]);
  const cell = (d: string, s: Shift) => entries.map((e, i) => ({ e, i })).filter(({ e }) => e.date === d && e.shift === s);
  const drop = (ev: DragEvent, d: string, s: Shift) => {
    ev.preventDefault(); setOver(null);
    const i = Number(ev.dataTransfer.getData("text/plain"));
    if (Number.isInteger(i)) onMove(i, d, s);
  };
  if (!dates.length) return null;
  
  if (fullscreen) {
    return (
      <div className="fixed inset-0 z-50 flex flex-col bg-surface">
        {/* Header bar with minimize button */}
        <div className="flex items-center justify-between border-b border-line bg-gradient-to-r from-surface-alt to-surface px-6 py-4 shadow-sm">
          <div>
            <h2 className="text-lg font-bold text-ink">Exam Timetable - Fullscreen View</h2>
            <div className="mt-1 flex items-center gap-4 text-xs">
              <div className="flex items-center gap-1.5">
                <div className="h-3 w-3 rounded-sm bg-warn/20 border border-warn/50"></div>
                <span className="text-ink-muted">Weekend</span>
              </div>
              <div className="flex items-center gap-1.5">
                <div className="h-3 w-3 rounded-sm bg-brand/20 border border-brand/50"></div>
                <span className="text-ink-muted">National Holiday</span>
              </div>
              <div className="flex items-center gap-1.5">
                <div className="h-3 w-3 rounded-sm bg-info/20 border border-info/50"></div>
                <span className="text-ink-muted">State Holiday</span>
              </div>
              <div className="flex items-center gap-1.5">
                <div className="h-3 w-3 rounded-sm bg-surface-alt border border-line"></div>
                <span className="text-ink-muted">Restricted Holiday</span>
              </div>
            </div>
          </div>
          {onToggleFullscreen && (
            <button
              onClick={onToggleFullscreen}
              className="flex items-center gap-2 rounded-lg border-2 border-brand bg-brand px-4 py-2.5 text-sm font-bold text-white shadow-md hover:bg-brand/90 transition-all hover:scale-105"
              title="Minimize to normal view"
            >
              <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
              Minimize
            </button>
          )}
        </div>
        
        {/* Grid takes remaining space */}
        <div className="flex-1 overflow-auto p-6">
          <div className="overflow-x-auto rounded-lg border border-line shadow-sm">
            <div className="grid min-w-max bg-surface" style={{ gridTemplateColumns: `100px repeat(${dates.length}, minmax(200px, 1fr))` }} role="grid" aria-label="Exam schedule grid">
              <div className="border-b border-r border-line bg-gradient-to-br from-surface-alt to-surface-alt/70" />
              {dates.map((d) => {
                const dt = new Date(`${d}T00:00:00Z`);
                const weekend = isWeekend(d);
                const holiday = isHoliday(d);
                return (
                  <div key={d} role="columnheader" className={cx(
                    "border-b border-r border-line px-4 py-4 text-center last:border-r-0 transition-colors relative",
                    holiday?.type === 'national' && "bg-brand/10 border-b-brand/40",
                    holiday?.type === 'state' && "bg-info/10 border-b-info/40",
                    holiday?.type === 'restricted' && "bg-surface-alt/70 border-b-line",
                    !holiday && weekend && "bg-warn/10 border-b-warn/30",
                    !holiday && !weekend && "bg-gradient-to-br from-surface-alt to-surface-alt/70"
                  )}>
                    <p className="text-xs font-bold uppercase tracking-wider text-ink">{DAY[dt.getUTCDay()]}</p>
                    <p className="text-sm font-semibold text-brand mt-0.5">{MON[dt.getUTCMonth()]} {dt.getUTCDate()}</p>
                    {holiday && (
                      <div className="mt-2 text-[10px] font-bold uppercase text-ink-muted leading-tight" title={holiday.description}>
                        {holiday.name}
                      </div>
                    )}
                  </div>
                );
              })}
              {SHIFTS.map((s) => (
                <div key={s.id} className="contents" role="row">
                  <div className="flex flex-col items-center justify-center gap-2 border-r border-t border-line bg-gradient-to-br from-surface-alt via-surface-alt to-surface p-3">
                    <span className="text-xs font-bold uppercase tracking-wider text-ink">{s.label}</span>
                    <div className="h-px w-8 bg-line" />
                    <span className="text-[10px] text-ink-muted text-center leading-tight font-medium">{s.time}</span>
                  </div>
                  {dates.map((d) => {
                    const k = `${d}|${s.id}`;
                    const target = editable && picked !== null;
                    const weekend = isWeekend(d);
                    const holiday = isHoliday(d);
                    return (
                      <div key={k} role="gridcell" aria-label={`${d} ${s.label}${holiday ? ` - ${holiday.name}` : ''}`} tabIndex={target ? 0 : -1}
                        onDragOver={(e) => { if (editable) { e.preventDefault(); setOver(k); } }} onDragLeave={() => setOver(null)} onDrop={(e) => drop(e, d, s.id)}
                        onKeyDown={(e) => { if (target && e.key === "Enter") { onMove(picked!, d, s.id); setPicked(null); } }}
                        className={cx(
                          "min-h-[150px] space-y-2.5 border-r border-t border-line p-3 last:border-r-0 transition-all",
                          holiday?.type === 'national' && "bg-brand/5",
                          holiday?.type === 'state' && "bg-info/5",
                          holiday?.type === 'restricted' && "bg-surface-alt/30",
                          !holiday && weekend && "bg-surface-alt/30",
                          over === k && "bg-brand/10 ring-2 ring-brand/40 ring-inset",
                          target && "outline-dashed outline-2 -outline-offset-4 outline-brand/50"
                        )}>
                        {cell(d, s.id).map(({ e, i }) => {
                          const errs = errorsOf.get(e.course_code) ?? [];
                          const m = meta[e.course_code];
                          return (
                            <div key={`${e.course_code}-${i}`} draggable={editable} tabIndex={editable ? 0 : -1} data-testid={`card-${e.course_code}`}
                              onDragStart={(ev) => ev.dataTransfer.setData("text/plain", String(i))}
                              onKeyDown={(ev) => { if (editable && ev.key === "Enter") { ev.stopPropagation(); setPicked(picked === i ? null : i); } }}
                              title={errs.map((v) => v.message).join("\n") || undefined}
                              aria-label={`${e.course_code}${errs.length ? ", conflict" : ""}${picked === i ? ", picked up" : ""}`}
                              className={cx(
                                "rounded-lg border p-3.5 text-left shadow-sm transition-all hover:shadow-md",
                                editable && "cursor-grab active:cursor-grabbing hover:scale-[1.02]",
                                errs.length ? "border-2 border-dashed border-brand bg-gradient-to-br from-brand-light to-brand-light/70" : "border-line bg-gradient-to-br from-white to-surface shadow-sm",
                                picked === i && "ring-4 ring-brand/50 scale-105 shadow-lg"
                              )}>
                              <div className="flex items-start justify-between gap-2">
                                <p className={cx("font-mono text-xs font-bold", errs.length ? "text-brand" : "text-ink-muted")}>{e.course_code}</p>
                                {errs.length > 0 && <AlertIcon className="text-brand" />}
                              </div>
                              <p className={cx("mt-2 text-sm font-bold uppercase leading-tight", errs.length ? "text-brand" : "text-ink")}>{m?.name ?? e.course_code}</p>
                              <p className="mt-2 flex items-center gap-1.5 text-xs text-ink-muted">
                                {errs.length ? (
                                  <span className="inline-flex items-center gap-1 rounded-full bg-brand/20 px-2 py-0.5 font-bold uppercase text-brand">
                                    <AlertIcon className="h-3 w-3" />
                                    Conflict
                                  </span>
                                ) : m ? (
                                  <>
                                    <svg className="h-3.5 w-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z" />
                                    </svg>
                                    {m.students} students
                                  </>
                                ) : ""}
                              </p>
                            </div>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    );
  }
  
  return (
    <div className="relative overflow-x-auto rounded-card border border-line bg-surface shadow-md">
      {/* Maximize button for normal view */}
      {onToggleFullscreen && (
        <button
          onClick={onToggleFullscreen}
          className="absolute top-4 right-4 z-10 flex items-center gap-2 rounded-lg border-2 border-brand bg-brand px-4 py-2.5 text-sm font-bold text-white shadow-md hover:bg-brand/90 transition-all hover:scale-105"
          title="Maximize to fullscreen"
        >
          <svg className="h-5 w-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4" />
          </svg>
          Maximize
        </button>
      )}
      
      <div className="p-6">
        <div className="overflow-x-auto rounded-lg border border-line shadow-sm">
          <div className="grid min-w-max bg-surface" style={{ gridTemplateColumns: `100px repeat(${dates.length}, minmax(200px, 1fr))` }} role="grid" aria-label="Exam schedule grid">
          <div className="border-b border-r border-line bg-gradient-to-br from-surface-alt to-surface-alt/70" />
          {dates.map((d) => {
            const dt = new Date(`${d}T00:00:00Z`);
            const weekend = isWeekend(d);
            const holiday = isHoliday(d);
            return (
              <div key={d} role="columnheader" className={cx(
                "border-b border-r border-line px-4 py-4 text-center last:border-r-0 transition-colors relative",
                holiday?.type === 'national' && "bg-brand/10 border-b-brand/40",
                holiday?.type === 'state' && "bg-info/10 border-b-info/40",
                holiday?.type === 'restricted' && "bg-surface-alt/70 border-b-line",
                !holiday && weekend && "bg-warn/10 border-b-warn/30",
                !holiday && !weekend && "bg-gradient-to-br from-surface-alt to-surface-alt/70"
              )}>
                <p className="text-xs font-bold uppercase tracking-wider text-ink">{DAY[dt.getUTCDay()]}</p>
                <p className="text-sm font-semibold text-brand mt-0.5">{MON[dt.getUTCMonth()]} {dt.getUTCDate()}</p>
                {holiday && (
                  <div className="mt-2 text-[10px] font-bold uppercase text-ink-muted leading-tight" title={holiday.description}>
                    {holiday.name}
                  </div>
                )}
              </div>
            );
          })}
          {SHIFTS.map((s) => (
            <div key={s.id} className="contents" role="row">
              <div className="flex flex-col items-center justify-center gap-2 border-r border-t border-line bg-gradient-to-br from-surface-alt via-surface-alt to-surface p-3">
                <span className="text-xs font-bold uppercase tracking-wider text-ink">{s.label}</span>
                <div className="h-px w-8 bg-line" />
                <span className="text-[10px] text-ink-muted text-center leading-tight font-medium">{s.time}</span>
              </div>
              {dates.map((d) => {
                const k = `${d}|${s.id}`;
                const target = editable && picked !== null;
                const weekend = isWeekend(d);
                const holiday = isHoliday(d);
                return (
                  <div key={k} role="gridcell" aria-label={`${d} ${s.label}${holiday ? ` - ${holiday.name}` : ''}`} tabIndex={target ? 0 : -1}
                    onDragOver={(e) => { if (editable) { e.preventDefault(); setOver(k); } }} onDragLeave={() => setOver(null)} onDrop={(e) => drop(e, d, s.id)}
                    onKeyDown={(e) => { if (target && e.key === "Enter") { onMove(picked!, d, s.id); setPicked(null); } }}
                    className={cx(
                      "min-h-[150px] space-y-2.5 border-r border-t border-line p-3 last:border-r-0 transition-all",
                      holiday?.type === 'national' && "bg-brand/5",
                      holiday?.type === 'state' && "bg-info/5",
                      holiday?.type === 'restricted' && "bg-surface-alt/30",
                      !holiday && weekend && "bg-surface-alt/30",
                      over === k && "bg-brand/10 ring-2 ring-brand/40 ring-inset",
                      target && "outline-dashed outline-2 -outline-offset-4 outline-brand/50"
                    )}>
                    {cell(d, s.id).map(({ e, i }) => {
                      const errs = errorsOf.get(e.course_code) ?? [];
                      const m = meta[e.course_code];
                      return (
                        <div key={`${e.course_code}-${i}`} draggable={editable} tabIndex={editable ? 0 : -1} data-testid={`card-${e.course_code}`}
                          onDragStart={(ev) => ev.dataTransfer.setData("text/plain", String(i))}
                          onKeyDown={(ev) => { if (editable && ev.key === "Enter") { ev.stopPropagation(); setPicked(picked === i ? null : i); } }}
                          title={errs.map((v) => v.message).join("\n") || undefined}
                          aria-label={`${e.course_code}${errs.length ? ", conflict" : ""}${picked === i ? ", picked up" : ""}`}
                          className={cx(
                            "rounded-lg border p-3.5 text-left shadow-sm transition-all hover:shadow-md",
                            editable && "cursor-grab active:cursor-grabbing hover:scale-[1.02]",
                            errs.length ? "border-2 border-dashed border-brand bg-gradient-to-br from-brand-light to-brand-light/70" : "border-line bg-gradient-to-br from-white to-surface shadow-sm",
                            picked === i && "ring-4 ring-brand/50 scale-105 shadow-lg"
                          )}>
                          <div className="flex items-start justify-between gap-2">
                            <p className={cx("font-mono text-xs font-bold", errs.length ? "text-brand" : "text-ink-muted")}>{e.course_code}</p>
                            {errs.length > 0 && <AlertIcon className="text-brand" />}
                          </div>
                          <p className={cx("mt-2 text-sm font-bold uppercase leading-tight", errs.length ? "text-brand" : "text-ink")}>{m?.name ?? e.course_code}</p>
                          <p className="mt-2 flex items-center gap-1.5 text-xs text-ink-muted">
                            {errs.length ? (
                              <span className="inline-flex items-center gap-1 rounded-full bg-brand/20 px-2 py-0.5 font-bold uppercase text-brand">
                                <AlertIcon className="h-3 w-3" />
                                Conflict
                              </span>
                            ) : m ? (
                              <>
                                <svg className="h-3.5 w-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z" />
                                </svg>
                                {m.students} students
                              </>
                            ) : ""}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          ))}
          </div>
        </div>
      </div>
    </div>
  );
}
