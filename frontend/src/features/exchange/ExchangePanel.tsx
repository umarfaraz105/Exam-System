import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { Badge, Button, ErrorBox, Modal, Notice, Spinner, inputCls } from "../../components/ui";
import { DUTY_LABEL, type MyDuty } from "../duty/types";
import { PortalCard } from "../portals/shared";
import { STATUS_TEXT, STATUS_TONE, type Exchange, type Mine } from "./types";
import { sessionLabel } from "../../lib/time";

interface Peer { id: number; name: string; department: string | null; years: number }
const today = () => new Date().toISOString().slice(0, 10);

/** Faculty: pick one of my upcoming duties and an eligible, free colleague; reason optional. */
export function RequestSwap({ duties, openIds, onClose, onDone }: { duties: MyDuty[]; openIds: number[]; onClose: () => void; onDone: (msg: string) => void }) {
  const choices = duties.filter((d) => d.date >= today() && !openIds.includes(d.id));
  const [dutyId, setDutyId] = useState<number | null>(choices[0]?.id ?? null);
  const [peers, setPeers] = useState<Peer[] | null>(null);
  const [peer, setPeer] = useState<number | "">("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setPeers(null); setPeer("");
    if (dutyId === null) return;
    api<{ items: Peer[] }>(`/exchange/eligible-peers?duty_id=${dutyId}`).then((r) => setPeers(r.items)).catch((e) => setError(errorText(e)));
  }, [dutyId]);
  async function send() {
    if (dutyId === null || peer === "") return;
    setError(null);
    try {
      await api("/exchange", { method: "POST", json: { duty_id: dutyId, peer_id: peer, reason: reason.trim() || null } });
      onDone(`Request sent to ${peers?.find((p) => p.id === peer)?.name}. Next: they accept, then the Principal approves.`);
    } catch (e) { setError(errorText(e)); }
  }
  return (
    <Modal title="Request a duty swap" onClose={onClose}>
      {choices.length === 0 ? <p className="text-sm text-ink-muted">You have no upcoming duty without an open request.</p> : (
        <div className="space-y-4">
          <label className="block"><span className="label mb-1.5 block">My duty</span>
            <select className={inputCls} value={dutyId ?? ""} onChange={(e) => setDutyId(Number(e.target.value))}>
              {choices.map((d) => <option key={d.id} value={d.id}>{d.date} {sessionLabel(d.session, true)} · {DUTY_LABEL[d.duty_type]}{d.room_no ? ` · ${d.building} ${d.room_no}` : ""}</option>)}
            </select></label>
          <label className="block"><span className="label mb-1.5 block">Hand it to</span>
            {!peers ? <Spinner label="Finding eligible colleagues…" /> : peers.length === 0 ? <p className="text-sm text-ink-muted">Nobody eligible is free in that session.</p> : (
              <select className={inputCls} value={peer} onChange={(e) => setPeer(Number(e.target.value))}>
                <option value="">Choose a colleague…</option>
                {peers.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.department ?? "–"}, {p.years} yrs)</option>)}
              </select>)}
            <span className="mt-1 block text-xs text-ink-muted">Only colleagues eligible for this duty type, free in that session and not on leave are listed.</span></label>
          <label className="block"><span className="label mb-1.5 block">Reason (optional)</span><input className={inputCls} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
          {error && <ErrorBox message={error} />}
          <div className="flex justify-end gap-3"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button variant="primary" onClick={send} disabled={peer === ""}>Send request</Button></div>
        </div>
      )}
    </Modal>
  );
}

function Row({ x, children }: { x: Exchange; children?: React.ReactNode }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-6 py-4" data-testid={`exchange-${x.id}`}>
      <div className="min-w-0">
        <p className="text-sm font-semibold text-ink">{x.duty_label}</p>
        <p className="text-xs text-ink-muted">{x.date} {sessionLabel(x.session, true)} · {x.requester.name} → {x.peer.name}{x.reason ? ` · “${x.reason}”` : ""}</p>
        {x.decision_note && <p className="text-xs italic text-ink-muted">{x.decision_note}</p>}
      </div>
      <div className="flex items-center gap-2"><Badge tone={STATUS_TONE[x.status]}>{STATUS_TEXT[x.status]}</Badge>{children}</div>
    </li>
  );
}

/** Faculty: requests addressed to me (accept / decline) and my own requests (withdraw while open). */
export function ExchangePanel({ refresh, onChanged }: { refresh: number; onChanged: (mine: Mine) => void }) {
  const [mine, setMine] = useState<Mine | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => {
    api<Mine>("/exchange/mine").then((m) => { setMine(m); onChanged(m); }).catch(() => setMine({ outgoing: [], incoming: [], open_duty_ids: [] }));
  }, [onChanged]);
  useEffect(load, [load, refresh]);
  async function act(path: string, body: object | undefined, text: string) {
    setError(null); setMsg(null);
    try { await api(path, { method: "POST", ...(body ? { json: body } : {}) }); setMsg(text); load(); } catch (e) { setError(errorText(e)); load(); }
  }
  if (!mine || (mine.incoming.length === 0 && mine.outgoing.length === 0)) return null;
  return (
    <PortalCard title="Duty exchanges">
      {error && <div className="px-6 pt-4"><ErrorBox message={error} /></div>}
      {msg && <div className="px-6 pt-4"><Notice>{msg}</Notice></div>}
      {mine.incoming.length > 0 && (
        <>
          <p className="px-6 pt-4 text-[11px] font-semibold uppercase tracking-[0.16em] text-ink-muted">Asked of me</p>
          <ul className="divide-y divide-line">{mine.incoming.map((x) => (
            <Row key={x.id} x={x}>{x.status === "PENDING_PEER" && <>
              <Button variant="secondary" size="sm" onClick={() => act(`/exchange/${x.id}/peer-decision`, { approve: false }, "You declined the request.")}>Decline</Button>
              <Button variant="primary" size="sm" onClick={() => act(`/exchange/${x.id}/peer-decision`, { approve: true }, "Accepted. The Principal decides next; the duty is yours once approved.")}>Accept</Button></>}</Row>
          ))}</ul>
        </>
      )}
      {mine.outgoing.length > 0 && (
        <>
          <p className="px-6 pt-4 text-[11px] font-semibold uppercase tracking-[0.16em] text-ink-muted">My requests</p>
          <ul className="divide-y divide-line">{mine.outgoing.map((x) => (
            <Row key={x.id} x={x}>{(x.status === "PENDING_PEER" || x.status === "PEER_APPROVED") &&
              <Button variant="secondary" size="sm" onClick={() => act(`/exchange/${x.id}/withdraw`, undefined, "Request withdrawn.")}>Withdraw</Button>}</Row>
          ))}</ul>
        </>
      )}
    </PortalCard>
  );
}
