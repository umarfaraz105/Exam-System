import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { SeatingReport } from "./SeatingReport";

const overview = {
  totals: { same_branch: 2, empty_seats: 1, last_resort: 3, empty_seat_total: 28 },
  settings: { minimize_same_branch: true, branch_penalty_weight: 1, allow_same_course_adjacency_last_resort: true },
  suggestions: [
    { date: "2026-11-02", session: "FN", kind: "MOVE_COURSE", text: "2026-11-02 FN: 24 seat(s) stay empty because a single course is left. Move a smaller course into this session.",
      candidates: [{ course_code: "ECE302", students: 20, now_in: "2026-11-05 AN" }] },
    { date: "2026-11-03", session: "AN", kind: "ADD_ROOMS", text: "2026-11-03 AN: add 2 more room(s)." },
  ],
};
const sameBranch = { total: 2, page: 1, size: 25, items: [
  { date: "2026-11-02", session: "FN", block_no: 1, building: "EC", room_no: "E101", branch: "CSE", seat_a: "R1-S2", usn_a: "U1", seat_b: "R1-S3", usn_b: "U2" },
  { date: "2026-11-02", session: "FN", block_no: 2, building: "Civil", room_no: "C101", branch: "ECE", seat_a: "R2-S2", usn_a: "U3", seat_b: "R2-S3", usn_b: "U4" }] };
const empty = { total: 1, page: 1, size: 25, items: [
  { date: "2026-11-02", session: "FN", block_no: 5, building: "EC", room_no: "E105", empty: 28, reasons: ["24 seat(s) left empty: only one course (ZZ100) was left", "4 seat(s) unused at the end of the last block"] }] };

describe("SeatingReport", () => {
  it("loads only when asked, then shows totals, the settings used and suggested fixes", async () => {
    const calls = mockFetch([[/GET .*\/report$/, overview]]);
    render(<SeatingReport planId={7} />);
    expect(calls).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: /show seating report/i }));
    expect(await screen.findByText("2 same-branch adjacencies")).toBeInTheDocument();
    expect(screen.getByText("3 last-resort same-course pairs")).toBeInTheDocument();
    expect(screen.getByText(/last resort ALLOWED/)).toBeInTheDocument();
    expect(screen.getByText(/Candidates: ECE302 \(20, now 2026-11-05 AN\)/)).toBeInTheDocument();
    expect(screen.getByText(/add 2 more room/)).toBeInTheDocument();
  });

  it("lists every same-branch adjacency with hall, session, seats and branch", async () => {
    mockFetch([[/GET .*\/report\/same_branch/, sameBranch], [/GET .*\/report$/, overview]]);
    render(<SeatingReport planId={7} />);
    await userEvent.click(screen.getByRole("button", { name: /show seating report/i }));
    await userEvent.click(await screen.findByRole("tab", { name: "Same-branch neighbours" }));
    const table = await screen.findByRole("table");
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3); // header + 2 adjacencies
    expect(rows[1]).toHaveTextContent("EC");
    expect(rows[1]).toHaveTextContent("E101");
    expect(rows[1]).toHaveTextContent("AM");
    expect(rows[1]).toHaveTextContent("R1-S2");
    expect(rows[1]).toHaveTextContent("CSE");
    expect(rows[2]).toHaveTextContent("Civil");
  });

  it("explains each empty seat group and offers the CSV", async () => {
    mockFetch([[/GET .*\/report\/empty_seats/, empty], [/GET .*\/report$/, overview]]);
    render(<SeatingReport planId={7} />);
    await userEvent.click(screen.getByRole("button", { name: /show seating report/i }));
    await userEvent.click(await screen.findByRole("tab", { name: "Empty seats" }));
    expect(await screen.findByText(/only one course \(ZZ100\) was left/)).toBeInTheDocument();
    expect(screen.getByText(/unused at the end of the last block/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeInTheDocument();
  });

  it("shows an empty state when a section has nothing to report", async () => {
    mockFetch([[/GET .*\/report\/last_resort/, { total: 0, page: 1, size: 25, items: [] }], [/GET .*\/report$/, overview]]);
    render(<SeatingReport planId={7} />);
    await userEvent.click(screen.getByRole("button", { name: /show seating report/i }));
    await userEvent.click(await screen.findByRole("tab", { name: "Last-resort adjacency" }));
    expect(await screen.findByText("Nothing to report here.")).toBeInTheDocument();
  });
});
