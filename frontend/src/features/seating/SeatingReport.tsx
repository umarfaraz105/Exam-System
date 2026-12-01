import { useCallback, useState } from "react";
import { api, download, errorText } from "../../api/client";
import { Badge, Button, Card, EmptyState, ErrorBox, Spinner } from "../../components/ui";
import type { ReportOverview, ReportPage, ReportSection } from "./types";
import { sessionLabel } from "../../lib/time";

const TABS: { key: "overview" | ReportSection; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "same_branch", label: "Same-branch neighbours" },
  { key: "empty_seats", label: "Empty seats" },
  { key: "last_resort", label: "Last-resort adjacency" },
];
const COLS: Record<ReportSection, { k: string; h: string }[]> = {
  same_branch: [{ k: "date", h: "Date" }, { k: "session", h: "Session" }, { k: "building", h: "Hall" }, { k: "room_no", h: "Room" }, { k: "block_no", h: "Block" }, { k: "branch", h: "Branch" }, { k: "seat_a", h: "Seat A" }, { k: "usn_a", h: "USN A" }, { k: "seat_b", h: "Seat B" }, { k: "usn_b", h: "USN B" }],
  empty_seats: [{ k: "date", h: "Date" }, { k: "session", h: "Session" }, { k: "building", h: "Hall" }, { k: "room_no", h: "Room" }, { k: "block_no", h: "Block" }, { k: "empty", h: "Empty" }, { k: "reasons", h: "Why" }],
  last_resort: [{ k: "date", h: "Date" }, { k: "session", h: "Session" }, { k: "building", h: "Hall" }, { k: "room_no", h: "Room" }, { k: "block_no", h: "Block" }, { k: "course", h: "Course" }, { k: "seat_a", h: "Seat A" }, { k: "seat_b", h: "Seat B" }],
};

/** Seating report for the exam cell: same-branch adjacencies, empty seats with reasons, last-resort pairs, fixes. */
export function SeatingReport({ planId }: { planId: number }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"overview" | ReportSection>("overview");
  const [overview, setOverview] = useState<ReportOverview | null>(null);
  const [rows, setRows] = useState<ReportPage | null>(null);
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    try { setOverview(await api<ReportOverview>(`/seating/plans/${planId}/report`)); } catch (e) { setError(errorText(e)); }
  }, [planId]);
  const loadSection = useCallback(async (s: ReportSection, p: number) => {
    setRows(null);
    try { setRows(await api<ReportPage>(`/seating/plans/${planId}/report/${s}?page=${p}&size=25`)); } catch (e) { setError(errorText(e)); }
  }, [planId]);

  function show() { setOpen(true); setError(null); void loadOverview(); }
  function pick(t: "overview" | ReportSection) { setTab(t); setPage(1); setError(null); if (t !== "overview") void loadSection(t, 1); }
  function go(p: number) { setPage(p); if (tab !== "overview") void loadSection(tab, p); }

  if (!open) return <Card><Button variant="secondary" onClick={show}>Show seating report</Button></Card>;
  const pages = rows ? Math.max(1, Math.ceil(rows.total / rows.size)) : 1;
  return (
    <Card title="Seating report">
      <div role="tablist" className="mb-3 flex flex-wrap gap-2 text-sm">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => pick(t.key)} className={`rounded-full px-3 py-1 ${tab === t.key ? "bg-brand text-brand-contrast" : "bg-line"}`}>{t.label}</button>
        ))}
      </div>
      {error && <ErrorBox message={error} />}
      {tab === "overview" && (!overview ? <Spinner /> : (
        <div className="space-y-4 text-sm">
          <p className="flex flex-wrap gap-2">
            <Badge tone="info">{overview.totals.same_branch} same-branch adjacencies</Badge>
            <Badge tone="muted">{overview.totals.empty_seat_total} empty seats</Badge>
            <Badge tone={overview.totals.last_resort ? "danger" : "ok"}>{overview.totals.last_resort} last-resort same-course pairs</Badge>
          </p>
          <p className="text-ink-muted">Settings used: same-branch minimising {overview.settings.minimize_same_branch ? `on (weight ${overview.settings.branch_penalty_weight})` : "off"}; last resort {overview.settings.allow_same_course_adjacency_last_resort ? "ALLOWED" : "off"}.</p>
          <div>
            <h3 className="mb-1 font-medium">Suggested fixes</h3>
            {overview.suggestions.length === 0 ? <EmptyState>Nothing to fix.</EmptyState> : (
              <ul className="space-y-2">{overview.suggestions.map((s, i) => (
                <li key={i} className="rounded-lg border border-line p-2"><Badge tone={s.kind === "ADD_ROOMS" ? "danger" : "warn"}>{s.kind.replace("_", " ").toLowerCase()}</Badge> {s.text}
                  {!!s.candidates?.length && <span className="block text-ink-muted">Candidates: {s.candidates.map((c) => `${c.course_code} (${c.students}, now ${c.now_in})`).join("; ")}</span>}</li>))}</ul>)}
          </div>
        </div>
      ))}
      {tab !== "overview" && (
        <div className="space-y-3">
          <div className="flex items-center justify-between text-sm">
            <span>{rows ? `${rows.total} row(s)` : ""}</span>
            <Button variant="secondary" onClick={() => download(`/seating/plans/${planId}/report/${tab}.csv`, `seating-${tab}.csv`).catch((e) => setError(errorText(e)))}>Download CSV</Button>
          </div>
          {!rows ? <Spinner /> : rows.items.length === 0 ? <EmptyState>Nothing to report here.</EmptyState> : (
            <div className="overflow-x-auto rounded-lg border border-line">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead className="bg-surface-alt text-ink-muted"><tr>{COLS[tab].map((c) => <th key={c.k} className="p-2">{c.h}</th>)}</tr></thead>
                <tbody>{rows.items.map((r, i) => (
                  <tr key={i} className="border-t border-line align-top">{COLS[tab].map((c) => {
                    const v = r[c.k];
                    return <td key={c.k} className="p-2">{Array.isArray(v) ? v.map((x) => <div key={x}>{x}</div>) : c.k === "session" ? sessionLabel(String(v ?? ""), true) : v}</td>;
                  })}</tr>))}</tbody>
              </table>
            </div>
          )}
          <div className="flex items-center justify-between text-sm">
            <Button variant="secondary" disabled={page <= 1} onClick={() => go(page - 1)}>Previous</Button>
            <span>Page {page} of {pages}</span>
            <Button variant="secondary" disabled={page >= pages} onClick={() => go(page + 1)}>Next</Button>
          </div>
        </div>
      )}
    </Card>
  );
}
