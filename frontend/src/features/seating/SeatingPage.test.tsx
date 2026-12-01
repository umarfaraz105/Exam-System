import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { tokenStore } from "../../api/client";
import { mockFetch } from "../../test/helpers";
import { MySeatCard } from "./MySeatCard";
import { SeatingPage } from "./SeatingPage";

const session = (o: object = {}) => ({ date: "2026-11-02", shift: "MORNING", session: "FN", students: 100, courses: [{ code: "CSE301", students: 60 }, { code: "ECE301", students: 40 }],
  blocks_needed: 3, blocks_available: 24, ok: true, explanation: "", wasted_seats: 0, utilization: 0.87, same_branch_neighbours: 0, ...o });
const plan = (o: object = {}, sessions = [session()]) => ({ id: 9, academic_year: "2025-26", status: "READY", progress: 100, stale: false, stale_reason: null, error: null, pdfs: {},
  summary: { ok: sessions.every((s) => (s as { ok: boolean }).ok), sessions, infeasible_sessions: sessions.filter((s) => !(s as { ok: boolean }).ok).map((s) => `${(s as { date: string }).date} FN`), students_total: 100 }, ...o });
const notFound = [/GET .*\/seating\/plans\/current/, { detail: "none" }, 404] as [RegExp, unknown, number];
const renderPage = () => render(<MemoryRouter><SeatingPage /></MemoryRouter>);

describe("SeatingPage", () => {
  it("explains exactly why a session does not fit and blocks confirmation", async () => {
    tokenStore.set("t");
    const bad = session({ ok: false, blocks_needed: 30, blocks_available: 24, explanation: "100 students need 30 block(s) but only 24 room(s) are available. Fix: add 6 more room(s)." });
    mockFetch([notFound, [/POST .*\/seating\/plans$/, plan({}, [bad]), 202]]);
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /generate seating/i }));
    const row = await screen.findByTestId("session-2026-11-02-FN");
    expect(within(row).getByRole("alert")).toHaveTextContent("add 6 more room(s)");
    expect(within(row).getByText("does not fit")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /confirm seating/i })).toBeDisabled();
    expect(within(row).queryByRole("button", { name: /preview/i })).not.toBeInTheDocument();
  });

  it("previews a block grid, then confirms a feasible plan", async () => {
    tokenStore.set("t");
    const preview = { blocks_total: 1, blocks: [{ block_no: 1, building: "EC", room_no: "E101", rows: 2, cols: 2, count: 3, courses: ["CSE301", "ECE301"],
      seats: [["1KE23CS001", "CSE301", 1, 1], ["1KE23EC001", "ECE301", 1, 2], ["1KE23CS002", "CSE301", 2, 2]] }] };
    const calls = mockFetch([
      notFound,
      [/POST .*\/seating\/plans\/9\/confirm/, { status: "CONFIRMED", blocks: 3, seats: 100 }],
      [/GET .*\/seating\/plans\/9$/, plan({ status: "CONFIRMED" })],
      [/GET .*\/seating\/plans\/9\/sessions\/2026-11-02\/FN/, preview],
      [/POST .*\/seating\/plans$/, plan(), 202],
    ]);
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /generate seating/i }));
    await userEvent.click(await screen.findByRole("button", { name: /^preview$/i }));
    expect(await screen.findByLabelText("Row 1 seat 2: 1KE23EC001 ECE301")).toBeInTheDocument();
    expect(screen.getByLabelText("Row 2 seat 1: empty")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /confirm seating/i }));
    expect(await screen.findByText(/Seating confirmed: 3 blocks, 100 seats/)).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/seating/plans/9/confirm") && c.init?.method === "POST")).toBe(true);
  });

  it("warns when the confirmed seating is stale after a postponement", async () => {
    tokenStore.set("t");
    mockFetch([[/GET .*\/seating\/plans\/current/, plan({ status: "CONFIRMED", stale: true, stale_reason: "Exam(s) rescheduled: CSE301" })]]);
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent(/out of date: Exam\(s\) rescheduled: CSE301/);
  });
});

describe("MySeatCard", () => {
  it("shows block, room, building and seat for each exam", async () => {
    tokenStore.set("t");
    mockFetch([[/GET .*\/me\/seat/, { usn: "U", seats: [{ course_code: "CSE301", date: "2026-11-02", session: "FN", start_time: "09:30", end_time: "12:30", block_no: 4, room_no: "E104", building: "EC", row: 2, col: 5 }] }]]);
    render(<MySeatCard />);
    const item = await screen.findByText("CSE301");
    const li = item.closest("li")!;
    expect(li).toHaveTextContent("Block 4");
    expect(li).toHaveTextContent("Room E104");
    expect(li).toHaveTextContent("Building EC");
    expect(li).toHaveTextContent("Row 2, seat 5");
  });

  it("shows an empty state when seating is not published", async () => {
    tokenStore.set("t");
    mockFetch([[/GET .*\/me\/seat/, { usn: "U", seats: [] }]]);
    render(<MySeatCard />);
    expect(await screen.findByText(/has not been published for you yet/)).toBeInTheDocument();
  });
});
