import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { Badge, Button, Disclosure, ErrorBox, HistoryIcon, Modal, Notice, PageHeader, PlusIcon, SlidersIcon, Spinner, Toggle, cx, inputCls } from "../../components/ui";

interface Param { key: string; value: string; description: string }
interface CatalogRule { key: string; description: string; severity: "hard" | "soft"; enabled: boolean; enable_key: string; params: Param[] }
interface Setting { key: string; value: string; default: string; description: string; changed: boolean }
interface Catalog { rules: CatalogRule[]; active: number; settings: Setting[] }
interface Preset { name: string; builtin: boolean; keys: number }
interface Log { id: number; actor_id: number | null; actor_name: string | null; action: string; entity: string; before: Record<string, unknown> | null; after: Record<string, unknown> | null; timestamp: string }

const NAMES: Record<string, string> = {
  one_paper_per_day: "Max papers per student per day",
  min_gap_between_papers: "Minimum gap between a student's papers",
  all_courses_scheduled: "Every registered course is scheduled",
  no_duplicate_course: "A course is scheduled only once",
  known_course: "Only known course codes",
  complete_entries: "Every entry has a date and session",
  slot_capacity: "Students of a session fit in the rooms",
  no_exam_on_holiday: "No exam on a declared holiday",
  no_exam_on_weekdays: "No exam on excluded weekdays",
};
const UNITS: Record<string, string> = { "exam.max_papers_per_day": "papers", "exam.min_gap_days": "free days", "rule.no_exam_on_weekdays.days": "0=Mon … 6=Sun" };

function ParamInput({ p, disabled, onSave }: { p: Param; disabled: boolean; onSave: (key: string, v: string) => void }) {
  const [v, setV] = useState(p.value);
  useEffect(() => setV(p.value), [p.value]);
  const commit = () => { if (v.trim() !== p.value) onSave(p.key, v.trim()); };
  return (
    <span className="flex items-center gap-3">
      <input aria-label={p.description || p.key} value={v} disabled={disabled} onChange={(e) => setV(e.target.value)} onBlur={commit}
        onKeyDown={(e) => { if (e.key === "Enter") commit(); }} className="w-16 rounded-md border border-line px-2 py-1.5 text-center text-sm font-semibold focus:border-brand focus:outline-none disabled:bg-surface-alt" />
      <span className="text-[11px] font-semibold uppercase text-ink-muted">{UNITS[p.key] ?? ""}</span>
    </span>
  );
}

function describe(l: Log): { text: string; old?: string; now?: string } {
  const key = l.entity.replace(/^(rule|preset):/, "");
  if (l.action === "rule.update") {
    const old = String(l.before?.value ?? ""), now = String(l.after?.value ?? "");
    if (key.endsWith(".enabled")) return { text: `${now === "true" ? "enabled" : "disabled"} '${NAMES[key.slice(5, -8)] ?? key}'` };
    return { text: `changed '${key}'`, old, now };
  }
  if (l.action === "rule.preset_save") return { text: `saved preset '${key}'` };
  if (l.action === "rule.preset_load") return { text: `loaded preset '${key}' (${Object.keys((l.after?.changed as object) ?? {}).length} values changed)` };
  return { text: l.action };
}

