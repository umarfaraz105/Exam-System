import { useEffect, useState } from "react";
import { api, download, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { DownloadIcon, EmptyState, ErrorBox, Spinner } from "../../components/ui";
import type { MySeat } from "../seating/types";
import { Notifications } from "./shared";
import { fmtRange, fmtTime, localDateISO, sessionLabel } from "../../lib/time";
import { ExamCalendar } from "../../components/ExamCalendar";
import type { CalendarEvent } from "../../lib/calendar";

interface TT { course_code: string; date: string; shift: string; start_time: string; end_time: string | null }
interface Course { code: string; name: string; academic_year: string }
interface Me { name: string; srn: string | null; department: string | null }

const MON = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const niceDate = (d: string, full = false) =>
  `${MON[Number(d.slice(5,7))-1]} ${Number(d.slice(8))}${full ? `, ${d.slice(0,4)}` : ""}`;

function daysBetween(from: string, to: string) {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);
}
const seatText = (r: number, c: number) => `${String.fromCharCode(64 + r)}${c}`;
const byDateTime = (a: TT, b: TT) =>
  a.date.localeCompare(b.date) || a.start_time.localeCompare(b.start_time);

/* ── Urgency badge ───────────────────────────────────────────── */
function UrgencyBadge({ days }: { days: number }) {
  if (days <= 0) return <span className="rounded-full bg-red-600 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">Today</span>;
  if (days === 1) return <span className="rounded-full bg-amber-500 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">Tomorrow</span>;
  if (days <= 3) return <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-amber-700">In {days} days</span>;
  return null;
}

/* ── Seat pill ───────────────────────────────────────────────── */
function SeatPill({ seat }: { seat?: MySeat }) {
  if (!seat) return (
    <span className="rounded-full border border-dashed border-gray-300 bg-gray-50 px-3 py-1 text-xs text-gray-400">
      Seat pending
    </span>
  );
  return (
    <span className="rounded-full border border-green-200 bg-green-50 px-3 py-1 text-xs font-semibold text-green-700">
      Hall {seat.room_no} · {seatText(seat.row, seat.col)}
    </span>
  );
}

/* ── Date block ──────────────────────────────────────────────── */
function DateBlock({ date, isToday, done }: { date: string; isToday: boolean; done: boolean }) {
  return (
    <div className={`flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-xl leading-none
      ${done ? "bg-gray-100 text-gray-400" : isToday ? "bg-red-600 text-white shadow-md" : "bg-red-50 text-red-700"}`}>
      <span className="text-[9px] font-bold uppercase tracking-wider">
        {MON[Number(date.slice(5,7))-1]}
      </span>
      <span className="text-[18px] font-bold">{Number(date.slice(8))}</span>
    </div>
  );
}

