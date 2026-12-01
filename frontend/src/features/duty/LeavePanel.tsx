import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, errorText } from "../../api/client";
import { Button, Card, EmptyState, ErrorBox, Field, inputCls } from "../../components/ui";
import type { FacultyRow, LeaveRow } from "./types";

/** Admin: record approved leave (excluded from duty allocation) and see what it affects. */
export function LeavePanel() {
  const [faculty, setFaculty] = useState<FacultyRow[]>([]);
  const [leaves, setLeaves] = useState<LeaveRow[]>([]);
  const [fid, setFid] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [f, l] = await Promise.all([api<{ items: FacultyRow[] }>("/admin/faculty?size=500"), api<LeaveRow[]>("/admin/leave")]);
      setFaculty(f.items); setLeaves(l);
    } catch (e) { setError(errorText(e)); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function add(e: FormEvent) {
    e.preventDefault(); setMsg(null); setError(null);
    if (end < start) { setError("The last day of leave is before the first day"); return; }
    try {
      const r = await api<{ affected_duties: unknown[] }>("/admin/leave", { method: "POST", json: { faculty_id: Number(fid), start_date: start, end_date: end, reason: reason.trim() || null } });
      setMsg(r.affected_duties.length ? `Leave added. ${r.affected_duties.length} published duty(ies) fall in this period: the roster is now out of date, regenerate it.` : "Leave added.");
      setReason(""); await load();
    } catch (er) { setError(errorText(er)); }
  }
  async function remove(id: number) {
    setMsg(null); setError(null);
    try { await api(`/admin/leave/${id}`, { method: "DELETE" }); await load(); } catch (er) { setError(errorText(er)); }
  }
  return (
    <Card title="Faculty leave">
      <form onSubmit={add} className="mb-4 grid gap-3 sm:grid-cols-4">
        <Field label="Faculty"><select className={inputCls} value={fid} onChange={(e) => setFid(e.target.value)} required>
          <option value="">Select…</option>{faculty.map((f) => <option key={f.id} value={f.id}>{f.name} ({f.years} yrs)</option>)}</select></Field>
        <Field label="From"><input type="date" className={inputCls} value={start} onChange={(e) => setStart(e.target.value)} required /></Field>
        <Field label="To"><input type="date" className={inputCls} value={end} onChange={(e) => setEnd(e.target.value)} required /></Field>
        <Field label="Reason"><input className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} /></Field>
        <div className="sm:col-span-4"><Button type="submit">Add leave</Button></div>
      </form>
      {error && <ErrorBox message={error} />}
      {msg && <p role="status" className="mb-3 rounded-lg bg-ok/10 p-3 text-sm text-ok">{msg}</p>}
      {leaves.length === 0 ? <EmptyState>No leave recorded.</EmptyState> : (
        <ul className="divide-y divide-line text-sm">{leaves.map((l) => (
          <li key={l.id} className="flex items-center justify-between gap-2 py-2">
            <span><b>{l.name}</b> · {l.start_date} to {l.end_date}{l.reason ? ` · ${l.reason}` : ""}</span>
            <Button variant="secondary" className="!min-h-[32px] !px-2" aria-label={`Remove leave of ${l.name} from ${l.start_date}`} onClick={() => remove(l.id)}>Remove</Button>
          </li>))}</ul>
      )}
    </Card>
  );
}
