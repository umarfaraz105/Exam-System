import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ReviewGrid } from "./ReviewGrid";
import type { Entry, Report } from "./types";

const entries: Entry[] = [
  { course_code: "CSE301", date: "2026-11-02", shift: "MORNING", confidence: 0.98, low_confidence: false },
  { course_code: "ECE301", date: "2026-11-02", shift: "AFTERNOON", confidence: 0.42, low_confidence: true },
  { course_code: "CSE302", date: null, shift: null, confidence: 0.5, low_confidence: true },
];
const report: Report = { ok: false, errors: 1, warnings: 0, by_rule: {}, violations: [
  { rule: "complete_entries", message: "missing", severity: "error", course_code: "CSE302", entry_index: 2 }] };

describe("ReviewGrid", () => {
  it("highlights low-confidence and incomplete rows, not clean ones", () => {
    render(<ReviewGrid entries={entries} report={report} onSave={() => {}} />);
    expect(screen.getByTestId("row-0")).toHaveAttribute("data-flagged", "false");
    expect(screen.getByTestId("row-1")).toHaveAttribute("data-flagged", "true");
    expect(screen.getByTestId("row-1")).toHaveClass("bg-warn/10");
    expect(screen.getByTestId("row-2")).toHaveClass("bg-danger/10"); // hard violation wins over warn
    expect(within(screen.getByTestId("row-1")).getByText(/low OCR confidence \(42%\)/)).toBeInTheDocument();
    expect(within(screen.getByTestId("row-2")).getByText("date missing")).toBeInTheDocument();
    expect(screen.getByText(/need review/)).toHaveTextContent("2 need review");
  });

  it("filters to rows needing attention", async () => {
    render(<ReviewGrid entries={entries} report={report} onSave={() => {}} />);
    await userEvent.click(screen.getByLabelText(/only rows needing attention/i));
    expect(screen.queryByTestId("row-0")).not.toBeInTheDocument();
    expect(screen.getByTestId("row-1")).toBeInTheDocument();
  });

  it("lets the admin correct a cell and saves exactly the corrected rows", async () => {
    const onSave = vi.fn();
    render(<ReviewGrid entries={entries} report={report} onSave={onSave} />);
    const save = screen.getByRole("button", { name: /save corrections/i });
    expect(save).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Date row 3"), "2026-11-05");
    await userEvent.selectOptions(screen.getByLabelText("Session row 3"), "AFTERNOON");
    expect(screen.getByText("unsaved changes")).toBeInTheDocument();
    await userEvent.click(save);
    expect(onSave).toHaveBeenCalledTimes(1);
    const sent = onSave.mock.calls[0][0] as Entry[];
    expect(sent[2]).toMatchObject({ course_code: "CSE302", date: "2026-11-05", shift: "AFTERNOON" });
    expect(sent[0].date).toBe("2026-11-02");
  });

  it("discard restores the original rows", async () => {
    render(<ReviewGrid entries={entries} report={null} onSave={() => {}} />);
    const code = screen.getByLabelText("Course code row 1");
    await userEvent.clear(code); await userEvent.type(code, "xyz");
    expect(code).toHaveValue("XYZ");
    await userEvent.click(screen.getByRole("button", { name: /discard/i }));
    expect(screen.getByLabelText("Course code row 1")).toHaveValue("CSE301");
  });

  it("shows an empty state when nothing was extracted", () => {
    render(<ReviewGrid entries={[]} report={null} onSave={() => {}} />);
    expect(screen.getByText(/No rows were extracted/)).toBeInTheDocument();
  });
});
