import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { Badge, Button, EmptyState, ErrorBox, Notice, PageHeader, SearchIcon, Spinner, StatCard, cx, type Tone } from "../../components/ui";

type Status = "PENDING" | "SENDING" | "RETRY" | "SENT" | "DEAD" | "CANCELLED";
interface Row {
  id: number; type: string; title: string; text: string; status: Status; created_at: string | null; scheduled_for: string | null; sent_at: string | null;
  user_id: number; user: string; email: string; attempts: number; last_error: string | null; delivered_via: string | null; next_attempt_at: string | null;
}
interface Log { counts: Record<Status, number>; due_now: number; next_scheduled: string | null; providers: string[]; total: number; page: number; size: number; items: Row[] }

const TONE: Record<Status, Tone> = { PENDING: "info", SENDING: "info", RETRY: "warn", SENT: "ok", DEAD: "danger", CANCELLED: "muted" };
const TYPES = ["EXAM_REMINDER", "DUTY_REMINDER", "TIMETABLE_PUBLISHED", "EXAM_RESCHEDULED", "registration.reminder"];
const local = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "–");

/** Admin: delivery log of every notification (the dev inbox when the provider is "mock"). */
export function NotificationsPage() {
  const { year } = useCycle();
  const [log, setLog] = useState<Log | null>(null);
  const [status, setStatus] = useState<Status | "">("");
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    const p = new URLSearchParams({ page: String(page), size: "50" });
    if (status) p.set("status", status);
    if (type) p.set("type", type);
    if (q.trim()) p.set("q", q.trim());
    api<Log>(`/admin/notifications?${p}`).then(setLog).catch((e) => setError(errorText(e)));
  }, [status, type, q, page]);
  useEffect(load, [load]);

  async function act(path: string, body: object | undefined, done: (r: Record<string, number | string>) => string) {
    setBusy(true); setError(null); setNotice(null);
    try { const r = await api<Record<string, number | string>>(path, { method: "POST", ...(body ? { json: body } : {}) }); setNotice(done(r)); load(); }
    catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  const mock = log?.providers.length === 1 && log.providers[0] === "mock";

  return (
    <>
      <PageHeader title="Notifications" sub={mock ? "Dev inbox · mock delivery: nothing leaves the server" : `Delivery log · channels: ${log?.providers.join(", ") ?? "…"}`}>
        <Button variant="secondary" disabled={busy} onClick={() => act("/admin/notifications/reconcile", { academic_year: year }, (r) => `Reminders for ${year}: ${r.created} created, ${r.cancelled} cancelled, ${r.reactivated} reactivated.`)}>Rebuild reminders</Button>
        <Button disabled={busy} onClick={() => act("/admin/notifications/dispatch", undefined, (r) => `Dispatched: ${r.SENT ?? 0} sent, ${r.RETRY ?? 0} to retry, ${r.DEAD ?? 0} dead, ${r.CANCELLED ?? 0} cancelled.`)}>Send due now</Button>
      </PageHeader>
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      {!log ? <Spinner /> : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Due now" value={log.due_now} tone={log.due_now ? "warn" : undefined} />
            <StatCard label="Scheduled" value={log.counts.PENDING} />
            <StatCard label="Sent" value={log.counts.SENT} tone="ok" />
            <StatCard label="Failed (dead letter)" value={log.counts.DEAD} tone={log.counts.DEAD ? "danger" : undefined} />
          </div>
          <p className="text-xs text-ink-muted">Next scheduled: {local(log.next_scheduled)}. The worker sends due messages every minute; "Send due now" does the same immediately (useful when running without a worker).</p>
          <section className="overflow-hidden rounded-card border border-line bg-surface">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-6 py-4">
              <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Messages ({log.total})</h2>
              <div className="flex flex-wrap gap-2">
                <label className="relative"><span className="sr-only">Search recipient</span>
                  <SearchIcon className="pointer-events-none absolute left-2.5 top-2.5 text-ink-muted" />
                  <input value={q} onChange={(e) => { setPage(1); setQ(e.target.value); }} placeholder="Name, email or USN…" className="w-48 rounded-md border border-line py-1.5 pl-8 pr-2 text-xs focus:border-brand focus:outline-none" /></label>
                <select aria-label="Status" value={status} onChange={(e) => { setPage(1); setStatus(e.target.value as Status | ""); }} className="rounded-md border border-line px-2 text-[11px] font-bold uppercase">
                  <option value="">All statuses</option>{(Object.keys(TONE) as Status[]).map((s) => <option key={s} value={s}>{s} ({log.counts[s]})</option>)}</select>
                <select aria-label="Type" value={type} onChange={(e) => { setPage(1); setType(e.target.value); }} className="rounded-md border border-line px-2 text-[11px] font-bold uppercase">
                  <option value="">All types</option>{TYPES.map((t) => <option key={t}>{t}</option>)}</select>
              </div>
            </div>
            {log.items.length === 0 ? <div className="p-6"><EmptyState>No messages match.</EmptyState></div> : (
              <div className="max-h-[34rem] overflow-auto">
                <div className="overflow-x-auto"><table className="w-full min-w-[980px]">
                  <thead className="table-head sticky top-0"><tr><th>To</th><th>Message</th><th>When</th><th>Status</th><th>Channels</th><th /></tr></thead>
                  <tbody className="table-body">{log.items.map((n) => (
                    <tr key={n.id} data-testid={`msg-${n.id}`} className="align-top">
                      <td><p className="font-semibold text-ink">{n.user}</p><p className="text-[11px] text-ink-muted">{n.email}</p></td>
                      <td className="max-w-md"><p className="font-medium text-ink">{n.title}</p>{n.text && <p className="mt-0.5 text-xs text-ink-muted">{n.text}</p>}
                        <p className="mt-1 font-mono text-[10px] text-ink-muted">{n.type}</p></td>
                      <td className="whitespace-nowrap text-xs"><p>{n.sent_at ? `Sent ${local(n.sent_at)}` : n.scheduled_for ? `Due ${local(n.scheduled_for)}` : "Immediately"}</p>
                        {n.next_attempt_at && n.status === "RETRY" && <p className="text-warn">Retry {local(n.next_attempt_at)}</p>}</td>
                      <td><Badge tone={TONE[n.status]}>{n.status}</Badge>{n.attempts > 0 && <p className="mt-1 text-[11px] text-ink-muted">{n.attempts} attempt(s)</p>}
                        {n.last_error && <p className={cx("mt-1 max-w-[14rem] text-[11px]", n.status === "DEAD" ? "text-danger" : "text-ink-muted")}>{n.last_error}</p>}</td>
                      <td className="text-xs">{n.delivered_via ?? "–"}</td>
                      <td className="text-right">{(n.status === "DEAD" || n.status === "RETRY") &&
                        <Button variant="outline" size="sm" disabled={busy} onClick={() => act(`/admin/notifications/${n.id}/retry`, undefined, () => `Message ${n.id} queued again.`)}>Retry</Button>}</td>
                    </tr>))}</tbody>
                </table></div>
              </div>
            )}
            {log.total > log.size && (
              <div className="flex items-center justify-end gap-2 border-t border-line px-6 py-3 text-xs">
                <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                <span>Page {page} of {Math.ceil(log.total / log.size)}</span>
                <Button variant="secondary" size="sm" disabled={page * log.size >= log.total} onClick={() => setPage((p) => p + 1)}>Next</Button>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
