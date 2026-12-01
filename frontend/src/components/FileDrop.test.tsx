import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FileDrop } from "./FileDrop";
import { ProgressBar } from "./ui";

const zone = () => render(<FileDrop id="f" accept=".csv" inputLabel="Pick a file" file={null} onFile={() => {}} hint="CSV only" />);

describe("upload surfaces use the brand red (change 3)", () => {
  it("drop zone is brand red at rest and highlights on drag-over, then returns", () => {
    zone();
    const z = screen.getByTestId("file-drop");
    expect(z).toHaveClass("border-brand/40", "bg-surface");
    expect(z.querySelector("svg")?.parentElement).toHaveClass("text-brand", "bg-brand-light");
    fireEvent.dragOver(z);
    expect(z).toHaveClass("border-brand", "bg-brand-light");
    expect(z).not.toHaveClass("border-brand/40");
    fireEvent.dragLeave(z);
    expect(z).toHaveClass("border-brand/40");
  });
  it("a dropped file is passed on and shown by name", () => {
    const got: (File | null)[] = [];
    const f = new File(["x"], "t.csv", { type: "text/csv" });
    const { rerender } = render(<FileDrop id="f" accept=".csv" inputLabel="Pick a file" file={null} onFile={(x) => got.push(x)} hint="h" />);
    fireEvent.drop(screen.getByTestId("file-drop"), { dataTransfer: { files: [f] } });
    expect(got).toEqual([f]);
    rerender(<FileDrop id="f" accept=".csv" inputLabel="Pick a file" file={f} onFile={() => {}} hint="h" />);
    expect(screen.getByText("t.csv")).toBeInTheDocument();
    expect(screen.getByLabelText("Pick a file")).toHaveAttribute("accept", ".csv");
  });
  it("progress bar fill is brand red", () => {
    const { container } = render(<ProgressBar value={40} />);
    const fill = container.querySelector('[role="progressbar"] > div') as HTMLElement;
    expect(fill).toHaveClass("bg-brand-gradient");
    expect(fill.style.width).toBe("40%");
  });
});
