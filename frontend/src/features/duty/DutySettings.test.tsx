import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { DutySettings } from "./DutySettings";

const rules = {
  "duty.allocation_mode": { value: "seniority_first" }, "duty.squad_size": { value: "2" },
  "duty.blocks_per_reliever": { value: "5" }, "duty.reliever_rounding": { value: "ceil" }, "duty.senior_min_years": { value: "10" },
};

describe("DutySettings", () => {
  it("loads the settings and states the rules that are always enforced", async () => {
    mockFetch([[/GET \/api\/v1\/admin\/rules$/, rules]]);
    render(<DutySettings />);
    expect(await screen.findByLabelText("Squad members")).toHaveValue(2);
    expect(screen.getByLabelText("Blocks per reliever")).toHaveValue(5);
    expect(screen.getByLabelText("Senior from years")).toHaveValue(10);
    expect(screen.getByText(/DCS only to Deans and HODs/)).toBeInTheDocument();
  });

  it("saves every setting", async () => {
    const calls = mockFetch([[/PUT /, { ok: true }], [/GET \/api\/v1\/admin\/rules$/, rules]]);
    render(<DutySettings />);
    const squad = await screen.findByLabelText("Squad members");
    await userEvent.clear(squad); await userEvent.type(squad, "3");
    await userEvent.selectOptions(screen.getByDisplayValue(/Seniority first/), "balanced");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText(/Generate a new allocation/)).toBeInTheDocument();
    const puts = calls.filter((c) => c.init?.method === "PUT").map((c) => [c.url.split("/rules/")[1], JSON.parse(c.init!.body as string).value]);
    expect(puts).toContainEqual(["duty.squad_size", "3"]);
    expect(puts).toContainEqual(["duty.allocation_mode", "balanced"]);
    expect(puts).toHaveLength(5);
  });

  it("rejects invalid numbers without calling the API", async () => {
    const calls = mockFetch([[/GET \/api\/v1\/admin\/rules$/, rules]]);
    render(<DutySettings />);
    const per = await screen.findByLabelText("Blocks per reliever");
    await userEvent.clear(per); await userEvent.type(per, "0");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("whole numbers from 1");
    expect(calls.some((c) => c.init?.method === "PUT")).toBe(false);
  });

  it("renders nothing when settings cannot be loaded", async () => {
    mockFetch([]);
    const { container } = render(<DutySettings />);
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });
});
