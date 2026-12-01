import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, download, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { Badge, Button, DownloadIcon, EmptyState, ErrorBox, JobModal, Notice, PageHeader, Spinner, StatCard, Tabs, cx } from "../../components/ui";
import { DutySettings } from "./DutySettings";
import { LeavePanel } from "./LeavePanel";
import { DUTY_LABEL, DUTY_ORDER, type DutyPlan, type DutyType, type FacultyLoad, type Roster, type SessionStatus } from "./types";
import { sessionLabel } from "../../lib/time";

const FINISHED = new Set(["READY", "FAILED", "PUBLISHED", "CLEARED"]);
const reqText = (s: SessionStatus): string => DUTY_ORDER.map((t) => `${DUTY_LABEL[t]} ${s.filled[t]}/${s.required[t]}`).join(" · ");
type Tab = "setup" | "faculty" | "allocation" | "squads" | "reports";
const CHIP: Record<DutyType, { cls: string; short: string }> = {
  SUPERVISOR: { cls: "bg-brand text-white", short: "INV" },
  RELIEVER: { cls: "bg-tint-2 text-charcoal", short: "REL" },
  SQUAD: { cls: "bg-tint-hv text-charcoal", short: "SQD" },
  DCS: { cls: "bg-charcoal text-white", short: "DCS" },
};

interface MatrixRow { faculty_id: number; name: string; department: string | null; total: number; cells: Record<string, { duty_type: DutyType; block_no: number | null; where: string | null }[]> }
interface Matrix { sessions: { date: string; session: string; key: string }[]; total: number; items: MatrixRow[] }

export function RosterView({ roster }: { roster: Roster }) {
  const by = (t: DutyType) => roster.assignments.filter((a) => a.duty_type === t);
  const label = new Map(roster.blocks.map((b) => [b.block_no, b.label]));
  return (
    <div className="space-y-3 text-sm">
      {(["DCS", "SQUAD", "RELIEVER"] as DutyType[]).map((t) => (
        <p key={t}><b>{DUTY_LABEL[t]}:</b> {by(t).length === 0 ? <span className="text-danger">none</span> : by(t).map((a) => `${a.name}${a.scope ? ` (${a.scope})` : ""}`).join(", ")}</p>
      ))}
      <div className="max-h-72 overflow-auto rounded-md border border-line">
        <div className="overflow-x-auto"><table className="w-full"><thead className="table-head sticky top-0"><tr><th>Block</th><th>Room</th><th>Supervisor</th></tr></thead>
          <tbody className="table-body">{by("SUPERVISOR").map((a) => (
            <tr key={a.block_id}><td>{a.block_no}</td><td>{label.get(a.block_no ?? -1)}</td><td className="font-semibold">{a.name}</td></tr>))}</tbody></table></div>
      </div>
    </div>
  );
}

