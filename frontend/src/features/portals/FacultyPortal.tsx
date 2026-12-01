import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, errorText } from "../../api/client";
import { Button, EmptyState, ErrorBox, Notice, PinIcon, Spinner, cx } from "../../components/ui";
import { ExchangePanel, RequestSwap } from "../exchange/ExchangePanel";
import { MyOrders } from "../orders/MyOrders";
import type { Mine } from "../exchange/types";
import { SeatLookup } from "../seating/MySeat";
import { DUTY_LABEL, type MyDuty } from "../duty/types";
import { Notifications, PortalCard } from "./shared";
import { fmtTime, sessionLabel } from "../../lib/time";
import { ExamCalendar } from "../../components/ExamCalendar";
import type { CalendarEvent } from "../../lib/calendar";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const dt = (iso: string) => new Date(`${iso}T00:00:00`);

/** Month view of duties; arrows move between months; a day with duties shows them as chips. */
export function DutyCalendar({ duties }: { duties: MyDuty[] }) {
  const first = duties[0]?.date ?? new Date().toISOString().slice(0, 10);
  const [ym, setYm] = useState(() => ({ y: dt(first).getFullYear(), m: dt(first).getMonth() }));
  const byDay = useMemo(() => {
    const m = new Map<string, MyDuty[]>();
    for (const d of duties) m.set(d.date, [...(m.get(d.date) ?? []), d]);
    return m;
  }, [duties]);
  const start = new Date(ym.y, ym.m, 1);
  const days = new Date(ym.y, ym.m + 1, 0).getDate();
  const cells: (number | null)[] = [...Array(start.getDay()).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)];
  const iso = (d: number) => `${ym.y}-${String(ym.m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  const move = (k: number) => setYm(({ y, m }) => ({ y: m + k < 0 ? y - 1 : m + k > 11 ? y + 1 : y, m: (m + k + 12) % 12 }));
  return (
    <div>
      <div className="mb-3 flex items-center justify-between">
        <button onClick={() => move(-1)} aria-label="Previous month" className="rounded-md px-2 py-1 text-ink hover:bg-line/60 max-sm:min-h-[44px] max-sm:min-w-[44px]">‹</button>
        <p className="text-sm font-semibold text-ink">{MONTHS[ym.m]} {ym.y}</p>
        <button onClick={() => move(1)} aria-label="Next month" className="rounded-md px-2 py-1 text-ink hover:bg-line/60 max-sm:min-h-[44px] max-sm:min-w-[44px]">›</button>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center text-[10.5px] font-semibold uppercase text-ink-muted">{DAYS.map((d) => <span key={d}>{d}</span>)}</div>
      <div className="mt-1 grid grid-cols-7 gap-1" role="grid" aria-label={`Duties in ${MONTHS[ym.m]} ${ym.y}`}>
        {cells.map((d, i) => {
          const list = d ? byDay.get(iso(d)) ?? [] : [];
          return (
            <div key={i} role="gridcell" aria-label={d ? `${iso(d)}: ${list.length ? list.map((x) => `${DUTY_LABEL[x.duty_type]} ${sessionLabel(x.session, true)}`).join(", ") : "no duty"}` : undefined}
              className={cx("min-h-[64px] rounded-md border p-1.5 text-left", !d ? "border-transparent" : list.length ? "border-brand/30 bg-brand-light" : "border-line")}>
              {d && <span className={cx("text-xs", list.length ? "font-bold text-ink" : "text-ink-muted")}>{d}</span>}
              {list.map((x) => <span key={x.id} className="mt-1 block truncate rounded bg-brand px-1 py-0.5 text-[9.5px] font-semibold text-white">{sessionLabel(x.session, true)} {x.room_no ?? DUTY_LABEL[x.duty_type]}</span>)}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function DutyItem({ d, extra }: { d: MyDuty; extra?: ReactNode }) {
  const day = dt(d.date);
  return (
    <li className="flex flex-col gap-3 rounded-xl border border-line px-4 py-4 sm:flex-row sm:items-center sm:gap-5 sm:px-5">
      {/* Date block */}
      <span className="flex h-14 w-14 shrink-0 flex-col items-center justify-center rounded-xl border border-line bg-surface-alt">
        <span className="text-[10px] font-bold uppercase text-ink-muted">{DAYS[day.getDay()]}</span>
        <span className="text-xl font-bold text-ink">{day.getDate()}</span>
      </span>
      {/* Info */}
      <div className="min-w-0 flex-1">
        <p className="text-[15px] font-semibold text-ink">
          {sessionLabel(d.session)}{d.start_time ? ` · ${fmtTime(d.start_time)}` : ""}
        </p>
        <p className="mt-0.5 flex items-center gap-1 text-sm text-ink-muted">
          <PinIcon />
          {d.block_no !== null
            ? `Hall ${d.room_no ?? "–"} · ${d.building ?? "–"} · Block ${d.block_no}`
            : d.scope ?? "All blocks of the session"}
        </p>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="rounded border border-line bg-line/60 px-2 py-0.5 text-[10.5px] font-bold uppercase text-charcoal">
            {DUTY_LABEL[d.duty_type]}
          </span>
          <span className="rounded-full border border-ok/30 bg-ok/10 px-3 py-0.5 text-xs font-semibold text-ok">
            Assigned
          </span>
          {extra}
        </div>
      </div>
    </li>
  );
}

/** Faculty portal: my invigilation duties, swap requests (Phase 6), a duty calendar, notifications, seat lookup. */
export function FacultyPortal() {
  const [duties, setDuties] = useState<MyDuty[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [swap, setSwap] = useState(false);
  const [openIds, setOpenIds] = useState<number[]>([]);
  const [refresh, setRefresh] = useState(0);
  const [msg, setMsg] = useState<string | null>(null);
  const loadDuties = useCallback(() => {
    api<{ duties: MyDuty[] }>("/me/duties").then((r) => setDuties(r.duties)).catch((e) => { setError(errorText(e)); setDuties([]); });
  }, []);
  useEffect(loadDuties, [loadDuties]);
  const onChanged = useCallback((m: Mine) => { setOpenIds(m.open_duty_ids); loadDuties(); }, [loadDuties]);
  const today = new Date().toISOString().slice(0, 10);
  const canSwap = !!duties?.some((d) => d.date >= today && !openIds.includes(d.id));
  return (
    <div className="space-y-5">
      {error && <ErrorBox message={error} />}
      {msg && <Notice>{msg}</Notice>}

      {/* Duties + right panel: stack on mobile, side-by-side on lg */}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[2fr_1fr]">
        <div className="space-y-5">
          <PortalCard
            title="My invigilation duties"
            action={<Button variant="primary" size="sm" disabled={!canSwap} onClick={() => setSwap(true)}>Request swap</Button>}
          >
            <div className="p-4 sm:p-5">
              {!duties ? <Spinner /> : duties.length === 0
                ? <EmptyState>No duties assigned yet. They appear once the exam section publishes the duty roster.</EmptyState>
                : <ul className="space-y-3">{duties.map((d) => (
                    <DutyItem key={d.id} d={d}
                      extra={openIds.includes(d.id) ? <span className="text-[11px] font-semibold text-info">Swap requested</span> : undefined} />
                  ))}</ul>
              }
            </div>
          </PortalCard>

          <ExchangePanel refresh={refresh} onChanged={onChanged} />

          <PortalCard label="Duty calendar">
            <div className="overflow-x-auto p-4 sm:p-5">
              {duties
                ? <ExamCalendar title="My duty calendar"
                    events={duties.map((x): CalendarEvent => ({ date: x.date, shift: x.session, title: x.room_no ?? DUTY_LABEL[x.duty_type], start: x.start_time, end: x.end_time, kind: "duty" }))} />
                : <Spinner />}
            </div>
          </PortalCard>
        </div>

        {/* Right column — full width on mobile, sidebar on lg */}
        <div className="space-y-5">
          <MyOrders />
          <Notifications />
          <SeatLookup />
        </div>
      </div>

      {swap && duties && (
        <RequestSwap duties={duties} openIds={openIds} onClose={() => setSwap(false)}
          onDone={(m) => { setSwap(false); setMsg(m); setRefresh((n) => n + 1); }} />
      )}
    </div>
  );
}
