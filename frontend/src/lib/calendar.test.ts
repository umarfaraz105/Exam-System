import { describe, expect, it } from "vitest";
import { type CalendarEvent, firstMonthWith, groupByDate, isoOf, monthGrid } from "./calendar";

describe("monthGrid", () => {
  it("is six weeks of seven, starting on the Sunday on or before the 1st", () => {
    const rows = monthGrid(2026, 10); // November 2026; 1 Nov 2026 is a Sunday
    expect(rows).toHaveLength(6);
    expect(rows.every((r) => r.length === 7)).toBe(true);
    expect(rows[0][0].iso).toBe("2026-11-01");
    expect(rows[0][0].inMonth).toBe(true);
  });

  it("marks days outside the month and keeps the month's day count", () => {
    const rows = monthGrid(2026, 1); // February 2026 starts on a Sunday; 28 days
    const flat = rows.flat();
    expect(flat.filter((c) => c.inMonth)).toHaveLength(28);
    expect(flat.find((c) => c.iso === "2026-03-01")?.inMonth).toBe(false);
  });

  it("starts in the previous month when the 1st is not a Sunday", () => {
    const rows = monthGrid(2026, 9); // October 2026 starts on a Thursday
    expect(rows[0][0].iso).toBe("2026-09-27");
    expect(rows[0][4].iso).toBe("2026-10-01");
  });
});

describe("isoOf", () => {
  it("pads month and day without any locale formatting", () => {
    expect(isoOf(2026, 0, 5)).toBe("2026-01-05");
    expect(isoOf(2026, 11, 31)).toBe("2026-12-31");
  });
});

describe("groupByDate", () => {
  it("holidays first, then MORNING before AFTERNOON, then title", () => {
    const events: CalendarEvent[] = [
      { date: "2026-11-24", shift: "AFTERNOON", title: "CS301", kind: "exam" },
      { date: "2026-11-24", title: "Diwali", kind: "holiday" },
      { date: "2026-11-24", shift: "MORNING", title: "EC101", kind: "exam" },
      { date: "2026-11-24", shift: "MORNING", title: "CS201", kind: "exam" },
    ];
    const day = groupByDate(events)["2026-11-24"];
    expect(day.map((e) => e.title)).toEqual(["Diwali", "CS201", "EC101", "CS301"]);
  });
});

describe("firstMonthWith", () => {
  it("opens on the earliest event's month, else the fallback", () => {
    const ev: CalendarEvent[] = [
      { date: "2026-12-02", shift: "MORNING", title: "A", kind: "exam" },
      { date: "2026-11-24", shift: "MORNING", title: "B", kind: "exam" },
    ];
    expect(firstMonthWith(ev, { year: 2030, month: 0 })).toEqual({ year: 2026, month: 10 });
    expect(firstMonthWith([], { year: 2030, month: 0 })).toEqual({ year: 2030, month: 0 });
  });
});
