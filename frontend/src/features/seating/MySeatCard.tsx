import { useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { Card, EmptyState, ErrorBox, Spinner } from "../../components/ui";
import type { MySeat } from "./types";
import { fmtTime, sessionLabel } from "../../lib/time";

/** Student view: block, room, building and seat for every exam. */
export function MySeatCard() {
  const [seats, setSeats] = useState<MySeat[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<{ seats: MySeat[] }>("/me/seat").then((r) => setSeats(r.seats)).catch((e) => setError(errorText(e))); }, []);
  return (
    <Card title="My seat">
      {error && <ErrorBox message={error} />}
      {!seats && !error && <Spinner />}
      {seats && seats.length === 0 && <EmptyState>Seating has not been published for you yet.</EmptyState>}
      {seats && seats.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2">
          {seats.map((s) => (
            <li key={s.course_code} className="rounded-lg border border-line p-3 text-sm">
              <p className="font-semibold">{s.course_code} <span className="font-normal text-ink-muted">· {s.date} · {sessionLabel(s.session, true)}{s.start_time ? ` · ${fmtTime(s.start_time)}` : ""}</span></p>
              <p>Block <b>{s.block_no}</b> · Room <b>{s.room_no}</b> · Building <b>{s.building}</b></p>
              <p className="text-ink-muted">Row {s.row}, seat {s.col}</p>
            </li>))}
        </ul>)}
    </Card>
  );
}
