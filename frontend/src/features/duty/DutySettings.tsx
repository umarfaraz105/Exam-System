import { useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { Button, Card, ErrorBox, Field, inputCls } from "../../components/ui";

type Rules = Record<string, { value: string }>;
const KEYS = {
  mode: "duty.allocation_mode", squad: "duty.squad_size", per: "duty.blocks_per_reliever",
  round: "duty.reliever_rounding", years: "duty.senior_min_years",
} as const;

/** Admin tuning of allocation settings. Fails quietly (renders nothing) when settings cannot be loaded. */
export function DutySettings() {
  const [rules, setRules] = useState<Rules | null>(null);
  const [v, setV] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<Rules>("/admin/rules").then((r) => {
      if (!r[KEYS.mode]) return;
      setRules(r); setV(Object.fromEntries(Object.values(KEYS).map((k) => [k, r[k]?.value ?? ""])));
    }).catch(() => undefined);
  }, []);
  if (!rules) return null;
  const set = (k: string) => (e: { target: { value: string } }) => setV((s) => ({ ...s, [k]: e.target.value }));
  async function save() {
    setMsg(null); setError(null);
    const n = (k: string) => Number(v[k]);
    if (![KEYS.squad, KEYS.per, KEYS.years].every((k) => Number.isInteger(n(k)) && n(k) >= (k === KEYS.years ? 0 : 1))) { setError("Squad size and blocks per reliever must be whole numbers from 1; senior years from 0"); return; }
    try {
      for (const k of Object.values(KEYS)) await api(`/admin/rules/${k}`, { method: "PUT", json: { value: v[k] } });
      setMsg("Saved. Generate a new allocation for the settings to take effect.");
    } catch (e) { setError(errorText(e)); }
  }
  return (
    <Card title="Allocation settings">
      <div className="grid gap-3 text-sm sm:grid-cols-3">
        <Field label="Order of selection"><select className={inputCls} value={v[KEYS.mode]} onChange={set(KEYS.mode)}>
          <option value="seniority_first">Seniority first (seniors first, soft per-person cap)</option><option value="balanced">Balanced (fewest duties first)</option></select></Field>
        <Field label="Squad members (one squad)"><input aria-label="Squad members" type="number" min={1} className={inputCls} value={v[KEYS.squad]} onChange={set(KEYS.squad)} /></Field>
        <Field label="Blocks per reliever"><input aria-label="Blocks per reliever" type="number" min={1} className={inputCls} value={v[KEYS.per]} onChange={set(KEYS.per)} /></Field>
        <Field label="Partial group of blocks"><select className={inputCls} value={v[KEYS.round]} onChange={set(KEYS.round)}>
          <option value="ceil">Round up (23 blocks → 5 relievers)</option><option value="floor">Round down (23 blocks → 4)</option></select></Field>
        <Field label="Squad: senior from (years)"><input aria-label="Senior from years" type="number" min={0} className={inputCls} value={v[KEYS.years]} onChange={set(KEYS.years)} /></Field>
      </div>
      <p className="mt-3 text-sm text-ink-muted">Always enforced: DCS only to Deans and HODs; squad only senior faculty or PhDs; one supervisor per block; nobody twice in a shift; nobody on leave.</p>
      <div className="mt-3"><Button onClick={save}>Save settings</Button></div>
      {msg && <p role="status" className="mt-3 text-sm text-ok">{msg}</p>}
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
    </Card>
  );
}
