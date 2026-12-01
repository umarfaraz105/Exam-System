import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, download, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { AlertIcon, Badge, Button, CalendarIcon, Disclosure, EmptyState, ErrorBox, JobModal, Notice, PageHeader, PinIcon, PrintIcon, SlidersIcon, Spinner, cx } from "../../components/ui";
import { SeatGrid } from "./SeatGrid";
import { SeatLookup } from "./MySeat";
import { SeatingReport } from "./SeatingReport";
import { SeatingSettings } from "./SeatingSettings";
import type { Plan, Preview, SeatTuple, SessionSummary } from "./types";
import { sessionLabel } from "../../lib/time";

const FINISHED = new Set(["READY", "FAILED", "CONFIRMED", "SUPERSEDED"]);
const key = (s: SessionSummary): string => `${s.date}|${s.shift}`;
interface BlockRow { id: number; block_no: number; room_no: string; building: string; rows: number; cols: number; students: number }
interface Grid { block_no: number; building: string; room_no: string; rows: number; cols: number; seats: SeatTuple[]; id?: number }
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const nice = (d: string) => `${MON[Number(d.slice(5, 7)) - 1]} ${Number(d.slice(8))}`;

/** Admin step 6 of 7: generate -> per-session fit -> hall-by-hall preview -> confirm -> charts, attendance, tickets. */
export function SeatingPage() {
  const nav = useNavigate();
  const { year } = useCycle();
  const [plan, setPlan] = useState<Plan | null>(null);
  const [current, setCurrent] = useState<Plan | null>(null);
  const [sel, setSel] = useState<SessionSummary | null>(null);
  const [page, setPage] = useState(1);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [blocks, setBlocks] = useState<BlockRow[] | null>(null);
  const [blockId, setBlockId] = useState<number | null>(null);
  const [grid, setGrid] = useState<Grid | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  const loadCurrent = useCallback(async () => {
    try { setCurrent(await api<Plan>(`/seating/plans/current?academic_year=${encodeURIComponent(year)}`)); } catch { setCurrent(null); }
  }, [year]);
  useEffect(() => { void loadCurrent(); }, [loadCurrent]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    const pdfRunning = plan && Object.values(plan.pdfs).some((p) => p.status === "RUNNING");
    if (plan && (!FINISHED.has(plan.status) || pdfRunning)) {
      timer.current = window.setTimeout(() => api<Plan>(`/seating/plans/${plan.id}`).then(setPlan).catch((e) => setError(errorText(e))), 1500);
    }
    return () => window.clearTimeout(timer.current);
  }, [plan]);

  const shown = plan ?? current;
  const confirmed = shown?.status === "CONFIRMED";

  // preview (unconfirmed plan): one block per page from the plan file
  useEffect(() => {
    if (!plan || !sel || confirmed || plan.status === "PENDING" || plan.status === "RUNNING" || !sel.ok) { setPreview(null); return; }
    api<Preview>(`/seating/plans/${plan.id}/sessions/${sel.date}/${sel.session}?page=${page}&size=1`).then(setPreview).catch((e) => setError(errorText(e)));
  }, [plan, sel, page, confirmed]);
  // confirmed plan: real blocks of the session
  useEffect(() => {
    setBlocks(null); setBlockId(null); setGrid(null);
    if (!sel || !confirmed) return;
    api<BlockRow[]>(`/seating/blocks?day=${sel.date}&shift=${sel.session}`).then((b) => { setBlocks(b); setBlockId(b[0]?.id ?? null); }).catch((e) => setError(errorText(e)));
  }, [sel, confirmed]);
  useEffect(() => {
    if (blockId === null) return;
    api<Grid>(`/seating/blocks/${blockId}`).then(setGrid).catch((e) => setError(errorText(e)));
  }, [blockId]);

  async function generate() {
    setBusy(true); setError(null); setNotice(null); setSel(null); setPreview(null); setPage(1);
    try { setPlan(await api<Plan>("/seating/plans", { method: "POST", json: { academic_year: year } })); }
    catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  async function confirm() {
    if (!plan) return;
    setBusy(true); setError(null);
    try {
      const r = await api<{ blocks: number; seats: number }>(`/seating/plans/${plan.id}/confirm`, { method: "POST" });
      setNotice(`Seating confirmed: ${r.blocks} blocks, ${r.seats} seats.`);
      setPlan(await api<Plan>(`/seating/plans/${plan.id}`));
      await loadCurrent();
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  async function makePdf(s: SessionSummary) {
    if (!shown) return;
    setError(null);
    try { await api(`/seating/plans/${shown.id}/pdf/${s.date}/${s.session}`, { method: "POST" }); setPlan(await api<Plan>(`/seating/plans/${shown.id}`)); }
    catch (e) { setError(errorText(e)); }
  }
  const dl = (path: string, name: string) => download(path, name).catch((e) => setError(errorText(e)));

  const sessions = shown?.summary?.sessions ?? [];
  const view: Grid | null = confirmed ? grid : preview?.blocks[0] ?? null;
  const hallCount = confirmed ? blocks?.length ?? 0 : preview?.blocks_total ?? 0;
  const tot = shown?.summary?.totals;
  const empty = view ? view.rows * view.cols - view.seats.length : 0;

  return (
    <>
      <PageHeader title="Seating allocation" step={6} state={!shown ? null : confirmed ? <Badge tone="ok">Confirmed</Badge> : <Badge tone="info">Preview mode</Badge>}>
        <Button variant="outline" onClick={() => nav("/admin/rooms")}>Back</Button>
        {plan?.status === "READY" && <Button variant="dark" onClick={confirm} disabled={busy || !plan.summary?.ok}>Confirm seating</Button>}
        <Button onClick={generate} disabled={busy}>Generate seating plan</Button>
      </PageHeader>
      {current?.stale && (
        <p role="alert" className="flex gap-3 rounded-md border-l-4 border-warn bg-warn/10 px-4 py-3 text-sm text-warn"><AlertIcon className="mt-0.5 shrink-0" />
          The confirmed seating is out of date: {current.stale_reason}. Seats of affected exams were removed; generate and confirm a new plan.</p>
      )}
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      {plan?.status === "FAILED" && <ErrorBox message={plan.error ?? "The seating job failed"} />}
      {!!tot?.last_resort_adjacencies && (
        <p role="alert" className="rounded-md border-l-4 border-brand bg-brand-light px-4 py-3 text-sm text-brand-dark">
          {tot.last_resort_adjacencies} same-course neighbour pair(s) in this plan were allowed as a last resort. Every one is listed in the report and written to the audit log.
        </p>
      )}

      {!shown ? (
        <EmptyState icon={<CalendarIcon />}><p className="font-semibold text-ink">No seating plan for {year} yet.</p><p className="mt-1">Generate one once the timetable is published.</p></EmptyState>
      ) : shown.summary && (
        <section className="overflow-hidden rounded-card border border-line bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-6 py-4">
            <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Plan #{shown.id} · sessions</h2>
            <p className="flex flex-wrap gap-2">
              {shown.summary.ok ? <Badge tone="ok">all sessions fit</Badge> : <Badge tone="danger">{shown.summary.infeasible_sessions.length} session(s) do not fit</Badge>}
              <Badge tone="muted">{shown.summary.students_total} seat allocations</Badge>
            </p>
          </div>
          <div className="max-h-80 overflow-auto">
            <div className="overflow-x-auto"><table className="w-full min-w-[760px]">
              <thead className="table-head sticky top-0"><tr><th>Date</th><th>Session</th><th>Students</th><th>Courses</th><th>Halls</th><th>Fill</th><th>Result</th><th /></tr></thead>
              <tbody className="table-body">
                {sessions.map((s) => {
                  const pdf = shown.pdfs[key(s)];
                  const active = sel && key(sel) === key(s);
                  return (
                    <tr key={key(s)} data-testid={`session-${s.date}-${s.session}`} className={cx("align-top", !s.ok && "!bg-danger/10", active && "!bg-brand-light/50")}>
                      <td className="font-semibold">{s.date}</td><td>{sessionLabel(s.session, true)}</td><td>{s.students}</td><td>{s.courses.length}</td>
                      <td>{s.blocks_needed}/{s.blocks_available}</td><td>{Math.round(s.utilization * 100)}%</td>
                      <td className="max-w-xs">{s.ok ? <Badge tone="ok">fits</Badge> : <><Badge tone="danger">does not fit</Badge><p role="alert" className="mt-1 text-xs text-danger">{s.explanation}</p></>}</td>
                      <td className="whitespace-nowrap text-right">
                        {s.ok && <Button variant="secondary" size="sm" onClick={() => { setSel(s); setPage(1); }}>{confirmed ? "Open" : "Preview"}</Button>}
                        {confirmed && (pdf?.status === "READY"
                          ? <Button variant="ghost" size="sm" onClick={() => dl(`/seating/plans/${shown.id}/pdf/${s.date}/${s.session}`, `seating-${s.date}-${s.session}.pdf`)}>Session PDF</Button>
                          : <Button variant="ghost" size="sm" disabled={pdf?.status === "RUNNING"} onClick={() => makePdf(s)}>{pdf?.status === "RUNNING" ? "Rendering…" : "Make session PDF"}</Button>)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table></div>
          </div>
          {plan?.status === "READY" && !plan.summary?.ok && <p className="border-t border-line px-6 py-3 text-sm text-danger">Fix the sessions marked “does not fit” (add rooms or move courses), then generate again.</p>}
        </section>
      )}

      {sel && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-line bg-surface p-4">
            <div className="flex flex-wrap gap-3">
              <span className="inline-flex items-center gap-3 rounded-md border border-line bg-surface-alt px-4 py-2.5 text-xs font-bold uppercase tracking-wider">Session: {nice(sel.date)} ({sessionLabel(sel.session, true)}) <CalendarIcon className="text-ink-muted" /></span>
              {confirmed ? (
                <label className="inline-flex items-center gap-2 rounded-md border border-line bg-surface-alt px-3 py-1.5"><span className="sr-only">Hall</span><PinIcon className="text-ink-muted" />
                  <select aria-label="Hall" value={blockId ?? ""} onChange={(e) => setBlockId(Number(e.target.value))} className="bg-transparent py-1 text-xs font-bold uppercase tracking-wider focus:outline-none">
                    {(blocks ?? []).map((b) => <option key={b.id} value={b.id}>Hall {b.room_no} ({b.students}/{b.rows * b.cols} seats) · block {b.block_no}</option>)}
                  </select></label>
              ) : view && (
                <span className="inline-flex items-center gap-2 rounded-md border border-line bg-surface-alt px-2 py-1">
                  <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous block</Button>
                  <span className="text-xs font-bold uppercase tracking-wider">Hall {view.room_no} · block {view.block_no} of {hallCount}</span>
                  <Button variant="ghost" size="sm" disabled={page >= hallCount} onClick={() => setPage((p) => p + 1)}>Next block</Button>
                </span>
              )}
            </div>
            {confirmed && blockId !== null && grid && (
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" size="sm" onClick={() => dl(`/seating/blocks/${blockId}/chart.pdf`, `block-${grid.block_no}.pdf`)}><PrintIcon />Print chart</Button>
                <Button variant="secondary" size="sm" onClick={() => dl(`/reports/attendance.pdf?block_id=${blockId}`, `attendance-block-${grid.block_no}.pdf`)}>Attendance</Button>
                <Button variant="secondary" size="sm" onClick={() => dl(`/reports/hall-tickets.pdf?block_id=${blockId}&academic_year=${encodeURIComponent(year)}`, `hall-tickets-block-${grid.block_no}.pdf`)}>Tickets</Button>
              </div>
            )}
          </div>
          {!view ? <Spinner /> : (
            <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[1fr_280px]">
              <section className="rounded-card border border-line bg-surface p-6" aria-label={`Hall ${view.room_no}`}>
                <p className="mb-4 text-sm font-semibold text-ink">{view.building} · Room {view.room_no} · Block {view.block_no}</p>
                <SeatGrid rows={view.rows} cols={view.cols} seats={view.seats} />
              </section>
              <aside className="rounded-card border border-line border-t-4 border-t-warn bg-surface p-6" aria-label="Allocation status">
                <h2 className="label mb-5 tracking-[0.2em]">Allocation status</h2>
                <div className="border-b border-line pb-5">
                  <p className="flex items-center justify-between text-sm font-bold uppercase">Empty seats ({empty})<AlertIcon className={empty ? "text-warn" : "text-ok"} /></p>
                  <p className="mt-1.5 text-xs italic text-ink-muted">{empty ? `${view.seats.length} of ${view.rows * view.cols} seats used in this hall. Reasons per hall are in the seating report.` : "This hall is full."}</p>
                </div>
                <div className="pt-5">
                  <p className="text-sm font-bold uppercase">Plan totals</p>
                  <ul className="mt-2 space-y-1 text-xs text-ink-muted">
                    <li>Same-branch neighbours: <b className="text-ink">{tot?.same_branch_adjacencies ?? sel.same_branch_neighbours}</b></li>
                    <li>Empty seats (all halls): <b className="text-ink">{tot?.empty_seats ?? "–"}</b></li>
                    <li>Last-resort same-course pairs: <b className={tot?.last_resort_adjacencies ? "text-brand" : "text-ink"}>{tot?.last_resort_adjacencies ?? 0}</b></li>
                  </ul>
                  <button className="link mt-4" onClick={() => document.getElementById("seating-report")?.scrollIntoView({ behavior: "smooth" })}>Open the seating report</button>
                </div>
              </aside>
            </div>
          )}
        </>
      )}

      <Disclosure title="Fine-tune seating algorithm" icon={<SlidersIcon />}><SeatingSettings /></Disclosure>
      {shown && (shown.status === "READY" || shown.status === "CONFIRMED") && shown.summary && <div id="seating-report"><SeatingReport planId={shown.id} /></div>}
      <SeatLookup />
      {plan && !FINISHED.has(plan.status) && <JobModal title="Building the seating plan" text="Interleaving courses hall by hall and filling blocks continuously…" progress={plan.progress} />}
    </>
  );
}
