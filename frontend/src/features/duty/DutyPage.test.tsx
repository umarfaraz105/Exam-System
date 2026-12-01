import { MemoryRouter } from "react-router-dom";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { DutyPage } from "./DutyPage";

const ok = (n: number) => ({ DCS: 1, SQUAD: 2, RELIEVER: Math.ceil(n / 5), SUPERVISOR: n });
const session = (date: string, code: "FN" | "AN", blocks: number, bad = false) => ({
  date, shift: code === "FN" ? "MORNING" : "AFTERNOON", session: code, blocks, required: ok(blocks),
  filled: bad ? { ...ok(blocks), SUPERVISOR: blocks - 4 } : ok(blocks), unfilled: bad ? { SUPERVISOR: 4 } : {},
  ok: !bad, people_available: bad ? 9 : 30, people_on_leave: bad ? 31 : 2,
  explanation: bad ? "2026-11-03 AN needs 14 people (DCS 1, SQUAD 2, RELIEVER 2, SUPERVISOR 9) but only 9 of 40 are available (31 on leave)." : "",
});
const fairness = { people: 40, total_duties: 120, min: 1, max: 5, mean: 3, stdev: 1.1, spread: 4, cap: 3, mode: "seniority_first", senior_third_mean: 4.2, junior_third_mean: 1.9, without_duty: ["Faculty 39", "Faculty 40"] };
const plan = (over: object = {}, sessions = [session("2026-11-02", "FN", 9), session("2026-11-02", "AN", 6)]) => ({
  id: 4, academic_year: "2025-26", status: "READY", progress: 100, stale: false, stale_reason: null, error: null, seating_plan_id: 2,
  summary: { ok: sessions.every((s) => s.ok), sessions, fairness, validation: { ok: sessions.every((s) => s.ok), errors: sessions.filter((s) => !s.ok).length, warnings: 1,
    violations: [{ rule: "fair_distribution", severity: "warning", message: "Duty spread is 4 (limit 3): Faculty 1 has 5, the least loaded has 1" }] } },
  ...over,
});
const roster = { date: "2026-11-02", shift: "MORNING", session: "FN", blocks: [{ block_id: 11, block_no: 1, label: "EC / E101" }, { block_id: 12, block_no: 2, label: "EC / E102" }],
  assignments: [
    { faculty_id: 1, name: "Dr Dean", duty_type: "DCS", block_id: null, block_no: null, scope: null },
    { faculty_id: 2, name: "Prof Squad A", duty_type: "SQUAD", block_id: null, block_no: null, scope: null },
    { faculty_id: 3, name: "Prof Squad B", duty_type: "SQUAD", block_id: null, block_no: null, scope: null },
    { faculty_id: 4, name: "Prof Relief", duty_type: "RELIEVER", block_id: null, block_no: null, scope: "Blocks 1-2" },
    { faculty_id: 5, name: "Mr Sup One", duty_type: "SUPERVISOR", block_id: 11, block_no: 1, scope: null },
    { faculty_id: 6, name: "Ms Sup Two", duty_type: "SUPERVISOR", block_id: 12, block_no: 2, scope: null }] };
const quiet: [RegExp, unknown, number?][] = [
  [/GET \/api\/v1\/admin\/rules$/, { detail: "n/a" }, 403],
  [/GET \/api\/v1\/admin\/faculty/, { items: [] }],
  [/GET \/api\/v1\/admin\/leave/, []],
];

