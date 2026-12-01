import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { AlertIcon, ArrowIcon, Badge, Button, CheckIcon, DatabaseIcon, ErrorBox, LockIcon, Notice, PlusIcon, Spinner, StatusBadge, cx } from "../../components/ui";
import type { Dashboard as D, DeptStatus, WorkflowStep } from "./types";

const fmtDate = (iso: string | null) => (iso ? iso.slice(0, 10) : "–");

function StepDot({ s, n }: { s: WorkflowStep; n: number }) {
  const cls = { DONE: "border-ok/40 bg-ok/10 text-ok", IN_PROGRESS: "border-brand bg-brand text-white pulse-ring", NOT_STARTED: "border-line bg-surface text-ink-muted", BLOCKED: "border-brand bg-surface text-brand" }[s.status];
  return <span className={cx("z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 text-xs font-bold", cls)}>{s.status === "DONE" ? <CheckIcon /> : s.status === "BLOCKED" ? <LockIcon /> : n}</span>;
}

function Workflow({ steps }: { steps: WorkflowStep[] }) {
  return (
    <section className="rounded-card border border-line bg-surface p-6" aria-label="Workflow progress">
      <h2 className="label border-b border-line pb-4 tracking-[0.2em]">Workflow progress</h2>
      <ol className="stagger relative mt-6 space-y-7 before:absolute before:bottom-3 before:left-[13px] before:top-3 before:w-0.5 before:bg-line">
        {steps.map((s, i) => (
          <li key={s.key} className="relative flex gap-4">
            <StepDot s={s} n={i + 1} />
            <div className="min-w-0 flex-1">
              <div className="flex items-start justify-between gap-2">
                <p className={cx("text-sm font-bold uppercase tracking-wide", s.status === "BLOCKED" ? "text-brand" : s.status === "NOT_STARTED" ? "text-ink-muted" : "text-ink")}>{s.title}</p>
                <StatusBadge status={s.status} />
              </div>
              <p className={cx("mt-1 text-xs", s.status === "BLOCKED" ? "text-brand" : "text-ink-muted")}>{s.detail}</p>
              {s.status !== "BLOCKED" && s.status !== "NOT_STARTED" && (
                <Link to={s.link} className="link mt-2 inline-block underline">{s.status === "DONE" ? "View details" : "Open now"}</Link>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Departments({ rows, onRemind, reminded }: { rows: DeptStatus[]; onRemind: (d: string) => void; reminded: Set<string> }) {
  return (
    <section className="overflow-hidden rounded-card border border-line bg-surface">
      <h2 className="border-b border-line bg-surface-alt/60 px-6 py-4 text-xs font-bold uppercase tracking-[0.18em] text-ink">Department upload status</h2>
      {/* Phone: one card per department (no sideways scrolling). sm and up: the full table. */}
      <ul className="divide-y divide-line sm:hidden">
        {rows.map((d) => (
          <li key={d.department} data-testid={`dept-card-${d.department}`} className="flex flex-col gap-2 px-4 py-3.5">
            <div className="flex items-center justify-between gap-3">
              <p className="font-bold text-ink">{d.department}</p>
              {d.status === "COMPLETE" ? <Badge tone="ok">Uploaded</Badge> : d.status === "PARTIAL" ? <Badge tone="info">Partial</Badge> : <Badge tone="muted">Pending</Badge>}
            </div>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-[13px]">
              <dt className="text-ink-muted">HOD</dt><dd className="text-right text-charcoal">{d.hod ?? "–"}</dd>
              <dt className="text-ink-muted">Students</dt><dd className="text-right text-charcoal">{d.students_registered} / {d.students}</dd>
              <dt className="text-ink-muted">Last upload</dt><dd className="text-right font-mono text-xs text-ink-muted">{fmtDate(d.last_saved_at)}</dd>
            </dl>
            <div className="flex justify-end">
              {d.status === "COMPLETE" ? <span className="text-ink-muted/50 text-[11px] font-semibold uppercase tracking-wider">Remind</span>
                : <button onClick={() => onRemind(d.department)} disabled={reminded.has(d.department)} className="link min-h-[44px] disabled:text-ink-muted disabled:no-underline">{reminded.has(d.department) ? "Reminded" : "Remind"}</button>}
            </div>
          </li>
        ))}
      </ul>
      <div className="hidden overflow-x-auto sm:block">
        <table className="w-full min-w-[560px]">
          <thead className="table-head"><tr><th>Department</th><th>HOD</th><th>Status</th><th>Students</th><th>Last upload</th><th className="!text-right">Action</th></tr></thead>
          <tbody className="table-body">
            {rows.map((d) => {
              return (
                <tr key={d.department} data-testid={`dept-${d.department}`}>
                  <td className="font-bold text-ink">{d.department}</td>
                  <td>{d.hod ?? <span className="text-ink-muted">–</span>}</td>
                  <td>{d.status === "COMPLETE" ? <Badge tone="ok">Uploaded</Badge> : d.status === "PARTIAL" ? <Badge tone="info">Partial</Badge> : <Badge tone="muted">Pending</Badge>}</td>
                  <td>{d.students_registered} / {d.students}</td>
                  <td className="font-mono text-xs text-ink-muted">{fmtDate(d.last_saved_at)}</td>
                  <td className="text-right">
                    {d.status === "COMPLETE" ? <span className="text-ink-muted/50 text-[11px] font-semibold uppercase tracking-wider">Remind</span>
                      : <button onClick={() => onRemind(d.department)} disabled={reminded.has(d.department)} className="link disabled:text-ink-muted disabled:no-underline">{reminded.has(d.department) ? "Reminded" : "Remind"}</button>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Shown when the selected cycle is CLOSED or ARCHIVED. */
function ClosedCycleDashboard({ year, status, closedAt }: { year: string; status: string; closedAt: string | null }) {
  const nav = useNavigate();
  const isArchived = status === "ARCHIVED";
  const closedDate = closedAt ? closedAt.slice(0, 10) : null;

  return (
    <div className="space-y-6">
      {/* Status banner */}
      <section className={cx(
        "relative overflow-hidden rounded-card border px-6 py-7 sm:px-8",
        isArchived ? "border-line bg-surface-alt" : "border-warn/30 bg-warn/5"
      )}>
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div className="max-w-xl">
            <div className="flex items-center gap-3">
              <Badge tone={isArchived ? "muted" : "warn"}>{status}</Badge>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.2em] text-ink-muted">{year} exam cycle</p>
            </div>
            <h1 className="mt-3 text-2xl font-semibold text-ink">
              This cycle has been {status.toLowerCase()}
            </h1>
            <p className="mt-2 text-sm text-ink-muted">
              {isArchived
                ? "This cycle is archived and read-only. All data is preserved for reference."
                : `This cycle was closed${closedDate ? ` on ${closedDate}` : ""}. No further changes can be made.`}
            </p>
          </div>
          <div className={cx(
            "flex h-16 w-16 shrink-0 items-center justify-center rounded-full text-3xl",
            isArchived ? "bg-surface text-ink-muted" : "bg-warn/10 text-warn"
          )}>
            {isArchived ? "📦" : "🔒"}
          </div>
        </div>
      </section>

      {/* Create new cycle CTA */}
      <section className="flex flex-col items-center rounded-card border-2 border-dashed border-brand/30 bg-brand-light/30 px-6 py-14 text-center">
        <span className="flex h-16 w-16 items-center justify-center rounded-full bg-white shadow-card text-brand">
          <PlusIcon />
        </span>
        <h2 className="mt-5 text-xl font-semibold text-ink">Start a new exam cycle</h2>
        <p className="mt-2 max-w-sm text-sm text-ink-muted">
          Create a new cycle for the upcoming semester to begin the registration and scheduling workflow.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <Button size="lg" onClick={() => nav("/admin/cycles")}>
            <PlusIcon /> Create new cycle
          </Button>
          <Button variant="outline" size="lg" onClick={() => nav("/admin/reports")}>
            View {year} reports
          </Button>
        </div>
      </section>

      {/* Read-only summary cards */}
      <section className="rounded-card border border-line bg-surface p-6">
        <h2 className="label border-b border-line pb-4 tracking-[0.2em]">{year} cycle — read-only summary</h2>
        <div className="mt-5 grid gap-4 sm:grid-cols-3">
          {[
            { label: "Registration", icon: "📋", desc: "Course registrations are preserved" },
            { label: "Timetable", icon: "📅", desc: "Published timetable is archived" },
            { label: "Reports", icon: "📊", desc: "All reports available for download" },
          ].map((item) => (
            <div key={item.label} className="flex items-start gap-3 rounded-lg border border-line p-4 opacity-60">
              <span className="text-2xl">{item.icon}</span>
              <div>
                <p className="text-sm font-semibold text-ink-muted">{item.label}</p>
                <p className="mt-0.5 text-xs text-ink-muted">{item.desc}</p>
              </div>
            </div>
          ))}
        </div>
        <p className="mt-5 text-center text-xs text-ink-muted">
          To view data from this cycle, use the{" "}
          <button onClick={() => nav("/admin/reports")} className="link">Reports</button> page.
        </p>
      </section>
    </div>
  );
}

function EmptyDashboard({ year }: { year: string }) {
  const nav = useNavigate();
  return (
    <div className="space-y-6">
      <section className="flex flex-col items-center rounded-card border border-dashed border-line bg-surface px-6 py-16 text-center">
        <span className="flex h-16 w-16 items-center justify-center rounded-full bg-surface-alt text-ink-muted"><PlusIcon /></span>
        <h1 className="mt-6 text-2xl font-semibold">No active workflow</h1>
        <p className="mt-2 max-w-sm text-sm text-ink-muted">Start by registering department data for the {year} cycle.</p>
        <Button className="mt-6" onClick={() => nav("/admin/registration")}>Start new registration</Button>
      </section>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_2fr]" aria-hidden>
        <div className="rounded-card border border-line bg-surface p-6">
          <p className="label">Workflow progress</p>
          {[48, 32, 60].map((w) => <div key={w} className="mt-5 flex items-center gap-3"><span className="h-6 w-6 rounded-full border-2 border-line" /><span className="h-2 rounded bg-line" style={{ width: `${w}%` }} /></div>)}
        </div>
        <div className="flex flex-col items-center justify-center rounded-card border border-line bg-surface p-10 text-center">
          <span className="text-ink-muted"><DatabaseIcon /></span>
          <p className="mt-3 text-sm font-semibold text-ink-muted">Awaiting data uploads</p>
          <p className="label mt-1">Status of department uploads will appear here</p>
        </div>
      </div>
    </div>
  );
}

/** Shown when there are no cycles at all. */
function NoCycleDashboard() {
  const nav = useNavigate();
  return (
    <div className="space-y-6">
      <section className="flex flex-col items-center rounded-card border-2 border-dashed border-brand/30 bg-brand-light/30 px-6 py-20 text-center">
        <span className="flex h-16 w-16 items-center justify-center rounded-full bg-white shadow-card text-brand">
          <PlusIcon />
        </span>
        <h1 className="mt-6 text-2xl font-semibold text-ink">No exam cycle yet</h1>
        <p className="mt-2 max-w-sm text-sm text-ink-muted">
          Create an exam cycle to get started. Everything else — registration, timetable, seating, and duty — follows from here.
        </p>
        <Button size="lg" className="mt-8" onClick={() => nav("/admin/cycles")}>
          <PlusIcon /> Create a cycle
        </Button>
      </section>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_2fr]" aria-hidden>
        <div className="rounded-card border border-line bg-surface p-6">
          <p className="label">Workflow progress</p>
          {[48, 32, 60].map((w) => (
            <div key={w} className="mt-5 flex items-center gap-3">
              <span className="h-6 w-6 rounded-full border-2 border-line" />
              <span className="h-2 rounded bg-line" style={{ width: `${w}%` }} />
            </div>
          ))}
        </div>
        <div className="flex flex-col items-center justify-center rounded-card border border-line bg-surface p-10 text-center">
          <span className="text-ink-muted"><DatabaseIcon /></span>
          <p className="mt-3 text-sm font-semibold text-ink-muted">Awaiting data uploads</p>
          <p className="label mt-1">Status of department uploads will appear here</p>
        </div>
      </div>
    </div>
  );
}

/** Admin home: next required action, workflow progress, department uploads, open warnings. */
export function Dashboard() {
  const { year, cycles, currentCycle } = useCycle();
  const isCycleOpen = !currentCycle || currentCycle.status === "OPEN";

  const [d, setD] = useState<D | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reminded, setReminded] = useState<Set<string>>(new Set());
  const nav = useNavigate();

  const load = useCallback(() => {
    setError(null);
    const cycleParam = currentCycle ? `&cycle_id=${currentCycle.id}` : "";
    api<D>(`/admin/dashboard?academic_year=${encodeURIComponent(year)}${cycleParam}`).then(setD).catch((e) => setError(errorText(e)));
  }, [year, currentCycle]);
  useEffect(() => { setD(null); load(); }, [load]);

  async function remind(dept: string) {
    setError(null); setNotice(null);
    try {
      const r = await api<{ hods: string[]; queued: number }>("/admin/registration/remind", { method: "POST", json: { academic_year: year, department: dept } });
      setReminded((s) => new Set(s).add(dept));
      setNotice(r.queued ? `Reminder queued for ${r.hods.join(", ")} (${dept}).` : `${dept} was already reminded today.`);
    } catch (e) { setError(errorText(e)); }
  }

  if (error && !d) return <ErrorBox message={error} />;
  if (!d) return <Spinner label="Loading the dashboard…" />;

  // No cycles exist at all — prompt to create the first one
  if (cycles.length === 0) return <NoCycleDashboard />;

  // If cycle is CLOSED or ARCHIVED, show a clean "Create New Cycle" screen
  if (!isCycleOpen) {
    return <ClosedCycleDashboard year={year} status={currentCycle!.status} closedAt={currentCycle!.closed_at} />;
  }

  if (!d.active) return <EmptyDashboard year={year} />;
  return (
    <div className="space-y-6">
      {d.next_action ? (
        <section className="rise relative overflow-hidden rounded-card border border-brand/25 bg-brand-light px-6 py-7 sm:px-8">
          <span aria-hidden className="pointer-events-none absolute -right-16 -top-24 h-72 w-72 rounded-full bg-white/50" />
          <div className="relative flex flex-wrap items-center justify-between gap-6">
            <div className="max-w-xl">
              <p className="text-[10.5px] font-bold uppercase tracking-[0.2em] text-brand">Next required action</p>
              <h1 className="mt-2 text-2xl font-semibold">{d.next_action.title}</h1>
              <p className="mt-2 text-sm text-charcoal">{d.next_action.text}</p>
            </div>
            <Button size="lg" onClick={() => nav(d.next_action!.link)}>{d.next_action.cta}<ArrowIcon /></Button>
          </div>
        </section>
      ) : (
        <Notice>Every step for {year} is complete. Final outputs are ready on the Reports screen.</Notice>
      )}
      {error && <ErrorBox message={error} />}
      {notice && <Notice tone="info">{notice}</Notice>}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(300px,1fr)_2fr]">
        <Workflow steps={d.steps} />
        <div className="space-y-6">
          <Departments rows={d.departments} onRemind={remind} reminded={reminded} />
          <section aria-label="Open warnings">
            <div className="flex items-center justify-between border-b border-line pb-2">
              <h2 className="text-xs font-bold uppercase tracking-[0.18em] text-ink">Open warnings ({d.warnings.length})</h2>
              <button onClick={load} className="link">Refresh</button>
            </div>
            {d.warnings.length === 0 ? <p className="py-6 text-sm text-ink-muted">No open warnings.</p> : (
              <ul className="stagger mt-4 space-y-3">
                {d.warnings.map((w, i) => (
                  <li key={i} className={cx("flex items-start gap-4 lift rounded-card border border-line border-l-4 bg-surface px-5 py-4", w.severity === "error" ? "border-l-brand" : "border-l-warn")}>
                    <span className={cx("flex h-9 w-9 shrink-0 items-center justify-center rounded-md", w.severity === "error" ? "bg-brand-light text-brand" : "bg-warn/10 text-warn")}><AlertIcon /></span>
                    <div className="min-w-0 flex-1"><p className="text-sm font-semibold text-ink">{w.title}</p>{w.detail && <p className="mt-0.5 text-xs italic text-ink-muted">{w.detail}</p>}</div>
                    <Link to={w.link} className="link shrink-0 border-b border-brand/40 pb-0.5 no-underline">Resolve</Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
