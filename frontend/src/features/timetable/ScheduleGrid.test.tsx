import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ScheduleGrid, dateRange } from "./ScheduleGrid";

const entries = [
  { course_code: "CSE301", date: "2026-05-18", shift: "MORNING" as const },
  { course_code: "CSE302", date: "2026-05-18", shift: "MORNING" as const },
];
const violations = [{ rule: "one_paper_per_day", severity: "error" as const, message: "U1 has 2 papers", course_code: "CSE302" }];

describe("ScheduleGrid", () => {
  it("builds the date range and marks conflicting cards", () => {
    expect(dateRange("2026-05-18", "2026-05-20")).toEqual(["2026-05-18", "2026-05-19", "2026-05-20"]);
    render(<ScheduleGrid entries={entries} dates={dateRange("2026-05-18", "2026-05-19")} meta={{ CSE301: { name: "DBMS", students: 180 } }} violations={violations} editable onMove={() => undefined} />);
    expect(screen.getByTestId("card-CSE301")).toHaveTextContent("DBMS");
    expect(screen.getByTestId("card-CSE301")).toHaveTextContent("180 students");
    expect(screen.getByTestId("card-CSE302")).toHaveTextContent("Conflict");
  });

  it("moves a card with the keyboard", async () => {
    const onMove = vi.fn();
    render(<ScheduleGrid entries={entries} dates={dateRange("2026-05-18", "2026-05-19")} meta={{}} violations={[]} editable onMove={onMove} />);
    screen.getByTestId("card-CSE302").focus();
    await userEvent.keyboard("{Enter}");
    screen.getByRole("gridcell", { name: "2026-05-19 PM session" }).focus();
    await userEvent.keyboard("{Enter}");
    expect(onMove).toHaveBeenCalledWith(1, "2026-05-19", "AFTERNOON");
  });
});
