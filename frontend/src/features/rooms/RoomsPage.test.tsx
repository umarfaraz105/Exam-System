import { MemoryRouter } from "react-router-dom";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { RoomsPage } from "./RoomsPage";

const rooms = [
  { id: 1, building: "EC", room_no: "E101", rows: 6, columns: 8, capacity: 48, usable_capacity: null, effective_capacity: 48 },
  { id: 2, building: "EC", room_no: "E102", rows: 6, columns: 8, capacity: 48, usable_capacity: 40, effective_capacity: 40 },
];
const avail = rooms.map((r) => ({ ...r, available: true, session_usable_capacity: null, note: null, source: r.usable_capacity ? "room" : "default" }));

describe("RoomsPage", () => {
  it("lists rooms with the default of every seat usable", async () => {
    mockFetch([[/GET \/api\/v1\/admin\/rooms$/, rooms]]);
    render(<MemoryRouter><RoomsPage /></MemoryRouter>);
    expect(await screen.findByText("E101")).toBeInTheDocument();
    expect(screen.getByLabelText("Usable seats E101")).toHaveValue(null); // blank = all seats
    expect(screen.getByLabelText("Usable seats E102")).toHaveValue(40);
    expect(screen.getByText(/every room is available in every session/i)).toBeInTheDocument();
  });

  it("saves a room's usable capacity and warns that confirmed seating is out of date", async () => {
    const calls = mockFetch([
      [/PUT \/api\/v1\/admin\/rooms\/1$/, { id: 1, usable_capacity: 30, plans_flagged_stale: 1 }],
      [/GET \/api\/v1\/admin\/rooms$/, rooms],
    ]);
    render(<MemoryRouter><RoomsPage /></MemoryRouter>);
    const input = await screen.findByLabelText("Usable seats E101");
    await userEvent.type(input, "30");
    await userEvent.click(screen.getByRole("button", { name: "Save room E101" }));
    expect(await screen.findByText(/Confirmed seating is now out of date/)).toBeInTheDocument();
    const put = calls.find((c) => c.init?.method === "PUT")!;
    expect(JSON.parse(put.init!.body as string)).toEqual({ usable_capacity: 30 });
  });

  it("rejects a usable capacity above rows x columns without calling the API", async () => {
    const calls = mockFetch([[/GET \/api\/v1\/admin\/rooms$/, rooms]]);
    render(<MemoryRouter><RoomsPage /></MemoryRouter>);
    await userEvent.type(await screen.findByLabelText("Usable seats E101"), "49");
    await userEvent.click(screen.getByRole("button", { name: "Save room E101" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("must be 0 to 48");
    expect(calls.some((c) => c.init?.method === "PUT")).toBe(false);
  });

  it("marks a room unavailable for one session with a note", async () => {
    const calls = mockFetch([
      [/PUT \/api\/v1\/admin\/rooms\/1\/availability/, { room_id: 1, reset_to_default: false, plans_flagged_stale: 0 }],
      [/GET \/api\/v1\/admin\/rooms\/availability/, avail],
      [/GET \/api\/v1\/admin\/rooms$/, rooms],
    ]);
    render(<MemoryRouter><RoomsPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Load rooms" }));
    const box = await screen.findByLabelText("Available E101");
    expect(box).toBeChecked();
    await userEvent.click(box);
    await userEvent.type(screen.getByLabelText("Note E101"), "Ceiling repair");
    await userEvent.click(screen.getByRole("button", { name: "Save availability E101" }));
    expect(await screen.findByText(/Room E101: saved for 2026-11-02 AM/)).toBeInTheDocument();
    const put = calls.find((c) => c.init?.method === "PUT")!;
    expect(JSON.parse(put.init!.body as string)).toEqual({ date: "2026-11-02", shift: "FN", available: false, usable_capacity: null, note: "Ceiling repair" });
    const row = screen.getByLabelText("Available E101").closest("tr")!;
    expect(within(row).getByText("default")).toBeInTheDocument(); // reloaded values come from the server mock
  });
});
