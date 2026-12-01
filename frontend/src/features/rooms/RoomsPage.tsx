import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { Badge, Button, Disclosure, EditIcon, EmptyState, ErrorBox, Field, Modal, Notice, PageHeader, PlusIcon, SearchIcon, SlidersIcon, Spinner, StatCard, TrashIcon, cx, inputCls } from "../../components/ui";
import type { RoomRow } from "../seating/types";
import { sessionLabel } from "../../lib/time";

const toNum = (v: string): number | null => (v.trim() === "" ? null : Number(v));
interface AvailMap { sessions: { date: string; session: string }[]; rooms: Record<string, boolean[]> }

function RoomForm({ room, buildings, onClose, onSaved }: { room?: RoomRow; buildings: string[]; onClose: () => void; onSaved: (msg: string) => void }) {
  const [building, setBuilding] = useState(room?.building ?? buildings[0] ?? "");
  const [roomNo, setRoomNo] = useState(room?.room_no ?? "");
  const [rows, setRows] = useState(String(room?.rows ?? 8));
  const [cols, setCols] = useState(String(room?.columns ?? 8));
  const [usable, setUsable] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const r = Number(rows), c = Number(cols), u = toNum(usable);
    if (!building.trim() || !roomNo.trim()) { setError("Building and room number are required"); return; }
    if (![r, c].every((n) => Number.isInteger(n) && n >= 1 && n <= 50)) { setError("Rows and columns must be whole numbers from 1 to 50"); return; }
    if (u !== null && (!Number.isInteger(u) || u < 0 || u > r * c)) { setError(`Usable seats must be 0 to ${r * c}, or empty for all seats`); return; }
    try {
      if (room) await api(`/admin/rooms/${room.id}/layout`, { method: "PUT", json: { building: building.trim(), room_no: roomNo.trim(), rows: r, columns: c } });
      else await api("/admin/rooms", { method: "POST", json: { building: building.trim(), room_no: roomNo.trim(), rows: r, columns: c, usable_capacity: u } });
      onSaved(room ? `Room ${roomNo.toUpperCase()} updated.` : `Exam hall ${roomNo.toUpperCase()} added.`);
    } catch (e) { setError(errorText(e)); }
  }
  return (
    <Modal title={room ? `Edit ${room.room_no}` : "Add new exam hall"} onClose={onClose}>
      <div className="space-y-4">
        <Field label="Building"><input className={inputCls} list="buildings" value={building} onChange={(e) => setBuilding(e.target.value)} placeholder="e.g. Main Block" />
          <datalist id="buildings">{buildings.map((b) => <option key={b} value={b} />)}</datalist></Field>
        <Field label="Room number"><input className={inputCls} value={roomNo} onChange={(e) => setRoomNo(e.target.value)} placeholder="e.g. L101" /></Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Rows (front to back)"><input className={inputCls} type="number" min={1} max={50} value={rows} onChange={(e) => setRows(e.target.value)} /></Field>
          <Field label="Seats per row"><input className={inputCls} type="number" min={1} max={50} value={cols} onChange={(e) => setCols(e.target.value)} /></Field>
        </div>
        {!room && <Field label="Usable seats (blank = all)" hint="Only for broken benches or reserved seats"><input className={inputCls} type="number" min={0} value={usable} onChange={(e) => setUsable(e.target.value)} /></Field>}
        {error && <ErrorBox message={error} />}
        <div className="flex justify-end gap-3"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={save}>{room ? "Save hall" : "Add hall"}</Button></div>
      </div>
    </Modal>
  );
}

