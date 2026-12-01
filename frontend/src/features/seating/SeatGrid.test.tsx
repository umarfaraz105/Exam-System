import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SeatGrid, courseHue } from "./SeatGrid";
import type { Seat } from "./types";

// 3 rows x 4 cols, checkerboard of two courses, bottom-right seat empty
const seats: Seat[] = [];
for (let r = 1; r <= 3; r++) for (let c = 1; c <= 4; c++) if (!(r === 3 && c === 4)) seats.push([`1KE23CS${String(r * 10 + c).padStart(3, "0")}`, (r + c) % 2 === 0 ? "CSE301" : "ECE301", r, c]);

describe("SeatGrid", () => {
  it("renders every cell with an accessible label, empty seats included", () => {
    render(<SeatGrid rows={3} cols={4} seats={seats} />);
    expect(screen.getAllByRole("gridcell")).toHaveLength(12);
    expect(screen.getByLabelText("Row 1 seat 1: 1KE23CS011 CSE301")).toBeInTheDocument();
    expect(screen.getByLabelText("Row 3 seat 4: empty")).toBeInTheDocument();
  });

  it("legend lists each course with its count and colours differ per course", () => {
    render(<SeatGrid rows={3} cols={4} seats={seats} />);
    const legend = screen.getByLabelText("Courses in this block");
    expect(within(legend).getByText(/CSE301 · 6/)).toBeInTheDocument();
    expect(within(legend).getByText(/ECE301 · 5/)).toBeInTheDocument();
    expect(courseHue(["CSE301", "ECE301"], "CSE301")).not.toBe(courseHue(["CSE301", "ECE301"], "ECE301"));
  });

  it("never puts the same course side by side in what it draws (checkerboard input)", () => {
    render(<SeatGrid rows={3} cols={4} seats={seats} />);
    const cell = (r: number, c: number) => screen.getByLabelText(new RegExp(`^Row ${r} seat ${c}:`)).textContent ?? "";
    for (let r = 1; r <= 3; r++) for (let c = 1; c < 4; c++) {
      if (r === 3 && c === 3) continue;
      expect(cell(r, c).includes("CSE301")).not.toBe(cell(r, c + 1).includes("CSE301"));
    }
  });

  it("highlights the viewer's own seat", () => {
    render(<SeatGrid rows={3} cols={4} seats={seats} highlightUsn="1KE23CS011" />);
    expect(screen.getByLabelText("Row 1 seat 1: 1KE23CS011 CSE301")).toHaveClass("ring-2");
  });
});
