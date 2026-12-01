import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { DutyCards, MyDuties } from "./MyDuties";

const duties = [
  { id: 1, duty_type: "SUPERVISOR", date: "2026-11-02", session: "FN", start_time: "09:30", end_time: "12:30", block_no: 4, room_no: "E104", building: "EC", scope: null },
  { id: 2, duty_type: "RELIEVER", date: "2026-11-03", session: "AN", start_time: "14:00", end_time: "17:00", block_no: null, room_no: null, building: null, scope: "Blocks 6-10" },
  { id: 3, duty_type: "DCS", date: "2026-11-04", session: "FN", start_time: null, end_time: null, block_no: null, room_no: null, building: null, scope: null },
];

describe("MyDuties", () => {
  it("shows block, room and building for a supervisor and the block range for a reliever", async () => {
    mockFetch([[/GET .*\/me\/duties/, { duties }]]);
    render(<MyDuties />);
    const sup = (await screen.findByText("Supervisor")).closest("li")!;
    expect(sup).toHaveTextContent("2026-11-02 · 9:30 AM – 12:30 PM");
    expect(sup).toHaveTextContent("Block 4 · Room E104 · EC");
    expect(screen.getByText("Reliever").closest("li")).toHaveTextContent("Blocks 6-10");
    expect(screen.getByText("DCS").closest("li")).toHaveTextContent("All blocks of the session");
  });

  it("explains an empty roster", async () => {
    mockFetch([[/GET .*\/me\/duties/, { duties: [] }]]);
    render(<MyDuties />);
    expect(await screen.findByText(/No duties assigned yet/)).toBeInTheDocument();
  });

  it("shows an error when duties cannot be loaded", async () => {
    mockFetch([[/GET .*\/me\/duties/, { detail: "Missing permission: duty:view_own" }, 403]]);
    render(<MyDuties />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Missing permission");
  });

  it("renders cards directly", () => {
    render(<DutyCards duties={duties.slice(0, 1) as never} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });
});
