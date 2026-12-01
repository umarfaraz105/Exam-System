import { useMemo } from "react";
import type { Seat } from "./types";

/**
 * Hue for a course: courses in the same block are spread evenly around the colour wheel (sorted by code), so
 * two courses never get similar colours. Kept for callers that need a free colour; the grid itself uses the six
 * brand roster tints (Course 1 … Course 6) and falls back to hues beyond six courses.
 */
export function courseHue(courses: string[], code: string): number {
  const sorted = [...new Set(courses)].sort();
  const i = Math.max(0, sorted.indexOf(code));
  return Math.round((i * 360) / Math.max(1, sorted.length));
}

const TINTS = ["rgb(var(--tint-1))", "rgb(var(--tint-2))", "rgb(var(--tint-3))", "rgb(var(--tint-4))", "rgb(var(--tint-5))", "rgb(var(--tint-6))"];
/** Seat label used on the wireframe and the printed chart: row letter + seat number (A1 = front-left). */
export const seatLabel = (r: number, c: number): string => `${r <= 26 ? String.fromCharCode(64 + r) : `R${r}-`}${c}`;

interface Props { rows: number; cols: number; seats: Seat[]; highlightUsn?: string }

/** Room grid: row A is the front. Empty seats are dashed. Course code printed in every cell (colour is never the only cue). */
export function SeatGrid({ rows, cols, seats, highlightUsn }: Props) {
  const cells = useMemo(() => new Map(seats.map((s) => [`${s[2]},${s[3]}`, s])), [seats]);
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const s of seats) m.set(s[1], (m.get(s[1]) ?? 0) + 1);
    return [...m.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [seats]);
  const codes = counts.map(([c]) => c);
  const bg = (code: string): string => {
    const i = codes.indexOf(code);
    return i >= 0 && i < TINTS.length && codes.length <= TINTS.length ? TINTS[i] : `hsl(${courseHue(codes, code)} 70% 90%)`;
  };
  return (
    <div className="space-y-4">
      <ul className="flex flex-wrap gap-x-6 gap-y-2 border-b border-line pb-4 text-[11px] font-semibold uppercase tracking-wider text-ink-muted" aria-label="Courses in this block">
        {counts.map(([c, n], i) => (
          <li key={c} className="flex items-center gap-2"><span className="h-4 w-4 rounded border border-black/5" style={{ backgroundColor: bg(c) }} />Course {i + 1}: {c} · {n}</li>
        ))}
        <li className="flex items-center gap-2 italic text-ink-muted/70"><span className="h-4 w-4 rounded border border-dashed border-ink-muted/50" />Empty seat</li>
      </ul>
      <p className="text-center text-[10px] font-bold uppercase tracking-[0.3em] text-ink-muted">▲ Front of the room</p>
      <div className="overflow-x-auto pb-2">
        <table role="grid" aria-label="Seating grid" className="mx-auto border-separate border-spacing-2">
          <tbody key={`${rows}x${cols}-${seats.length}-${codes.join()}`}>
            {Array.from({ length: rows }, (_, r) => (
              <tr key={r}>
                {Array.from({ length: cols }, (_, c) => {
                  const s = cells.get(`${r + 1},${c + 1}`);
                  const lbl = seatLabel(r + 1, c + 1);
                  if (!s) {
                    return (
                      <td key={c} role="gridcell" aria-label={`Row ${r + 1} seat ${c + 1}: empty`}
                        style={{ animationDelay: `${Math.min(360, (r + c) * 14)}ms` }}
                        className="pop-in h-[68px] w-[76px] rounded-md border-2 border-dashed border-line text-center text-[11px] font-semibold text-ink-muted/50">{lbl}</td>
                    );
                  }
                  const me = !!highlightUsn && s[0] === highlightUsn;
                  return (
                    <td key={c} role="gridcell" data-course={s[1]} aria-label={`Row ${r + 1} seat ${c + 1}: ${s[0]} ${s[1]}`} title={`${lbl}: ${s[0]} (${s[1]})`}
                      style={{ backgroundColor: bg(s[1]), animationDelay: `${Math.min(360, (r + c) * 14)}ms` }}
                      className={`pop-in h-[68px] w-[76px] rounded-md border border-black/5 text-center leading-tight transition-shadow duration-150 hover:shadow-lift ${me ? "ring-2 ring-brand font-bold" : ""}`}>
                      <span className="block text-xs font-bold text-ink">{lbl}</span>
                      <span className="mt-0.5 block truncate px-1 text-[9.5px] text-charcoal">{s[0]}</span>
                      <span className="block text-[9px] text-ink-muted">{s[1]}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