/* ── Exam row ────────────────────────────────────────────────── */
function ExamRow({ item, name, seat, done }: { item: TT; name: string; seat?: MySeat; done: boolean }) {
  const today = localDateISO();
  const days = daysBetween(today, item.date);
  const isToday = days === 0;
  return (
    <li className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-4
      border-b border-gray-100 last:border-b-0 transition-colors
      ${isToday ? "bg-red-50" : done ? "" : "hover:bg-gray-50"}`}>
      <div className="flex min-w-0 items-center gap-4">
        <DateBlock date={item.date} isToday={isToday} done={done} />
        <div className="min-w-0">
          <p className={`text-sm font-semibold leading-snug ${done ? "text-gray-400 line-through" : "text-gray-900"}`}>
            {name}
          </p>
          <p className="mt-0.5 text-[11px] text-gray-500">
            {item.course_code} · {sessionLabel(item.shift, true)} · {fmtRange(item.start_time, item.end_time)}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {!done && <UrgencyBadge days={days} />}
        <SeatPill seat={seat} />
      </div>
    </li>
  );
}

/* ── Stat box ────────────────────────────────────────────────── */
function StatBox({ value, label }: { value: number; label: string }) {
  return (
    <div className="flex flex-1 flex-col items-center gap-0.5 py-3">
      <span className="text-xl font-bold text-white sm:text-2xl">{value}</span>
      <span className="text-[9px] font-semibold uppercase tracking-widest text-red-200 sm:text-[10px]">{label}</span>
    </div>
  );
}

/* ── Main ────────────────────────────────────────────────────── */
export function StudentPortal() {
  const { year } = useCycle();
  const [me, setMe] = useState<Me | null>(null);
  const [tt, setTt] = useState<TT[] | null>(null);
  const [seats, setSeats] = useState<MySeat[]>([]);
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Me>("/auth/me").then(setMe).catch(() => setMe(null));
    api<{ items: TT[] }>(`/me/timetable?academic_year=${encodeURIComponent(year)}`)
      .then((r) => setTt([...r.items].sort(byDateTime)))
      .catch((e) => { setError(errorText(e)); setTt([]); });
    api<{ seats: MySeat[] }>("/me/seat").then((r) => setSeats(r.seats)).catch(() => setSeats([]));
    api<{ items: Course[] }>(`/me/courses?academic_year=${encodeURIComponent(year)}`)
      .then((r) => setCourses(r.items)).catch(() => setCourses([]));
  }, [year]);

  const names = Object.fromEntries((courses ?? []).map((c) => [c.code, c.name]));
  const seatOf = (t: TT) => seats.find((s) => s.course_code === t.course_code && s.date === t.date);
  const today = localDateISO();
  const exams = tt ?? [];
  const upcoming = exams.filter((t) => t.date >= today);
  const completed = exams.filter((t) => t.date < today).reverse();
  const next = upcoming[0] ?? null;
  const nextSeat = next ? seatOf(next) : undefined;
  const nextDays = next ? daysBetween(today, next.date) : 0;

  const initials = (me?.name ?? "?")
    .split(" ").slice(0, 2).map((w) => w[0]).join("").toUpperCase();

  const calendarEvents: CalendarEvent[] = exams.map((t) => ({
    date: t.date, shift: t.shift, title: t.course_code,
    start: t.start_time, end: t.end_time, kind: "exam",
  }));

  return (
    <div className="mx-auto max-w-5xl space-y-5 px-2 py-2">
      {error && <ErrorBox message={error} />}

      {/* ── Hero card ──────────────────────────────────────────── */}
      <div className="overflow-hidden rounded-2xl shadow-lg" style={{ background: "linear-gradient(135deg, #9E0B23 0%, #C8102E 100%)" }}>

        {/* Identity bar */}
        <div className="flex items-center gap-3 border-b border-white/10 px-4 py-4 sm:px-6">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-white/20 text-sm font-bold text-white ring-2 ring-white/30">
            {initials}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[15px] font-bold text-white leading-tight">{me?.name ?? "—"}</p>
            <p className="truncate text-[11px] text-red-200 leading-tight">{me?.department ?? ""}</p>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1">
            {me?.srn && (
              <span className="rounded-full bg-white/15 px-2.5 py-0.5 font-mono text-[10px] text-white/90">
                {me.srn}
              </span>
            )}
            <span className="rounded-full border border-white/20 px-2.5 py-0.5 text-[10px] text-white/70">
              {year}
            </span>
          </div>
        </div>

        {/* Stats strip */}
        <div className="flex divide-x divide-white/10">
          <StatBox value={exams.length} label="Exams" />
          <StatBox value={upcoming.length} label="Upcoming" />
          <StatBox value={completed.length} label="Done" />
          <StatBox value={(courses ?? []).length} label="Courses" />
        </div>

        {/* Next exam panel */}
        <div className="border-t border-white/10 px-6 py-5">
          {!tt ? (
            <div className="flex justify-center py-2"><Spinner /></div>
          ) : !next ? (
            <p className="text-sm text-red-200">No upcoming exams for <span className="font-semibold">{year}</span>. Switch the cycle in the header to see data.</p>
          ) : (
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <p className="text-[10px] font-bold uppercase tracking-widest text-red-300">
                  Next exam&nbsp;&nbsp;
                  {nextDays <= 0 ? "· Today" : nextDays === 1 ? "· Tomorrow" : `· In ${nextDays} days`}
                </p>
                <h2 className="mt-1 text-xl font-bold text-white leading-snug">
                  {names[next.course_code] ?? next.course_code}
                </h2>
                <p className="mt-1 text-sm text-red-200">
                  {niceDate(next.date, true)} &nbsp;·&nbsp; {fmtTime(next.start_time)} ({sessionLabel(next.shift)})
                </p>
              </div>
              <div className="rounded-xl bg-white/10 px-5 py-3 text-right backdrop-blur-sm">
                <p className="text-[10px] font-bold uppercase tracking-widest text-red-300">Assigned seat</p>
                {nextSeat ? (
                  <>
                    <p className="mt-1 text-lg font-bold text-white">
                      Hall {nextSeat.room_no} · {seatText(nextSeat.row, nextSeat.col)}
                    </p>
                    <p className="text-xs text-red-200">{nextSeat.building} · Block {nextSeat.block_no}</p>
                  </>
                ) : (
                  <p className="mt-1 text-sm text-red-200 italic">Not allocated yet</p>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ── Calendar ───────────────────────────────────────────── */}
      <div className="overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-sm">
        <div className="border-b border-gray-100 px-6 py-4">
          <h2 className="text-[15px] font-semibold text-gray-900">Exam calendar</h2>
        </div>
        <div className="p-4">
          {tt ? <ExamCalendar events={calendarEvents} title="My exam calendar" /> : <Spinner />}
        </div>
      </div>

      {/* ── 2-col grid ─────────────────────────────────────────── */}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[3fr_1fr]">

        {/* Timetable */}
        <div className="overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-sm">
          <div className="flex items-center justify-between border-b border-gray-100 px-6 py-4">
            <h2 className="text-[15px] font-semibold text-gray-900">My exam timetable</h2>
            <button
              disabled={!seats.length}
              onClick={() =>
                download(`/me/hall-ticket.pdf?academic_year=${encodeURIComponent(year)}`, "hall-ticket.pdf")
                  .catch((e) => setError(errorText(e)))
              }
              className="flex items-center gap-1.5 rounded-lg bg-red-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <DownloadIcon />
              Hall ticket
            </button>
          </div>

          {!tt ? (
            <div className="flex justify-center p-10"><Spinner /></div>
          ) : exams.length === 0 ? (
            <div className="p-8"><EmptyState>Timetable not published yet for {year}.</EmptyState></div>
          ) : (
            <>
              {upcoming.length > 0 ? (
                <ul>
                  {upcoming.map((t) => (
                    <ExamRow key={`${t.course_code}-${t.date}`} item={t}
                      name={names[t.course_code] ?? t.course_code} seat={seatOf(t)} done={false} />
                  ))}
                </ul>
              ) : (
                <p className="px-6 py-5 text-sm text-gray-500">All exams completed 🎉</p>
              )}
              {completed.length > 0 && (
                <>
                  <div className="border-t border-gray-100 bg-gray-50 px-6 py-2">
                    <span className="text-[10px] font-bold uppercase tracking-widest text-gray-400">
                      Completed · {completed.length}
                    </span>
                  </div>
                  <ul>
                    {completed.map((t) => (
                      <ExamRow key={`${t.course_code}-${t.date}-done`} item={t}
                        name={names[t.course_code] ?? t.course_code} seat={seatOf(t)} done />
                    ))}
                  </ul>
                </>
              )}
            </>
          )}
        </div>

        {/* Right column */}
        <div className="space-y-5">

          {/* Courses */}
          <div className="overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-sm">
            <div className="flex items-center gap-2 border-b border-gray-100 px-5 py-4">
              <span className="h-4 w-1 rounded-full bg-red-600" />
              <h2 className="text-[11px] font-bold uppercase tracking-widest text-gray-700">Registered courses</h2>
            </div>
            {!courses ? (
              <div className="p-5"><Spinner /></div>
            ) : courses.length === 0 ? (
              <p className="p-5 text-sm text-gray-500">No registrations for {year}.</p>
            ) : (
              <ul className="divide-y divide-gray-100">
                {courses.map((c) => (
                  <li key={c.code} className="flex items-start gap-3 px-5 py-3 hover:bg-gray-50 transition-colors">
                    <span className="mt-[5px] h-2 w-2 shrink-0 rounded-full bg-red-500" />
                    <div className="min-w-0">
                      <p className="text-[13px] font-semibold leading-snug text-gray-900">{c.name}</p>
                      <p className="mt-0.5 font-mono text-[10px] text-gray-400">{c.code}</p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Notifications */}
          <Notifications />
        </div>
      </div>
    </div>
  );
}
