import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CalendarEvent } from "../lib/calendar";
import { ExamCalendar } from "./ExamCalendar";

const events: CalendarEvent[] = [
  { date: "2026-11-24", shift: "MORNING", title: "CS301", start: "10:00", end: "13:00", kind: "exam" },
  { date: "2026-11-24", shift: "AFTERNOON", title: "EC101", start: "14:00", end: "17:00", kind: "exam" },
  { date: "2026-11-25", title: "Diwali", kind: "holiday" },
  { date: "2026-11-26", shift: "AFTERNOON", title: "Duty: Hall 2", start: "14:00", end: "17:00", kind: "duty" },
];

describe("ExamCalendar", () => {
  it("opens on the earliest event month and shows exams with 12-hour times and session labels", () => {
    render(<ExamCalendar events={events} />);
    expect(screen.getByText("November 2026")).toBeTruthy();
    const cell = document.querySelector('td[data-date="2026-11-24"]') as HTMLElement;
    expect(within(cell).getByText("CS301")).toBeTruthy();
    expect(within(cell).getByText("10:00 AM – 1:00 PM")).toBeTruthy();
    expect(within(cell).getByText("2:00 PM – 5:00 PM")).toBeTruthy();
  });

  it("draws holidays and duties with their own labels", () => {
    render(<ExamCalendar events={events} />);
    const holiday = document.querySelector('td[data-date="2026-11-25"]') as HTMLElement;
    expect(within(holiday).getByText("Diwali")).toBeTruthy();
    const duty = document.querySelector('td[data-date="2026-11-26"]') as HTMLElement;
    expect(within(duty).getByText("Duty: Hall 2")).toBeTruthy();
  });

  it("moves between months with the navigation buttons", () => {
    render(<ExamCalendar events={events} />);
    fireEvent.click(screen.getByRole("button", { name: "Next month" }));
    expect(screen.getByText("December 2026")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(screen.getByText("October 2026")).toBeTruthy();
  });

  it("re-opens on the new month when events arrive after the first render", () => {
    const { rerender } = render(<ExamCalendar events={[]} />);
    rerender(<ExamCalendar events={events} />);
    expect(screen.getByText("November 2026")).toBeTruthy();
  });
});
