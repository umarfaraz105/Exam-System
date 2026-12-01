import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { Badge, Button, EmptyState, ErrorBox, Notice, PageHeader, Spinner, StatCard, cx } from "../../components/ui";
import { STATUS_TEXT, STATUS_TONE, type Dash, type Exchange, type ExchangeStatus } from "./types";
import { sessionLabel } from "../../lib/time";

const when = (x: Exchange) => `${x.date ?? "–"} ${sessionLabel(x.session, true)}`;

/** Principal dashboard: requests the peer accepted (one-click approve / reject) and the full exchange history. */
export function ExchangesPage() {
  const [d, setD] = useState<Dash | null>(null);
  const [filter, setFilter] = useState<ExchangeStatus | "">("");
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const load = useCallback(() => {
    api<Dash>(`/admin/exchanges${filter ? `?status=${filter}` : ""}`).then(setD).catch((e) => setError(errorText(e)));
  }, [filter]);
  useEffect(load, [load]);

  async function decide(x: Exchange, approve: boolean) {
    setBusy(x.id); setError(null); setNotice(null);
    try {
      await api(`/admin/exchanges/${x.id}/decision`, { method: "POST", json: { approve, note: notes[x.id]?.trim() || null } });
      setNotice(approve ? `Approved: ${x.duty_label} on ${when(x)} is now ${x.peer.name}'s duty. The roster was updated and both were notified.`
        : `Rejected: the roster is unchanged. ${x.requester.name} and ${x.peer.name} were notified.`);
      load();
    } catch (e) { setError(errorText(e)); load(); } finally { setBusy(null); }
  }

  return (
    <>
      <PageHeader title="Duty exchanges" sub="Final approval by the Principal · HODs and the Exam Section are not in the chain" />
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      {!d ? <Spinner /> : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Awaiting Principal" value={d.counts.PEER_APPROVED} tone={d.counts.PEER_APPROVED ? "danger" : undefined} />
            <StatCard label="Waiting for peer" value={d.counts.PENDING_PEER} />
            <StatCard label="Approved" value={d.counts.APPROVED} tone="ok" />
            <StatCard label="Rejected / withdrawn" value={d.counts.REJECTED} />
          </div>
          {!d.can_decide && <Notice tone="info">You can follow exchanges here; only the Principal can approve or reject them.</Notice>}
          <section className="overflow-hidden rounded-card border border-line bg-surface" aria-label="Awaiting approval">
            <h2 className="border-b border-line px-6 py-4 text-xs font-bold uppercase tracking-[0.18em]">Awaiting approval ({d.pending.length})</h2>
            {d.pending.length === 0 ? <div className="p-6"><EmptyState>No exchange is waiting for a decision.</EmptyState></div> : (
              <ul className="divide-y divide-line">
                {d.pending.map((x) => (
                  <li key={x.id} data-testid={`pending-${x.id}`} className="flex flex-wrap items-center gap-5 px-6 py-5">
                    <div className="min-w-[16rem] flex-1">
                      <p className="text-sm font-semibold text-ink">{x.duty_label}</p>
                      <p className="mt-0.5 text-xs text-ink-muted">{when(x)} · from <b className="text-charcoal">{x.requester.name}</b> to <b className="text-charcoal">{x.peer.name}</b> (accepted)</p>
                      {x.reason && <p className="mt-1 text-xs italic text-ink-muted">Reason: {x.reason}</p>}
                    </div>
                    {d.can_decide && (
                      <div className="flex flex-wrap items-center gap-2">
                        <input aria-label={`Note for request ${x.id}`} placeholder="Note (optional)" value={notes[x.id] ?? ""} onChange={(e) => setNotes((n) => ({ ...n, [x.id]: e.target.value }))}
                          className="w-48 rounded-md border border-line px-3 py-2 text-xs focus:border-brand focus:outline-none" />
                        <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => decide(x, false)}>Reject</Button>
                        <Button size="sm" disabled={busy !== null} onClick={() => decide(x, true)}>Approve</Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="overflow-hidden rounded-card border border-line bg-surface">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-6 py-4">
              <h2 className="text-xs font-bold uppercase tracking-[0.18em]">History</h2>
              <select aria-label="Filter by status" value={filter} onChange={(e) => setFilter(e.target.value as ExchangeStatus | "")} className="rounded-md border border-line px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider">
                <option value="">All statuses</option>{(Object.keys(STATUS_TEXT) as ExchangeStatus[]).map((s) => <option key={s} value={s}>{STATUS_TEXT[s]}</option>)}
              </select>
            </div>
            {d.history.length === 0 ? <div className="p-6"><EmptyState>No exchange requests yet.</EmptyState></div> : (
              <div className="max-h-[28rem] overflow-auto">
                <div className="overflow-x-auto"><table className="w-full min-w-[820px]">
                  <thead className="table-head sticky top-0"><tr><th>#</th><th>Duty</th><th>When</th><th>From → to</th><th>Status</th><th>Decided</th></tr></thead>
                  <tbody className="table-body">{d.history.map((x) => (
                    <tr key={x.id}><td className="text-ink-muted">{x.id}</td><td className="font-medium">{x.duty_label}</td><td>{when(x)}</td>
                      <td>{x.requester.name} → {x.peer.name}</td>
                      <td><Badge tone={STATUS_TONE[x.status]}>{STATUS_TEXT[x.status]}</Badge></td>
                      <td className={cx("text-xs", x.decision_note ? "text-charcoal" : "text-ink-muted")}>{x.decided_at ? `${x.decided_at.slice(0, 10)}${x.decided_by ? ` · ${x.decided_by}` : ""}` : "–"}{x.decision_note ? ` · ${x.decision_note}` : ""}</td></tr>
                  ))}</tbody>
                </table></div>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