function MasterRoster({ planId }: { planId: number }) {
  const [m, setM] = useState<Matrix | null>(null);
  const [q, setQ] = useState("");
  const [err, setErr] = useState(false);
  useEffect(() => {
    const p = new URLSearchParams({ size: "500" }); if (q) p.set("q", q);
    api<Matrix>(`/duty/plans/${planId}/matrix?${p}`).then((x) => { setM(x); setErr(false); }).catch(() => setErr(true));
  }, [planId, q]);
  return (
    <section className="overflow-hidden rounded-card border border-line bg-surface" aria-label="Master allocation roster">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-6 py-4">
        <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Master allocation roster</h2>
        <div className="flex flex-wrap items-center gap-4">
          <ul className="flex flex-wrap gap-4 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            {(Object.keys(CHIP) as DutyType[]).map((t) => <li key={t} className="flex items-center gap-1.5"><span className={cx("h-3 w-3 rounded-sm", CHIP[t].cls)} />{DUTY_LABEL[t]}</li>)}
          </ul>
          <input aria-label="Find faculty" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find faculty…" className="w-40 rounded-md border border-line px-2 py-1.5 text-xs focus:border-brand focus:outline-none" />
        </div>
      </div>
      {err ? <p className="p-6 text-sm text-ink-muted">The roster grid could not be loaded.</p> : !m ? <Spinner /> : (
        <div className="max-h-[32rem] overflow-auto">
          <div className="overflow-x-auto"><table className="w-full border-collapse">
            <thead className="sticky top-0 z-10"><tr className="table-head">
              <th className="sticky left-0 z-10 min-w-[180px] border-r border-line">Faculty name</th>
              {m.sessions.map((s) => <th key={s.key} className="min-w-[132px] border-r border-line !text-center">{s.date.slice(5)} {sessionLabel(s.session, true)}</th>)}
              <th className="!text-center">Total</th></tr></thead>
            <tbody>
              {m.items.map((r) => (
                <tr key={r.faculty_id} className="border-t border-line">
                  <td className="sticky left-0 border-r border-line bg-surface px-4 py-2.5 text-[13px] font-semibold text-ink">{r.name}<span className="block text-[11px] font-normal text-ink-muted">{r.department ?? ""}</span></td>
                  {m.sessions.map((s) => (
                    <td key={s.key} className="border-r border-line px-2 py-2 text-center">
                      {(r.cells[s.key] ?? []).length === 0 ? <span className="text-ink-muted/40">–</span> : r.cells[s.key].map((c, i) => (
                        <span key={i} title={c.where ?? ""} className={cx("block rounded px-2 py-2 text-[11px] font-semibold", CHIP[c.duty_type].cls)}>
                          {CHIP[c.duty_type].short}{c.block_no !== null ? ` (B${c.block_no})` : ""}
                          {c.where && <span className="block text-[9px] font-normal opacity-80">{c.where}</span>}
                        </span>
                      ))}
                    </td>
                  ))}
                  <td className="px-3 text-center text-sm font-bold">{r.total}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </div>
      )}
    </section>
  );
}

/** Admin step 7 of 7: setup rules, faculty and leave, generate -> fairness + roster grid -> publish, squads, reports. */
export function DutyPage() {
  const nav = useNavigate();
  const { year } = useCycle();
  const [tab, setTab] = useState<Tab>("setup");
  const [plan, setPlan] = useState<DutyPlan | null>(null);
  const [current, setCurrent] = useState<DutyPlan | null>(null);
  const [sel, setSel] = useState<SessionStatus | null>(null);
  const [roster, setRoster] = useState<Roster | null>(null);
  const [load, setLoad] = useState<FacultyLoad[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [openSwaps, setOpenSwaps] = useState<number | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const shown = plan ?? current;
  useEffect(() => {
    api<{ counts: Record<string, number> }>("/admin/exchanges?size=1").then((d) => setOpenSwaps((d.counts?.PENDING_PEER ?? 0) + (d.counts?.PEER_APPROVED ?? 0))).catch(() => setOpenSwaps(null));
  }, [notice]); // the plan on screen: a freshly generated one, else the published one

  const loadCurrent = useCallback(async () => {
    try { const c = await api<DutyPlan>(`/duty/plans/current?academic_year=${encodeURIComponent(year)}`); setCurrent(c); setTab((t) => (t === "setup" ? "allocation" : t)); } catch { setCurrent(null); }
  }, [year]);
  useEffect(() => { void loadCurrent(); }, [loadCurrent]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    if (plan && !FINISHED.has(plan.status)) timer.current = window.setTimeout(() => api<DutyPlan>(`/duty/plans/${plan.id}`).then(setPlan).catch((e) => setError(errorText(e))), 1500);
    return () => window.clearTimeout(timer.current);
  }, [plan]);

  useEffect(() => {
    if (!shown || !sel) { setRoster(null); return; }
    api<Roster>(`/duty/plans/${shown.id}/sessions/${sel.date}/${sel.session}`).then(setRoster).catch((e) => setError(errorText(e)));
  }, [shown?.id, sel]);

  async function generate() {
    setBusy(true); setError(null); setNotice(null); setSel(null); setLoad(null); setTab("allocation");
    try { setPlan(await api<DutyPlan>("/duty/plans", { method: "POST", json: { academic_year: year } })); }
    catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  async function act(kind: "publish" | "clear") {
    if (!shown) return;
    setBusy(true); setError(null);
    try {
      const r = await api<{ duties?: number; duties_removed?: number }>(`/duty/plans/${shown.id}/${kind}`, { method: "POST" });
      setNotice(kind === "publish" ? `Roster published: ${r.duties} duties.` : `Roster cleared: ${r.duties_removed} duties removed. You can re-seat now.`);
      setPlan(await api<DutyPlan>(`/duty/plans/${shown.id}`)); await loadCurrent();
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  async function showLoad() {
    if (!shown) return;
    try { setLoad((await api<{ items: FacultyLoad[] }>(`/duty/plans/${shown.id}/faculty?size=500`)).items); } catch (e) { setError(errorText(e)); }
  }
  const dl = (path: string, name: string) => download(path, name).catch((e) => setError(errorText(e)));

  const sum = shown?.summary;
  const blocking = sum ? (sum.validation.errors || sum.sessions.filter((x) => !x.ok).length) : 0;
  const warnings = sum?.validation.violations.filter((v) => v.severity === "warning") ?? [];
  const unmet = sum ? sum.sessions.reduce((n, s) => n + Object.values(s.unfilled ?? {}).reduce((a, b) => a + (b ?? 0), 0), 0) : 0;
  const y = encodeURIComponent(year);

  return (
    <>
      <PageHeader title="Duty allocation & management" step={7} state={<Badge tone="dark">Final system step</Badge>}>
        <Button variant="outline" onClick={() => nav("/admin/seating")}>Back</Button>
        <Button onClick={generate} disabled={busy}>Generate allocation</Button>
      </PageHeader>
      {current?.stale && (
        <p role="alert" className="rounded-md border-l-4 border-warn bg-warn/10 px-4 py-3 text-sm text-warn">
          The published roster is out of date: {current.stale_reason}. Generate and publish a new allocation.
        </p>
      )}
      <Tabs label="Duty steps" value={tab} onChange={setTab} tabs={[
        { id: "setup", label: "1. Setup rules" }, { id: "faculty", label: "2. Faculty & leave" }, { id: "allocation", label: "3. Allocation roster" },
        { id: "squads", label: "4. Squads" }, { id: "reports", label: "5. Final reports" }]} />
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      {plan?.status === "FAILED" && <ErrorBox message={plan.error ?? "The allocation failed"} />}

      {tab === "setup" && <DutySettings />}
      {tab === "faculty" && <LeavePanel />}

      {tab === "allocation" && (!shown || !sum ? (
        plan && !FINISHED.has(plan.status) ? <Spinner label="Allocating…" /> : plan?.status === "FAILED" ? null :
          <EmptyState>No allocation for {year} yet. Check the setup and leave, then generate an allocation.</EmptyState>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Avg. duties" value={sum.fairness.mean} unit="/ person" />
            <StatCard label="Min / max load" value={`${sum.fairness.min} / ${sum.fairness.max}`} />
            <StatCard label="Unmet requirements" value={unmet} tone={unmet ? "danger" : "ok"} />
            <StatCard label="Open swap requests" value={openSwaps ?? "–"} unit={openSwaps ? "active" : undefined} tone={openSwaps ? "danger" : undefined} />
          </div>
          <MasterRoster planId={shown.id} />
          <section className="rounded-card border border-line bg-surface p-6">
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <h2 className="mr-2 text-xs font-bold uppercase tracking-[0.18em]">Allocation #{shown.id}</h2>
              <Badge tone={shown.status === "PUBLISHED" ? "ok" : "info"}>{shown.status}</Badge>
              {sum.ok ? <Badge tone="ok">ready to publish</Badge> : <Badge tone="danger">{blocking} blocking problem(s)</Badge>}
              {warnings.length > 0 && <Badge tone="warn">{warnings.length} warning(s)</Badge>}
            </div>
            <dl className="mb-4 grid grid-cols-2 gap-4 rounded-md bg-surface-alt p-4 text-sm sm:grid-cols-4" aria-label="Fairness summary">
              <div><dt className="label">Faculty / duties</dt><dd className="mt-1 font-semibold">{sum.fairness.people} / {sum.fairness.total_duties}</dd></div>
              <div><dt className="label">Per person (min / mean / max)</dt><dd className="mt-1 font-semibold">{sum.fairness.min} / {sum.fairness.mean} / {sum.fairness.max}</dd></div>
              <div><dt className="label">Seniors vs juniors (avg)</dt><dd className="mt-1 font-semibold">{sum.fairness.senior_third_mean} vs {sum.fairness.junior_third_mean}</dd></div>
              <div><dt className="label">Mode · soft cap</dt><dd className="mt-1 font-semibold">{sum.fairness.mode === "balanced" ? "balanced" : "seniority first"} · {sum.fairness.cap}</dd></div>
            </dl>
            {sum.fairness.without_duty.length > 0 && <p className="mb-3 text-sm text-ink-muted">Without any duty: {sum.fairness.without_duty.slice(0, 8).join(", ")}{sum.fairness.without_duty.length > 8 ? ` and ${sum.fairness.without_duty.length - 8} more` : ""}.</p>}
            <div className="overflow-x-auto rounded-md border border-line">
              <table className="w-full min-w-[760px]">
                <thead className="table-head"><tr><th>Date</th><th>Session</th><th>Blocks</th><th>Filled / required</th><th>Available</th><th>Result</th><th /></tr></thead>
                <tbody className="table-body">{sum.sessions.map((s) => (
                  <tr key={`${s.date}|${s.shift}`} data-testid={`duty-${s.date}-${s.session}`} className={`align-top ${s.ok ? "" : "bg-danger/10"}`}>
                    <td className="font-semibold">{s.date}</td><td>{sessionLabel(s.session, true)}</td><td>{s.blocks}</td><td>{reqText(s)}</td>
                    <td>{s.people_available}{s.people_on_leave ? ` (${s.people_on_leave} on leave)` : ""}</td>
                    <td className="max-w-xs">{s.ok ? <Badge tone="ok">complete</Badge> : <><Badge tone="danger">incomplete</Badge><p role="alert" className="mt-1 text-xs text-danger">{s.explanation}</p></>}</td>
                    <td className="text-right"><Button variant="secondary" size="sm" onClick={() => setSel(s)}>Roster</Button></td>
                  </tr>))}</tbody>
              </table>
            </div>
            {warnings.length > 0 && <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-warn">{warnings.map((w, i) => <li key={i}>{w.message}</li>)}</ul>}
            <div className="mt-5 flex flex-wrap gap-2">
              {plan?.status === "READY" && <Button onClick={() => act("publish")} disabled={busy || !sum.ok}>Publish roster</Button>}
              {shown.status === "PUBLISHED" && <Button variant="danger" onClick={() => act("clear")} disabled={busy}>Clear published roster</Button>}
              <Button variant="secondary" onClick={showLoad}>Show workload per faculty</Button>
            </div>
            {plan?.status === "READY" && !sum.ok && <p className="mt-2 text-sm text-danger">Fix the incomplete sessions (add faculty, adjust leave, or change settings), then generate again.</p>}
          </section>
          {sel && (
            <section className="rounded-card border border-line bg-surface p-6"><h2 className="mb-4 text-xs font-bold uppercase tracking-[0.18em]">Roster · {sel.date} {sessionLabel(sel.session, true)}</h2>{roster ? <RosterView roster={roster} /> : <Spinner />}</section>
          )}
          {load && (
            <section className="rounded-card border border-line bg-surface p-6">
              <h2 className="mb-4 text-xs font-bold uppercase tracking-[0.18em]">Workload per faculty (most senior first)</h2>
              {load.length === 0 ? <EmptyState>No faculty.</EmptyState> : (
                <div className="max-h-96 overflow-auto rounded-md border border-line">
                  <div className="overflow-x-auto"><table className="w-full min-w-[640px]"><thead className="table-head sticky top-0"><tr><th>Name</th><th>Years</th><th>Total</th><th>DCS</th><th>Squad</th><th>Reliever</th><th>Supervisor</th></tr></thead>
                    <tbody className="table-body">{load.map((f) => <tr key={f.faculty_id}><td>{f.name}{f.is_dean ? " (Dean)" : f.is_hod ? " (HOD)" : ""}{f.is_phd ? " · PhD" : ""}</td><td>{f.years}</td><td className="font-semibold">{f.total}</td><td>{f.DCS}</td><td>{f.SQUAD}</td><td>{f.RELIEVER}</td><td>{f.SUPERVISOR}</td></tr>)}</tbody></table></div>
                </div>)}
            </section>
          )}
        </div>
      ))}

      {tab === "squads" && (!sum ? <EmptyState>Generate an allocation first.</EmptyState> : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[260px_1fr]">
          <ul className="space-y-1 rounded-card border border-line bg-surface p-3" aria-label="Sessions">
            {sum.sessions.map((s) => (
              <li key={`${s.date}|${s.shift}`}><button onClick={() => setSel(s)} className={cx("w-full rounded-md px-3 py-2 text-left text-sm", sel && sel.date === s.date && sel.shift === s.shift ? "bg-brand-light font-semibold text-brand-dark" : "hover:bg-surface-alt")}>
                {s.date} · {sessionLabel(s.session, true)} <span className="text-xs text-ink-muted">({s.blocks} blocks)</span></button></li>
            ))}
          </ul>
          <section className="rounded-card border border-line bg-surface p-6">
            <h2 className="mb-2 text-xs font-bold uppercase tracking-[0.18em]">Squad, DCS and relievers</h2>
            <p className="mb-4 text-xs text-ink-muted">One squad per session (senior or PhD faculty), DCS only Deans/HODs, one reliever per group of blocks.</p>
            {!sel ? <p className="text-sm text-ink-muted">Choose a session.</p> : roster ? <RosterView roster={roster} /> : <Spinner />}
          </section>
        </div>
      ))}

      {tab === "reports" && (
        <section className="rounded-card border border-line bg-surface p-6">
          <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Final duty reports</h2>
          {current?.status !== "PUBLISHED" ? <p className="mt-3 text-sm text-ink-muted">Publish a roster to download it.</p> : (
            <div className="mt-4 flex flex-wrap gap-3">
              <Button variant="dark" onClick={() => dl(`/reports/duty-roster.pdf?academic_year=${y}`, `duty-roster-${year}.pdf`)}><DownloadIcon />Duty roster (PDF)</Button>
              <Button variant="secondary" onClick={() => dl(`/reports/duty-roster.csv?academic_year=${y}`, `duty-roster-${year}.csv`)}><DownloadIcon />Duty roster (CSV)</Button>
              <Button variant="secondary" onClick={() => dl(`/reports/faculty-workload.csv?academic_year=${y}`, `faculty-workload-${year}.csv`)}><DownloadIcon />Faculty workload (CSV)</Button>
              <Button variant="ghost" onClick={() => nav("/admin/reports")}>All reports</Button>
            </div>
          )}
        </section>
      )}
      {plan && !FINISHED.has(plan.status) && <JobModal title="Allocating duties" text="Assigning DCS, the squad, relievers and one supervisor per block, seniors first…" progress={plan.progress} />}
    </>
  );
}
