import { useCallback, useEffect, useState } from "react";
import { api, download, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { BuildingIcon, DownloadIcon, EmptyState, ErrorBox, Notice, Spinner, cx } from "../../components/ui";
import { PortalCard } from "./shared";
import { sessionLabel } from "../../lib/time";

interface Sess { date: string; session: string; halls: number }
interface Hall { block_id: number; block_no: number; room_id: number; room_no: string; building: string; seats: number; students: number; ready: boolean; seating_printed: boolean; attendance_printed: boolean }
interface Ov { date: string; session: string; seating_confirmed: boolean; stats: { halls: number; ready: number; seating_printed: number; attendance_printed: number; students: number; duty_roster: string }; halls: Hall[] }

/** Exam Office portal: per-session hall checklist (ready, chart printed, attendance printed) and granted reports. */
export function StaffPortal() {
  const { year } = useCycle();
  const y = encodeURIComponent(year);
  const [sessions, setSessions] = useState<Sess[] | null>(null);
  const [sel, setSel] = useState<string>("");
  const [ov, setOv] = useState<Ov | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    api<{ items: Sess[] }>(`/ops/sessions?academic_year=${y}`).then((r) => { setSessions(r.items); if (r.items[0]) setSel(`${r.items[0].date}|${r.items[0].session}`); }).catch((e) => { setError(errorText(e)); setSessions([]); });
  }, [y]);
  const load = useCallback(() => {
    if (!sel) return;
    const [d, s] = sel.split("|");
    api<Ov>(`/ops/overview?academic_year=${y}&day=${d}&shift=${s}`).then(setOv).catch((e) => setError(errorText(e)));
  }, [sel, y]);
  useEffect(load, [load]);

  async function flag(rooms: number[], change: Partial<Record<"ready" | "seating_printed" | "attendance_printed", boolean>>, note: string) {
    if (!ov) return;
    setError(null);
    try { await api("/ops/halls", { method: "PUT", json: { date: ov.date, shift: ov.session, room_ids: rooms, ...change } }); setMsg(note); load(); }
    catch (e) { setError(errorText(e)); }
  }
  async function printChart(h: Hall) {
    try { await download(`/seating/blocks/${h.block_id}/chart.pdf`, `block-${h.block_no}.pdf`); await flag([h.room_id], { seating_printed: true }, `Seating chart for ${h.room_no} downloaded and marked printed.`); }
    catch (e) { setError(errorText(e)); }
  }
  async function printAttendance() {
    if (!ov) return;
    try { await download(`/reports/attendance.pdf?day=${ov.date}&shift=${ov.session}`, `attendance-${ov.date}-${ov.session}.pdf`); await flag(ov.halls.map((h) => h.room_id), { attendance_printed: true }, `Attendance sheets for ${ov.date} ${ov.session} downloaded and marked printed.`); }
    catch (e) { setError(errorText(e)); }
  }
  const dl = (p: string, n: string) => download(p, n).catch((e) => setError(errorText(e)));
  const s = ov?.stats;
  const Stat = ({ label, value, ok }: { label: string; value: string; ok?: boolean }) => (
    <div className="rounded-xl border border-line bg-white p-4 shadow-sm sm:p-5">
      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-muted">{label}</p>
      <p className={cx("mt-2 text-xl font-bold sm:text-2xl", ok ? "text-ok" : "text-ink")}>{value}</p>
    </div>
  );
  return (
    <div className="space-y-5">
      {error && <ErrorBox message={error} />}
      {msg && <Notice>{msg}</Notice>}

      {/* Session selector */}
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-sm font-semibold text-ink" htmlFor="ops-session">Session</label>
        <select id="ops-session" value={sel} onChange={(e) => setSel(e.target.value)}
          className="rounded-lg border border-line bg-white px-3 py-2 text-sm shadow-sm focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/20">
          {(sessions ?? []).map((x) => (
            <option key={`${x.date}|${x.session}`} value={`${x.date}|${x.session}`}>
              {x.date} {sessionLabel(x.session, true)} · {x.halls} halls
            </option>
          ))}
        </select>
      </div>

      {!sessions ? <Spinner /> : sessions.length === 0
        ? <EmptyState>Seating has not been confirmed for {year} yet. The hall checklist appears once it is.</EmptyState>
        : (
          <>
            {/* Stats — 2 cols on mobile, 4 on lg */}
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Halls ready" value={s ? `${s.ready} / ${s.halls}` : "…"} />
              <Stat label="Seating printed" value={s ? `${s.seating_printed} / ${s.halls}` : "…"} />
              <Stat label="Attendance printed" value={s ? `${s.attendance_printed} / ${s.halls}` : "…"} />
              <Stat label="Duty roster" value={!s ? "…" : s.duty_roster === "PUBLISHED" ? "Finalized ✓" : s.duty_roster === "STALE" ? "Out of date" : "Not published"} ok={s?.duty_roster === "PUBLISHED"} />
            </div>

            <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[2fr_1fr]">
              <PortalCard title="Operations queue">
                <div className="space-y-3 p-4 sm:p-5">
                  {/* Bulk attendance */}
                  {ov && ov.halls.length > 0 && (
                    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line px-4 py-4 sm:gap-4 sm:px-5">
                      <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-line/60 text-ink-muted">
                        <DownloadIcon />
                      </span>
                      <div className="flex-1 min-w-0">
                        <p className="font-semibold text-ink">Attendance sheets · {ov.date} {sessionLabel(ov.session, true)}</p>
                        <p className="text-xs text-ink-muted">{ov.halls.length} halls, {s?.students} students</p>
                      </div>
                      <button onClick={printAttendance}
                        className="shrink-0 rounded-lg border border-line px-4 py-2 text-xs font-semibold text-charcoal hover:bg-surface-alt">
                        Print bulk
                      </button>
                    </div>
                  )}
                  {/* Per-hall rows */}
                  {(ov?.halls ?? []).map((h) => (
                    <div key={h.block_id}
                      className={cx("flex flex-wrap items-center gap-3 rounded-xl border px-4 py-4 sm:gap-4 sm:px-5",
                        h.ready ? "border-ok/30 bg-ok/5" : "border-line")}>
                      <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-line/60 text-ink-muted">
                        <BuildingIcon />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="font-semibold text-ink">Hall {h.room_no}</p>
                        <p className="text-xs text-ink-muted">
                          {h.building} · Block {h.block_no} · {h.students}/{h.seats} seats
                          {h.seating_printed ? " · chart ✓" : ""}
                          {h.attendance_printed ? " · attendance ✓" : ""}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button onClick={() => printChart(h)}
                          className="rounded-lg border border-line px-3 py-1.5 text-xs font-semibold text-charcoal hover:bg-surface-alt">
                          Print seating
                        </button>
                        <button
                          onClick={() => flag([h.room_id], { ready: !h.ready }, `Hall ${h.room_no} marked ${h.ready ? "not ready" : "ready"}.`)}
                          className={cx("rounded-lg px-3 py-1.5 text-xs font-semibold",
                            h.ready ? "border border-ok/30 text-ok" : "bg-brand text-white hover:bg-brand-dark")}>
                          {h.ready ? "Ready ✓" : "Mark ready"}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </PortalCard>

              <div className="space-y-4">
                <PortalCard label="Granted reports">
                  <ul className="divide-y divide-line">
                    {([
                      ["Final duty roster", `/reports/duty-roster.pdf?academic_year=${y}`, "duty-roster.pdf"],
                      ["Final timetable", `/reports/timetable.pdf?academic_year=${y}`, "timetable.pdf"],
                      ["Seating (CSV)", `/reports/seating.csv?academic_year=${y}`, "seating.csv"],
                    ] as [string, string, string][]).map(([t, p, n]) => (
                      <li key={t}>
                        <button onClick={() => dl(p, n)}
                          className="flex w-full items-center justify-between px-5 py-4 text-left text-sm font-semibold text-ink hover:bg-surface-alt">
                          {t}<DownloadIcon />
                        </button>
                      </li>
                    ))}
                  </ul>
                </PortalCard>
                <p className="text-[11px] italic text-ink-muted px-1">
                  Access to planning screens and sensitive reports is restricted to the exam section admin.
                </p>
              </div>
            </div>
          </>
        )
      }
    </div>
  );
}