/** Admin step 3 of 7: scheduling constraints (on/off + parameters), other settings, presets and change history. */
export function RulesPage() {
  const nav = useNavigate();
  const { year } = useCycle();
  const [cat, setCat] = useState<Catalog | null>(null);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [logs, setLogs] = useState<Log[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Catalog>("/admin/rule-catalog").then(setCat).catch((e) => setError(errorText(e)));
    api<Preset[]>("/admin/rule-presets").then(setPresets).catch(() => setPresets([]));
    api<{ items: Log[] }>("/admin/audit-logs?action_prefix=rule.&size=15").then((r) => setLogs(r.items)).catch(() => setLogs([]));
  }, []);
  useEffect(load, [load]);

  async function put(key: string, value: string, msg?: string) {
    setError(null); setNotice(null);
    try { await api(`/admin/rules/${encodeURIComponent(key)}`, { method: "PUT", json: { value } }); setNotice(msg ?? `${key} set to ${value}.`); load(); }
    catch (e) { setError(errorText(e)); }
  }
  async function loadPreset(name: string) {
    if (!name) return;
    setError(null);
    try { const r = await api<{ changed: number }>("/admin/rule-presets/load", { method: "POST", json: { name } }); setNotice(`Preset '${name}' loaded: ${r.changed} value(s) changed.`); load(); }
    catch (e) { setError(errorText(e)); }
  }
  async function proceed() {
    try { await api("/admin/workflow/steps/rules", { method: "PUT", json: { academic_year: year, done: true } }); nav("/admin/timetable"); }
    catch (e) { setError(errorText(e)); }
  }

  return (
    <>
      <PageHeader title="Exam scheduling rules" step={3} state={cat && <Badge tone="dark">{cat.active} rules active</Badge>}>
        <Button variant="outline" onClick={() => nav("/admin/review")}>Back</Button>
        <Button onClick={proceed}>Proceed to timetable</Button>
      </PageHeader>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-line bg-surface p-4">
        <div className="flex flex-wrap gap-3">
          <Button variant="dark" onClick={() => setAdding(true)} disabled={!cat}><PlusIcon />Add rule override</Button>
          <Button variant="secondary" onClick={() => setSaving(true)}>Save as preset</Button>
        </div>
        <label className="flex items-center gap-2"><span className="label">Load preset</span>
          <select aria-label="Load preset" value="" onChange={(e) => loadPreset(e.target.value)} className="rounded-md border border-line bg-surface-alt py-2 pl-3 pr-8 text-xs font-bold uppercase tracking-wider">
            <option value="">Choose…</option>
            {presets.map((p) => <option key={p.name} value={p.name}>{p.name}{p.builtin ? " (defaults)" : ""}</option>)}
          </select>
        </label>
      </div>
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      {!cat ? <Spinner /> : (
        <section className="overflow-hidden rounded-card border border-line bg-surface">
          <h2 className="border-b border-line px-6 py-4 text-xs font-bold uppercase tracking-[0.18em]">Active scheduling constraints</h2>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px]">
              <thead className="table-head"><tr><th className="w-16">On</th><th>Constraint name</th><th>Parameter</th><th>Type</th><th className="!text-right">Source</th></tr></thead>
              <tbody className="table-body">
                {cat.rules.map((r) => (
                  <tr key={r.key} className={cx(!r.enabled && "opacity-60")}>
                    <td><Toggle checked={r.enabled} label={`Enable ${NAMES[r.key] ?? r.key}`} onChange={(v) => put(r.enable_key, String(v), `${NAMES[r.key] ?? r.key} ${v ? "enabled" : "disabled"}.`)} /></td>
                    <td><p className="font-semibold text-ink">{NAMES[r.key] ?? r.key}</p><p className="mt-0.5 text-xs text-ink-muted">{r.description}</p></td>
                    <td>{r.params.length ? <div className="space-y-2">{r.params.map((p) => <ParamInput key={p.key} p={p} disabled={!r.enabled} onSave={(k, v) => put(k, v)} />)}</div> : <span className="text-ink-muted">–</span>}</td>
                    <td>{r.severity === "hard" ? <Badge tone="danger">Hard constraint</Badge> : <Badge tone="info">Soft constraint</Badge>}</td>
                    <td className="text-right text-[10.5px] font-bold uppercase tracking-wider text-ink-muted/60">Built-in rule</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {cat && (
        <Disclosure title="Other configuration values" icon={<SlidersIcon />}>
          <div className="max-h-96 overflow-auto">
            <div className="overflow-x-auto"><table className="w-full min-w-[640px]">
              <thead className="table-head"><tr><th>Key</th><th>Value</th><th>Default</th><th>Meaning</th></tr></thead>
              <tbody className="table-body">
                {cat.settings.map((s) => (
                  <tr key={s.key}><td className="font-mono text-xs">{s.key}</td><td className={cx("font-semibold", s.changed && "text-brand")}>{s.value}</td><td className="text-ink-muted">{s.default}</td><td className="text-xs text-ink-muted">{s.description}</td></tr>
                ))}
              </tbody>
            </table></div>
          </div>
        </Disclosure>
      )}
      <Disclosure title="Rule modification history" icon={<HistoryIcon />} defaultOpen>
        {!logs ? <Spinner /> : logs.length === 0 ? <p className="text-sm text-ink-muted">No rule changes yet.</p> : (
          <ul className="space-y-5">
            {logs.map((l) => {
              const d = describe(l);
              return (
                <li key={l.id} className="flex gap-4">
                  <span className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full bg-brand ring-4 ring-brand-light" />
                  <div>
                    <p className="text-sm font-semibold text-ink">{l.actor_name ?? "System"} (ID: {l.actor_id ?? "–"}) {d.text}</p>
                    <p className="mt-0.5 text-[11px] font-semibold text-ink-muted">{new Date(l.timestamp).toLocaleString()}
                      {d.old !== undefined && <> | <s>Old: {d.old}</s> → <span className="text-brand">New: {d.now}</span></>}</p>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Disclosure>
      {adding && cat && <AddOverride settings={cat.settings} onClose={() => setAdding(false)} onSave={(k, v) => { setAdding(false); void put(k, v); }} />}
      {saving && <SavePreset onClose={() => setSaving(false)} onSaved={(n) => { setSaving(false); setNotice(`Preset '${n}' saved.`); load(); }} />}
    </>
  );
}

function AddOverride({ settings, onClose, onSave }: { settings: Setting[]; onClose: () => void; onSave: (k: string, v: string) => void }) {
  const [key, setKey] = useState(settings[0]?.key ?? "");
  const cur = settings.find((s) => s.key === key);
  const [value, setValue] = useState(cur?.value ?? "");
  useEffect(() => setValue(cur?.value ?? ""), [cur?.value]);
  return (
    <Modal title="Add rule override" onClose={onClose}>
      <p className="mb-4 text-sm text-ink-muted">Set any configuration value used by the engines (seating, duty, notifications, durations and marks). New rule logic itself is added in code; see docs/ADDING_A_RULE.md.</p>
      <div className="space-y-4">
        <label className="block"><span className="label mb-1.5 block">Setting</span>
          <select className={inputCls} value={key} onChange={(e) => setKey(e.target.value)}>{settings.map((s) => <option key={s.key} value={s.key}>{s.key}</option>)}</select></label>
        {cur && <p className="text-xs text-ink-muted">{cur.description} (default {cur.default})</p>}
        <label className="block"><span className="label mb-1.5 block">Value</span><input className={inputCls} value={value} onChange={(e) => setValue(e.target.value)} /></label>
        <div className="flex justify-end gap-3"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={() => onSave(key, value.trim())} disabled={!value.trim()}>Save value</Button></div>
      </div>
    </Modal>
  );
}

function SavePreset({ onClose, onSaved }: { onClose: () => void; onSaved: (name: string) => void }) {
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try { await api("/admin/rule-presets", { method: "POST", json: { name: name.trim() } }); onSaved(name.trim()); }
    catch (e) { setError(errorText(e)); }
  }
  return (
    <Modal title="Save current rules as a preset" onClose={onClose}>
      <div className="space-y-4">
        <label className="block"><span className="label mb-1.5 block">Preset name</span><input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Odd-term rules" /></label>
        {error && <ErrorBox message={error} />}
        <div className="flex justify-end gap-3"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!name.trim()}>Save preset</Button></div>
      </div>
    </Modal>
  );
}
