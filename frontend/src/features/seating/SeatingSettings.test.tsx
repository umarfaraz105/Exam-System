import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { SeatingSettings } from "./SeatingSettings";

const rules = {
  "seating.minimize_same_branch": { value: "true" },
  "seating.branch_penalty_weight": { value: "1.0" },
  "seating.allow_same_course_adjacency_last_resort": { value: "false" },
};

describe("SeatingSettings", () => {
  it("states the hard rule and loads the three settings (last resort OFF by default)", async () => {
    mockFetch([[/GET \/api\/v1\/admin\/rules$/, rules]]);
    render(<SeatingSettings />);
    expect(await screen.findByText(/no two adjacent students/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Minimise same-branch/)).toBeChecked();
    expect(screen.getByLabelText("Penalty weight")).toHaveValue(1);
    expect(screen.getByLabelText(/Allow same-course adjacency as a last resort/)).not.toBeChecked();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("warns when last resort is switched on and saves all three keys", async () => {
    const calls = mockFetch([[/PUT /, { key: "x", value: "y" }], [/GET \/api\/v1\/admin\/rules$/, rules]]);
    render(<SeatingSettings />);
    await userEvent.click(await screen.findByLabelText(/Allow same-course adjacency as a last resort/));
    expect(screen.getByRole("note")).toHaveTextContent(/same course may sit next to each other/);
    const w = screen.getByLabelText("Penalty weight");
    await userEvent.clear(w); await userEvent.type(w, "2.5");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText(/Generate a new plan/)).toBeInTheDocument();
    const puts = calls.filter((c) => c.init?.method === "PUT").map((c) => [c.url.split("/rules/")[1], JSON.parse(c.init!.body as string).value]);
    expect(puts).toEqual([["seating.minimize_same_branch", "true"], ["seating.branch_penalty_weight", "2.5"], ["seating.allow_same_course_adjacency_last_resort", "true"]]);
  });

  it("disables the weight when minimising is off and rejects an invalid weight", async () => {
    const calls = mockFetch([[/GET \/api\/v1\/admin\/rules$/, rules]]);
    render(<SeatingSettings />);
    await userEvent.click(await screen.findByLabelText(/Minimise same-branch/));
    expect(screen.getByLabelText("Penalty weight")).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/Minimise same-branch/));
    const w = screen.getByLabelText("Penalty weight");
    await userEvent.clear(w); await userEvent.type(w, "-3");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("from 0 to 100");
    expect(calls.some((c) => c.init?.method === "PUT")).toBe(false);
  });

  it("renders nothing when settings cannot be loaded", async () => {
    mockFetch([]);
    const { container } = render(<SeatingSettings />);
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });
});
