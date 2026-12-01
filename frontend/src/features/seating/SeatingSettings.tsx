import { useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { Button, Card, ErrorBox } from "../../components/ui";

type Rules = Record<string, { value: string }>;
const K = {
  minimize: "seating.minimize_same_branch",
  weight: "seating.branch_penalty_weight",
  lastResort: "seating.allow_same_course_adjacency_last_resort",
};

/** Admin tuning of the seating rules. Fails quietly (renders nothing) when the settings cannot be loaded. */
export function SeatingSettings() {
  const [rules, setRules] = useState<Rules | null>(null);
  const [minimize, setMinimize] = useState(true);
  const [weight, setWeight] = useState("1");
  const [lastResort, setLastResort] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Rules>("/admin/rules").then((r) => {
      if (!r[K.minimize]) return;
      setRules(r);
      setMinimize(r[K.minimize].value === "true");
      setWeight(r[K.weight]?.value ?? "1");
      setLastResort(r[K.lastResort]?.value === "true");
    }).catch(() => undefined);
  }, []);
  if (!rules) return null;

  async function save() {
    setMsg(null); setError(null);
    const w = Number(weight);
    if (!Number.isFinite(w) || w < 0 || w > 100) { setError("Penalty weight must be a number from 0 to 100"); return; }
    try {
      await api(`/admin/rules/${K.minimize}`, { method: "PUT", json: { value: String(minimize) } });
      await api(`/admin/rules/${K.weight}`, { method: "PUT", json: { value: String(w) } });
      await api(`/admin/rules/${K.lastResort}`, { method: "PUT", json: { value: String(lastResort) } });
      setMsg("Saved. Generate a new plan for the settings to take effect.");
    } catch (e) { setError(errorText(e)); }
  }
  return (
    <Card title="Seating settings">
      <div className="space-y-3 text-sm">
        <p className="rounded-lg bg-surface-alt p-3 text-ink-muted">
          Always enforced: no two adjacent students (left/right, front/back) share a course. Same-branch neighbours are a soft
          preference: they are minimised and listed in the report, never forbidden.
        </p>
        <label className="flex items-center gap-2"><input type="checkbox" checked={minimize} onChange={(e) => setMinimize(e.target.checked)} /> Minimise same-branch neighbours</label>
        <label className="flex items-center gap-2">Penalty weight
          <input aria-label="Penalty weight" type="number" min={0} max={100} step={0.5} className="w-24 rounded border border-line bg-surface px-2 py-1" value={weight} disabled={!minimize} onChange={(e) => setWeight(e.target.value)} />
          <span className="text-ink-muted">0 = ignore, higher = avoid same-branch pairings harder</span>
        </label>
        <label className="flex items-start gap-2"><input type="checkbox" checked={lastResort} onChange={(e) => setLastResort(e.target.checked)} />
          <span>Allow same-course adjacency as a last resort (default off). Used only when a session does not fit otherwise; every pair is flagged in the report and written to the audit log.</span></label>
        {lastResort && <p role="note" className="rounded-lg border border-warn/40 bg-warn/10 p-2 text-warn">Warning: students of the same course may sit next to each other in sessions that would otherwise not fit.</p>}
        <Button onClick={save}>Save settings</Button>
        {msg && <p role="status" className="text-ok">{msg}</p>}
        {error && <ErrorBox message={error} />}
      </div>
    </Card>
  );
}