describe("DutyPage", () => {
  it("shows the fairness summary and publishes a complete roster", async () => {
    const calls = mockFetch([
      [/GET .*\/duty\/plans\/current/, { detail: "none" }, 404],
      [/POST .*\/duty\/plans$/, plan()],
      [/POST .*\/duty\/plans\/4\/publish/, { status: "PUBLISHED", duties: 120 }],
      [/GET .*\/duty\/plans\/4$/, plan({ status: "PUBLISHED" })],
      ...quiet,
    ]);
    render(<MemoryRouter><DutyPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: /generate allocation/i }));
    const dl = await screen.findByLabelText("Fairness summary");
    expect(dl).toHaveTextContent("40 / 120");
    expect(dl).toHaveTextContent("1 / 3 / 5");
    expect(dl).toHaveTextContent("4.2 vs 1.9");
    expect(dl).toHaveTextContent("seniority first · 3");
    expect(screen.getByText("ready to publish")).toBeInTheDocument();
    expect(screen.getByText(/Without any duty: Faculty 39, Faculty 40/)).toBeInTheDocument();
    expect(screen.getByText(/Duty spread is 4/)).toBeInTheDocument();       // soft warning is listed
    expect(screen.getByTestId("duty-2026-11-02-FN")).toHaveTextContent("Supervisor 9/9");
    await userEvent.click(screen.getByRole("button", { name: "Publish roster" }));
    expect(await screen.findByText("Roster published: 120 duties.")).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/duty/plans/4/publish") && c.init?.method === "POST")).toBe(true);
  });

  it("flags an incomplete session with its explanation and blocks publishing", async () => {
    mockFetch([
      [/GET .*\/duty\/plans\/current/, { detail: "none" }, 404],
      [/POST .*\/duty\/plans$/, plan({}, [session("2026-11-02", "FN", 9), session("2026-11-03", "AN", 9, true)])],
      ...quiet,
    ]);
    render(<MemoryRouter><DutyPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: /generate allocation/i }));
    const row = await screen.findByTestId("duty-2026-11-03-AN");
    expect(row).toHaveClass("bg-danger/10");
    expect(within(row).getByRole("alert")).toHaveTextContent("only 9 of 40 are available (31 on leave)");
    expect(within(row).getByText("incomplete")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish roster" })).toBeDisabled();
    expect(screen.getByText(/1 blocking problem/)).toBeInTheDocument();
    expect(screen.getByText(/Fix the incomplete sessions/)).toBeInTheDocument();
    expect(within(screen.getByTestId("duty-2026-11-02-FN")).getByText("complete")).toBeInTheDocument();
  });

  it("opens a session roster: DCS, squad, relievers with their blocks, and each block's supervisor", async () => {
    mockFetch([
      [/GET .*\/duty\/plans\/current/, { detail: "none" }, 404],
      [/POST .*\/duty\/plans$/, plan()],
      [/GET .*\/duty\/plans\/4\/sessions\/2026-11-02\/FN/, roster],
      ...quiet,
    ]);
    render(<MemoryRouter><DutyPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: /generate allocation/i }));
    await userEvent.click(within(await screen.findByTestId("duty-2026-11-02-FN")).getByRole("button", { name: "Roster" }));
    expect(await screen.findByText(/Dr Dean/)).toBeInTheDocument();
    expect(screen.getByText(/Prof Squad A, Prof Squad B/)).toBeInTheDocument();
    expect(screen.getByText(/Prof Relief \(Blocks 1-2\)/)).toBeInTheDocument();
    const rows = within(screen.getByText("Supervisor", { selector: "th" }).closest("table")!).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("EC / E101");
    expect(rows[1]).toHaveTextContent("Mr Sup One");
    expect(rows[2]).toHaveTextContent("Ms Sup Two");
  });

  it("warns when the published roster is out of date and can clear it", async () => {
    const calls = mockFetch([
      [/POST .*\/duty\/plans\/4\/clear/, { status: "CLEARED", duties_removed: 120 }],
      [/GET .*\/duty\/plans\/4$/, plan({ status: "CLEARED" })],
      [/GET .*\/duty\/plans\/current/, plan({ status: "PUBLISHED", stale: true, stale_reason: "Seating is out of date: Exam(s) rescheduled: CSE301" })],
      ...quiet,
    ]);
    render(<MemoryRouter><DutyPage /></MemoryRouter>);
    expect(await screen.findByRole("alert")).toHaveTextContent(/published roster is out of date: Seating is out of date/);
    await userEvent.click(await screen.findByRole("button", { name: "Clear published roster" }));
    expect(await screen.findByText(/Roster cleared: 120 duties removed/)).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/duty/plans/4/clear") && c.init?.method === "POST")).toBe(true);
  });

  it("loads the per-faculty workload only on request, most senior first", async () => {
    const rows = [
      { faculty_id: 1, name: "Dr Dean", department: "CSE", years: 30, is_phd: true, is_hod: false, is_dean: true, total: 4, DCS: 2, SQUAD: 2, RELIEVER: 0, SUPERVISOR: 0 },
      { faculty_id: 9, name: "Mr Junior", department: "ECE", years: 2, is_phd: false, is_hod: false, is_dean: false, total: 1, DCS: 0, SQUAD: 0, RELIEVER: 0, SUPERVISOR: 1 }];
    const calls = mockFetch([
      [/GET .*\/duty\/plans\/current/, { detail: "none" }, 404],
      [/POST .*\/duty\/plans$/, plan()],
      [/GET .*\/duty\/plans\/4\/faculty/, { items: rows, total: 2 }],
      ...quiet,
    ]);
    render(<MemoryRouter><DutyPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: /generate allocation/i }));
    await screen.findByLabelText("Fairness summary");
    expect(calls.some((c) => c.url.includes("/duty/plans/4/faculty"))).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: /show workload per faculty/i }));
    const table = (await screen.findByText("Workload per faculty (most senior first)")).closest("section")!;
    const body = within(table).getAllByRole("row");
    expect(body[1]).toHaveTextContent("Dr Dean (Dean) · PhD");
    expect(body[2]).toHaveTextContent("Mr Junior");
  });

  it("explains a failed job instead of showing a result", async () => {
    mockFetch([
      [/GET .*\/duty\/plans\/current/, { detail: "none" }, 404],
      [/POST .*\/duty\/plans$/, { ...plan(), status: "FAILED", summary: null, error: "The confirmed seating plan has no blocks" }],
      ...quiet,
    ]);
    render(<MemoryRouter><DutyPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: /generate allocation/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The confirmed seating plan has no blocks");
    expect(screen.queryByLabelText("Fairness summary")).not.toBeInTheDocument();
  });

  it("shows the API's reason when allocation cannot start", async () => {
    mockFetch([
      [/GET .*\/duty\/plans\/current/, { detail: "none" }, 404],
      [/POST .*\/duty\/plans$/, { detail: "No confirmed seating for this academic year; confirm the seating plan first." }, 409],
      ...quiet,
    ]);
    render(<MemoryRouter><DutyPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: /generate allocation/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("confirm the seating plan first");
  });
});
