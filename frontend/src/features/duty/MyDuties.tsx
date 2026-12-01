import { useEffect, useState } from "react";
import { api, errorText } from "../../api/client";
import { Badge, Card, EmptyState, ErrorBox, Spinner } from "../../components/ui";
import { DUTY_LABEL, type MyDuty } from "./types";
import { fmtRange, sessionLabel } from "../../lib/time";

export function DutyCards({ duties }: { duties: MyDuty[] }) {
  if (duties.length === 0) return <EmptyState>No duties assigned yet. They appear here once the exam section publishes the duty roster.</EmptyState>;
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {duties.map((d) => (
        <li key={d.id} className="rounded-lg border border-line p-3 text-sm">
          <p className="flex items-center justify-between font-semibold">{DUTY_LABEL[d.duty_type]} <Badge tone="info">{sessionLabel(d.session, true)}</Badge></p>
          <p className="text-ink-muted">{d.date}{d.start_time ? ` · ${fmtRange(d.start_time, d.end_time)}` : ""}</p>
          {d.block_no !== null ? <p className="mt-2"><b>Block {d.block_no}</b> · Room {d.room_no} · {d.building}</p>
            : <p className="mt-2">{d.scope ?? "All blocks of the session"}</p>}
        </li>
      ))}
    </ul>
  );
}

/** Faculty: my invigilation duties (published roster only). */
export function MyDuties() {
  const [duties, setDuties] = useState<MyDuty[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<{ duties: MyDuty[] }>("/me/duties").then((r) => setDuties(r.duties)).catch((e) => setError(errorText(e))); }, []);
  return (
    <Card title="My duties">
      {error && <ErrorBox message={error} />}
      {!duties && !error && <Spinner />}
      {duties && <DutyCards duties={duties} />}
    </Card>
  );
}
