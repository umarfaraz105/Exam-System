import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { StaffPortal } from "./StaffPortal";

const hall = (o: object = {}) => ({ block_id: 7, block_no: 1, room_id: 3, room_no: "L101", building: "Main", seats: 80, students: 70, ready: false, seating_printed: false, attendance_printed: false, ...o });
const ov = (h = hall()) => ({ date: "2026-05-18", session: "FN", seating_confirmed: true, stats: { halls: 1, ready: h.ready ? 1 : 0, seating_printed: 0, attendance_printed: 0, students: 70, duty_roster: "PUBLISHED" }, halls: [h] });

describe("StaffPortal", () => {
  it("shows session stats and marks a hall ready", async () => {
    const calls = mockFetch([
      [/PUT .*\/ops\/halls/, { updated: 1, ready: true }],
      [/GET .*\/ops\/sessions/, { items: [{ date: "2026-05-18", session: "FN", halls: 1 }] }],
      [/GET .*\/ops\/overview/, ov()],
    ]);
    render(<StaffPortal />);
    expect(await screen.findByText("Hall L101 setup")).toBeInTheDocument();
    expect(screen.getAllByText("0 / 1")).toHaveLength(3); // ready, seating printed, attendance printed
    expect(screen.getByText("Finalized ✓")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Mark as ready" }));
    expect(await screen.findByText("Hall L101 marked ready.")).toBeInTheDocument();
    expect(JSON.parse(calls.find((c) => c.init?.method === "PUT")!.init!.body as string)).toEqual({ date: "2026-05-18", shift: "FN", room_ids: [3], ready: true });
  });

  it("explains when seating is not confirmed", async () => {
    mockFetch([[/GET .*\/ops\/sessions/, { items: [] }]]);
    render(<StaffPortal />);
    expect(await screen.findByText(/Seating has not been confirmed/)).toBeInTheDocument();
  });
});
