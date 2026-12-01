import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { StudentPortal } from "./StudentPortal";

const ME = { name: "Asha Rao", srn: "02FE25BCS414", department: "Computer Science and Engineering" };

describe("StudentPortal", () => {
  it("shows the next exam with its seat, the timetable, courses and notifications", async () => {
    mockFetch([
      [/GET .*\/me$/, ME],
      [/GET .*\/me\/timetable/, { items: [{ course_code: "22CS41", date: "2099-05-18", shift: "MORNING", start_time: "09:30", end_time: "11:30" }, { course_code: "22CS42", date: "2099-05-19", shift: "AFTERNOON", start_time: "13:30", end_time: null }] }],
      [/GET .*\/me\/seat/, { seats: [{ course_code: "22CS41", date: "2099-05-18", session: "FN", start_time: "09:30", end_time: "11:30", block_no: 1, room_no: "L101", building: "Main", row: 1, col: 1 }] }],
      [/GET .*\/me\/courses/, { items: [{ code: "22CS41", name: "DBMS", academic_year: "2025-26" }] }],
      [/GET .*\/me\/notifications/, { items: [{ id: 1, type: "TIMETABLE_PUBLISHED", title: "Timetable published", text: "", status: "PENDING", created_at: null }] }],
    ]);
    render(<StudentPortal />);
    expect(await screen.findByText("DBMS (22CS41)")).toBeInTheDocument();
    expect(screen.getByText("Hall L101 · A1")).toBeInTheDocument();
    expect(screen.getByText("Seat not allocated")).toBeInTheDocument();
    expect(await screen.findByText("22CS41 – DBMS")).toBeInTheDocument();
    expect(await screen.findByText("Timetable published")).toBeInTheDocument();
  });

  it("shows the student's name, SRN and department from the account", async () => {
    mockFetch([
      [/GET .*\/me$/, ME],
      [/GET .*\/me\/timetable/, { items: [] }],
      [/GET .*\/me\/seat/, { seats: [] }],
      [/GET .*\/me\/courses/, { items: [] }],
      [/GET .*\/me\/notifications/, { items: [] }],
    ]);
    render(<StudentPortal />);
    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    expect(screen.getByText("02FE25BCS414")).toBeInTheDocument();
    expect(screen.getByText("Computer Science and Engineering")).toBeInTheDocument();
  });

  it("moves past exams into a completed section", async () => {
    mockFetch([
      [/GET .*\/me$/, ME],
      [/GET .*\/me\/timetable/, { items: [{ course_code: "22CS30", date: "2000-01-10", shift: "MORNING", start_time: "09:30", end_time: "11:30" }] }],
      [/GET .*\/me\/seat/, { seats: [] }],
      [/GET .*\/me\/courses/, { items: [] }],
      [/GET .*\/me\/notifications/, { items: [] }],
    ]);
    render(<StudentPortal />);
    expect(await screen.findByText("Completed")).toBeInTheDocument();
    expect(screen.getByText("No upcoming exams.")).toBeInTheDocument();
  });
});
