import { useState } from "react";
import { api, errorText } from "../../api/client";
import { Card, EmptyState, ErrorBox } from "../../components/ui";
import type { MySeat } from "./types";
import { fmtRange, sessionLabel } from "../../lib/time";

export function SeatCards({ seats }: { seats: MySeat[] }) {
  if (seats.length === 0) return <EmptyState>No seat allocated yet. It appears here once the exam section publishes seating.</EmptyState>;
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {seats.map((s) => (
        <li key={`${s.course_code}-${s.date}`} className="rounded-lg border border-line p-3 text-sm">
          <p className="font-semibold">{s.course_code}</p>
          <p className="text-ink-muted">{s.date} · {sessionLabel(s.session, true)}{s.start_time ? ` · ${fmtRange(s.start_time, s.end_time)}` : ""}</p>
          <p className="mt-2"><b>Block {s.block_no}</b> · Room {s.room_no} · {s.building}</p>
          <p>Row {s.row}, seat {s.col}</p>
        </li>
      ))}
    </ul>
  );
}

/** Faculty/admin: look a student up by USN. */
export function SeatLookup() {
  const [usn, setUsn] = useState("");
  const [seats, setSeats] = useState<MySeat[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function go(e: React.FormEvent) {
    e.preventDefault(); setError(null); setSeats(null);
    try { setSeats((await api<{ seats: MySeat[] }>(`/seating/lookup?usn=${encodeURIComponent(usn.trim())}`)).seats); }
    catch (err) { setError(errorText(err)); }
  }
  return (
    <Card title="Find a student's seat">
      <form onSubmit={go} className="mb-3 flex gap-2">
        <input aria-label="USN" className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm" placeholder="USN, e.g. 1KE23CS001" value={usn} onChange={(e) => setUsn(e.target.value)} required />
        <button className="rounded-lg bg-brand px-4 text-sm text-brand-contrast" type="submit">Find</button>
      </form>
      {error && <ErrorBox message={error} />}
      {seats && <SeatCards seats={seats} />}
    </Card>
  );
}
