import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { Badge, Button, EmptyState, ErrorBox, PageHeader } from "../../components/ui";

type CycleEvent = { action: string; label: string; at: string | null; actor: string | null };
type Cycle = {
  id: number;
  academic_year: string;
  term: "ODD" | "EVEN";
  status: "OPEN" | "CLOSED" | "ARCHIVED";
  created_at: string | null;
  closed_at: string | null;
  note: string | null;
  events: CycleEvent[];
};

const TONE: Record<Cycle["status"], "ok" | "warn" | "info"> = { OPEN: "ok", CLOSED: "warn", ARCHIVED: "info" };
const TERM_LABEL: Record<Cycle["term"], string> = { ODD: "Odd term", EVEN: "Even term" };

function when(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString() : "—";
}

/** Admin: every exam cycle of the institution, its status changes, and who made them. */
export function CycleHistoryPage() {
  const { year, refreshCycles, setCycleById } = useCycle();
  const [cycles, setCycles] = useState<Cycle[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [onlyYear, setOnlyYear] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [newYear, setNewYear] = useState(year);
  const [newTerm, setNewTerm] = useState<"ODD" | "EVEN">("ODD");

  const load = useCallback(async () => {
    setError(null);
    try {
      const qs = onlyYear ? `?academic_year=${encodeURIComponent(year)}` : "";
      setCycles(await api<Cycle[]>(`/cycles/history${qs}`));
    } catch (e) {
      setError(errorText(e));
    }
  }, [year, onlyYear]);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(cycle: Cycle, action: "close" | "archive") {
    const verb = action === "close" ? "Close" : "Archive";
    if (!window.confirm(`${verb} the ${TERM_LABEL[cycle.term]} cycle for ${cycle.academic_year}?`)) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api(`/cycles/${cycle.id}/${action}`, { method: "POST" });
      setNotice(`${TERM_LABEL[cycle.term]} ${cycle.academic_year} ${action === "close" ? "closed" : "archived"}.`);
      // Refresh history list AND the global cycle selector — no manual refresh needed
      await load();
      refreshCycles();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function createCycle() {
    if (!newYear.match(/^\d{4}-\d{2}$/)) { setError("Academic year must be in YYYY-YY format, e.g. 2026-27"); return; }
    setBusy(true); setError(null); setNotice(null);
    try {
      const created = await api<{ id: number }>("/cycles", { method: "POST", json: { academic_year: newYear, term: newTerm } });
      setNotice(`Created ${newYear} ${TERM_LABEL[newTerm]} cycle.`);
      setShowCreate(false);
      setOnlyYear(false);
      // Refresh history list, update global selector, and switch to the new cycle
      await load();
      refreshCycles(created.id);
      setCycleById(created.id);
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }

  return (
    <>
      <PageHeader
        title="Exam cycle history"
        sub="Every open, closed and archived cycle, with who changed it and when."
        state={<Badge tone="info">{onlyYear ? year : "All years"}</Badge>}
      >
        <Button variant="secondary" onClick={() => setOnlyYear((v) => !v)}>
          {onlyYear ? "Show all years" : `Show ${year} only`}
        </Button>
        <Button onClick={() => setShowCreate((v) => !v)}>+ New cycle</Button>
      </PageHeader>

      {showCreate && (
        <div className="mb-6 rounded-card border border-line bg-surface p-5 shadow-card">
          <h3 className="mb-3 font-semibold">Create new exam cycle</h3>
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Academic year</label>
              <input
                className="rounded border border-line px-3 py-1.5 text-sm"
                placeholder="e.g. 2026-27"
                value={newYear}
                onChange={(e) => setNewYear(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Term</label>
              <select
                className="rounded border border-line px-3 py-1.5 text-sm"
                value={newTerm}
                onChange={(e) => setNewTerm(e.target.value as "ODD" | "EVEN")}
              >
                <option value="ODD">Odd term (Sem I, III, V, VII)</option>
                <option value="EVEN">Even term (Sem II, IV, VI, VIII)</option>
              </select>
            </div>
            <Button disabled={busy} onClick={() => void createCycle()}>Create</Button>
            <Button variant="secondary" onClick={() => setShowCreate(false)}>Cancel</Button>
          </div>
        </div>
      )}
      {error && <ErrorBox message={error} />}
      {notice && <p className="mb-4 text-sm">{notice}</p>}
      {cycles.length === 0 ? (
        <EmptyState>No exam cycles for this view yet. A cycle is created the first time its term is opened.</EmptyState>
      ) : (
        <div className="space-y-4">
          {cycles.map((c) => (
            <section key={c.id} className="rounded-card border border-line bg-surface p-5 shadow-card">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-semibold">
                    {c.academic_year} · {TERM_LABEL[c.term]}
                  </h3>
                  <p className="text-xs text-ink-muted">
                    Opened {when(c.created_at)}
                    {c.closed_at ? ` · closed ${when(c.closed_at)}` : ""}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={TONE[c.status]}>{c.status}</Badge>
                  {c.status === "OPEN" && (
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => void act(c, "close")}>
                      Close cycle
                    </Button>
                  )}
                  {c.status === "CLOSED" && (
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => void act(c, "archive")}>
                      Archive
                    </Button>
                  )}
                </div>
              </div>
              {c.events.length ? (
                <ol className="mt-4 space-y-2 border-l border-line pl-4 text-sm">
                  {c.events.map((e, i) => (
                    <li key={`${e.action}-${i}`}>
                      <span className="font-semibold">{e.label}</span> · {when(e.at)} · {e.actor ?? "System"}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="mt-4 text-xs text-ink-muted">No changes recorded.</p>
              )}
            </section>
          ))}
        </div>
      )}
    </>
  );
}