/** Admin step 5 of 7: hall inventory (add / edit / delete), usable seats, per-session availability, confirm. */
export function RoomsPage() {
  const nav = useNavigate();
  const { year } = useCycle();
  const [rooms, setRooms] = useState<RoomRow[] | null>(null);
  const [cap, setCap] = useState<Record<number, string>>({});
  const [map, setMap] = useState<AvailMap | null>(null);
  const [q, setQ] = useState("");
  const [bld, setBld] = useState("");
  const [form, setForm] = useState<RoomRow | "new" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [day, setDay] = useState("2026-11-02");
  const [shift, setShift] = useState<"FN" | "AN">("FN");
  const [avail, setAvail] = useState<RoomRow[] | null>(null);
  const [edit, setEdit] = useState<Record<number, { available: boolean; cap: string; note: string }>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadRooms = useCallback(async () => {
    try {
      const r = await api<RoomRow[]>("/admin/rooms");
      setRooms(r);
      setCap(Object.fromEntries(r.map((x) => [x.id, x.usable_capacity === null ? "" : String(x.usable_capacity)])));
    } catch (e) { setError(errorText(e)); }
    api<AvailMap>(`/admin/rooms/availability-map?academic_year=${encodeURIComponent(year)}`).then((m) => {
      if (!m || !Array.isArray(m.sessions)) { setMap(null); return; }
      setMap(m); if (m.sessions[0]) { setDay(m.sessions[0].date); setShift(m.sessions[0].session as "FN" | "AN"); }
    }).catch(() => setMap(null));
    api<Record<string, unknown>>(`/admin/workflow/steps?academic_year=${encodeURIComponent(year)}`).then((s) => setConfirmed(!!s?.rooms)).catch(() => setConfirmed(false));
  }, [year]);
  useEffect(() => { void loadRooms(); }, [loadRooms]);

  async function saveRoom(r: RoomRow) {
    setMsg(null); setError(null);
    const v = toNum(cap[r.id] ?? "");
    if (v !== null && (!Number.isInteger(v) || v < 0 || v > r.capacity)) { setError(`Usable capacity of ${r.room_no} must be 0 to ${r.capacity}, or empty for all seats`); return; }
    try {
      const out = await api<{ plans_flagged_stale: number }>(`/admin/rooms/${r.id}`, { method: "PUT", json: { usable_capacity: v } });
      setMsg(`Room ${r.room_no} saved.${out.plans_flagged_stale ? " Confirmed seating is now out of date: regenerate it." : ""}`);
      await loadRooms();
    } catch (e) { setError(errorText(e)); }
  }
  async function remove(r: RoomRow) {
    if (!window.confirm(`Delete ${r.room_no} (${r.building})?`)) return;
    setMsg(null); setError(null);
    try { await api(`/admin/rooms/${r.id}`, { method: "DELETE" }); setMsg(`Room ${r.room_no} deleted.`); await loadRooms(); }
    catch (e) { setError(errorText(e)); }
  }
  async function loadAvail(keepMessage = false) {
    if (!keepMessage) setMsg(null);
    setError(null); setAvail(null);
    try {
      const a = await api<RoomRow[]>(`/admin/rooms/availability?day=${day}&shift=${shift}`);
      setAvail(a);
      setEdit(Object.fromEntries(a.map((x) => [x.id, { available: x.available ?? true, cap: x.session_usable_capacity == null ? "" : String(x.session_usable_capacity), note: x.note ?? "" }])));
    } catch (e) { setError(errorText(e)); }
  }
  async function saveAvail(r: RoomRow) {
    setMsg(null); setError(null);
    const e = edit[r.id];
    const v = toNum(e.cap);
    if (v !== null && (!Number.isInteger(v) || v < 0 || v > r.capacity)) { setError(`Usable capacity of ${r.room_no} must be 0 to ${r.capacity}, or empty`); return; }
    try {
      const out = await api<{ reset_to_default: boolean; plans_flagged_stale: number }>(`/admin/rooms/${r.id}/availability`, {
        method: "PUT", json: { date: day, shift, available: e.available, usable_capacity: v, note: e.note.trim() || null } });
      setMsg(`Room ${r.room_no}: ${out.reset_to_default ? "back to the default" : "saved"} for ${day} ${sessionLabel(shift, true)}.${out.plans_flagged_stale ? " Confirmed seating for that session is now out of date." : ""}`);
      await loadAvail(true);
    } catch (er) { setError(errorText(er)); }
  }
  async function confirmInventory() {
    setError(null);
    try { await api("/admin/workflow/steps/rooms", { method: "PUT", json: { academic_year: year, done: true } }); setConfirmed(true); setMsg("Hall inventory confirmed. Next: generate the seating plan."); }
    catch (e) { setError(errorText(e)); }
  }

  const buildings = useMemo(() => [...new Set((rooms ?? []).map((r) => r.building))].sort(), [rooms]);
  const shown = (rooms ?? []).filter((r) => (!bld || r.building === bld) && (!q || `${r.room_no} ${r.building}`.toLowerCase().includes(q.toLowerCase())));
  const seats = (rooms ?? []).reduce((n, r) => n + r.effective_capacity, 0);

  return (
    <>
      <PageHeader title="Rooms and halls" step={5} state={rooms && <Badge tone="dark">{rooms.length} rooms configured</Badge>}>
        <Button variant="outline" onClick={() => nav("/admin/timetable")}>Back</Button>
        <Button onClick={confirmInventory} disabled={!rooms?.length}>{confirmed ? "Inventory confirmed ✓" : "Confirm inventory"}</Button>
      </PageHeader>
      <div className="stagger grid gap-4 sm:grid-cols-2">
        <StatCard label="Total exam rooms" value={rooms?.length ?? "–"} />
        <StatCard label="Total usable seats" value={rooms ? seats.toLocaleString() : "–"} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="dark" size="lg" onClick={() => setForm("new")}><PlusIcon />Add new exam hall</Button>
        <div className="flex flex-wrap gap-2">
          <label className="relative"><span className="sr-only">Search halls</span>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search halls…" className="w-56 rounded-md border border-line bg-surface py-2.5 pl-3 pr-9 text-sm focus:border-brand focus:outline-none" />
            <SearchIcon className="pointer-events-none absolute right-3 top-3 text-ink-muted" /></label>
          <select aria-label="Filter building" value={bld} onChange={(e) => setBld(e.target.value)} className="rounded-md border border-line bg-surface px-3 text-[11px] font-bold uppercase tracking-wider">
            <option value="">All buildings</option>{buildings.map((b) => <option key={b}>{b}</option>)}</select>
        </div>
      </div>
      {error && <ErrorBox message={error} />}
      {msg && <Notice>{msg}</Notice>}
      <section className="overflow-hidden rounded-card border border-line bg-surface">
        <div className="border-b border-line px-6 py-4">
          <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Hall inventory overview</h2>
          <p className="mt-1 text-xs text-ink-muted">Default: every room is available in every session and every seat is usable (rows × columns). Use usable seats only for exceptions such as broken benches or reserved seats.</p>
        </div>
        {!rooms ? <Spinner /> : rooms.length === 0 ? <div className="p-6"><EmptyState>No rooms yet. Add the first exam hall.</EmptyState></div> : (
          <div className="max-h-[32rem] overflow-auto">
            <div className="overflow-x-auto"><table className="w-full min-w-[820px]">
              <thead className="table-head sticky top-0"><tr><th>Room</th><th>Building</th><th>Grid (R × C)</th><th>Capacity</th><th>Usable</th><th>Availability map</th><th className="!text-right">Actions</th></tr></thead>
              <tbody className="table-body">{shown.map((r) => {
                const dots = map?.rooms[String(r.id)] ?? [];
                return (
                  <tr key={r.id}>
                    <td className="font-bold text-ink">{r.room_no}</td><td className="font-medium">{r.building}</td>
                    <td className="font-mono text-ink-muted">{r.rows} × {r.columns}</td><td className="font-semibold">{r.capacity}</td>
                    <td><span className="flex items-center gap-2">
                      <input aria-label={`Usable seats ${r.room_no}`} type="number" min={0} max={r.capacity} placeholder="all" value={cap[r.id] ?? ""}
                        onChange={(e) => {
                          const raw = e.target.value;
                          if (raw === "") { setCap((c) => ({ ...c, [r.id]: "" })); return; }
                          const n = parseInt(raw, 10);
                          const clamped = isNaN(n) ? raw : String(Math.min(Math.max(0, n), r.capacity));
                          setCap((c) => ({ ...c, [r.id]: clamped }));
                        }} className="w-20 rounded-md border border-line px-2 py-1.5 text-center font-semibold text-brand focus:border-brand focus:outline-none" />
                      <span className="text-[10px] text-ink-muted">max {r.capacity}</span>
                      <Button variant="ghost" size="sm" onClick={() => saveRoom(r)} aria-label={`Save room ${r.room_no}`}>Save</Button></span></td>
                    <td>{dots.length ? (() => {
                      // Each box is one session. Its fill height is the share of seats usable in that room (usable / max seats);
                      // an unavailable session is an empty hatched box. Fill rises on first show.
                      const ratio = r.capacity ? Math.max(0, Math.min(1, r.effective_capacity / r.capacity)) : 0;
                      const upCount = dots.filter(Boolean).length;
                      return (
                        <span className="flex items-center gap-3" aria-label={`${r.room_no}: available in ${upCount} of ${dots.length} sessions, ${r.effective_capacity} of ${r.capacity} seats usable`}>
                          <span className="flex gap-1">
                            {dots.map((ok, i) => (
                              <span key={i} title={`${map!.sessions[i].date} ${sessionLabel(map!.sessions[i].session, true)}: ${ok ? `${r.effective_capacity} of ${r.capacity} seats usable` : "unavailable"}`}
                                className={cx("relative h-6 w-3.5 overflow-hidden rounded-[3px] border transition-colors hover:border-brand", ok ? "border-ink/30 bg-ink/10" : "border-dashed border-brand/50 bg-brand-light")}>
                                {ok && <span style={{ height: `${Math.round(ratio * 100)}%`, animationDelay: `${150 + i * 70}ms` }} className="fill-up absolute inset-x-0 bottom-0 bg-ink" />}
                              </span>
                            ))}
                          </span>
                          <span className="min-w-[4.5rem] text-[11px] leading-tight text-ink-muted">
                            <span className="block font-semibold text-ink">{r.effective_capacity}/{r.capacity} seats</span>
                            <span className="block">{upCount}/{dots.length} sessions</span>
                          </span>
                        </span>
                      );
                    })() : <span className="text-xs text-ink-muted">No published sessions</span>}</td>

                    <td className="text-right"><span className="inline-flex gap-1">
                      <button aria-label={`Edit ${r.room_no}`} onClick={() => setForm(r)} className="rounded p-1.5 text-ink-muted transition-colors hover:bg-surface-alt hover:text-ink"><EditIcon /></button>
                      <button aria-label={`Delete ${r.room_no}`} onClick={() => remove(r)} className="rounded p-1.5 text-ink-muted transition-colors hover:bg-brand-light hover:text-brand"><TrashIcon /></button></span></td>
                  </tr>);
              })}</tbody>
            </table></div>
          </div>
        )}
      </section>

      <section className="rounded-card border border-line bg-surface p-6">
        <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Availability for one session</h2>
        <div className="mb-4 mt-4 flex flex-wrap items-end gap-3">
          <Field label="Exam date"><input type="date" className={inputCls} value={day} onChange={(e) => setDay(e.target.value)} /></Field>
          <Field label="Session"><select className={inputCls} value={shift} onChange={(e) => setShift(e.target.value as "FN" | "AN")}><option value="FN">{sessionLabel("FN")}</option><option value="AN">{sessionLabel("AN")}</option></select></Field>
          <Button variant="secondary" onClick={() => loadAvail()}>Load rooms</Button>
        </div>
        {avail && (
          <div className="max-h-96 overflow-auto rounded-md border border-line">
            <div className="overflow-x-auto"><table className="w-full min-w-[760px]">
              <thead className="table-head sticky top-0"><tr><th>Room</th><th>Available</th><th>Usable seats (this session)</th><th>Note</th><th>Effective</th><th /></tr></thead>
              <tbody className="table-body">{avail.map((r) => {
                const e = edit[r.id] ?? { available: true, cap: "", note: "" };
                return (
                  <tr key={r.id} className={e.available ? "" : "!bg-brand-light/60"}>
                    <td className="font-semibold">{r.building} / {r.room_no}</td>
                    <td><input aria-label={`Available ${r.room_no}`} type="checkbox" checked={e.available} onChange={(ev) => setEdit((s) => ({ ...s, [r.id]: { ...e, available: ev.target.checked } }))} /></td>
                    <td><input aria-label={`Session usable seats ${r.room_no}`} type="number" min={0} max={r.capacity} className="w-24 rounded-md border border-line px-2 py-1" value={e.cap}
                      onChange={(ev) => {
                        const raw = ev.target.value;
                        if (raw === "") { setEdit((s) => ({ ...s, [r.id]: { ...e, cap: "" } })); return; }
                        const n = parseInt(raw, 10);
                        const clamped = isNaN(n) ? raw : String(Math.min(Math.max(0, n), r.capacity));
                        setEdit((s) => ({ ...s, [r.id]: { ...e, cap: clamped } }));
                      }} /></td>
                    <td><input aria-label={`Note ${r.room_no}`} className="w-44 rounded-md border border-line px-2 py-1" value={e.note} onChange={(ev) => setEdit((s) => ({ ...s, [r.id]: { ...e, note: ev.target.value } }))} /></td>
                    <td>{r.available ? r.effective_capacity : 0} <Badge tone={r.source === "default" ? "muted" : "warn"}>{r.source}</Badge></td>
                    <td><Button variant="secondary" size="sm" onClick={() => saveAvail(r)} aria-label={`Save availability ${r.room_no}`}>Save</Button></td>
                  </tr>);
              })}</tbody>
            </table></div>
          </div>
        )}
      </section>
      <Disclosure title="Default allocation seat-spacing rules" icon={<SlidersIcon />}>
        <ul className="max-w-3xl list-disc space-y-1.5 pl-5 text-sm">
          <li>Hard rule: no two students of the same course sit side by side or directly in front of or behind each other (alternate seating).</li>
          <li>Block completion: once a course starts in a room, the following rooms are filled continuously before the next course starts.</li>
          <li>Soft rule: same-branch neighbours are minimised with a tunable penalty (Seating step → fine-tune).</li>
          <li>Seats above the usable count of a room are left empty; changing them marks confirmed seating out of date.</li>
        </ul>
      </Disclosure>
      {form && <RoomForm room={form === "new" ? undefined : form} buildings={buildings} onClose={() => setForm(null)} onSaved={(m) => { setForm(null); setMsg(m); void loadRooms(); }} />}
    </>
  );
}
