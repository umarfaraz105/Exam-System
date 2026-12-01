import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { RulesPage } from "./RulesPage";

const catalog = {
  active: 1,
  rules: [
    { key: "min_gap_between_papers", description: "gap", severity: "soft", enabled: true, enable_key: "rule.min_gap_between_papers.enabled", params: [{ key: "exam.min_gap_days", value: "1", description: "Min free days" }] },
    { key: "no_exam_on_holiday", description: "holiday", severity: "hard", enabled: false, enable_key: "rule.no_exam_on_holiday.enabled", params: [] },
  ],
  settings: [{ key: "duty.blocks_per_reliever", value: "5", default: "5", description: "Blocks per reliever", changed: false }],
};
const logs = { items: [{ id: 1, actor_id: 1, actor_name: "Exam Section", action: "rule.update", entity: "rule:exam.min_gap_days", before: { value: "0" }, after: { value: "1" }, timestamp: "2026-05-14T10:20:00Z" }] };
const routes = (extra: [RegExp, unknown, number?][] = []) => mockFetch([
  ...extra,
  [/GET .*\/admin\/rule-catalog/, catalog], [/GET .*\/admin\/rule-presets/, [{ name: "Standard rules", builtin: true, keys: 30 }]],
  [/GET .*\/admin\/audit-logs/, logs],
]);
const page = () => render(<MemoryRouter><RulesPage /></MemoryRouter>);

describe("RulesPage", () => {
  it("lists constraints with type and history with old -> new values", async () => {
    routes();
    page();
    expect(await screen.findByText("Minimum gap between a student's papers")).toBeInTheDocument();
    expect(screen.getByText("Soft constraint")).toBeInTheDocument();
    expect(screen.getByText("Hard constraint")).toBeInTheDocument();
    expect(screen.getByText(/Exam Section \(ID: 1\) changed 'exam.min_gap_days'/)).toBeInTheDocument();
    expect(screen.getByText("New: 1")).toBeInTheDocument();
  });

  it("turns a rule on and saves a parameter", async () => {
    const calls = routes([[/PUT .*\/admin\/rules\//, { key: "x", value: "y" }]]);
    page();
    await userEvent.click(await screen.findByRole("switch", { name: "Enable No exam on a declared holiday" }));
    const put = calls.find((c) => c.init?.method === "PUT")!;
    expect(put.url).toContain("/admin/rules/rule.no_exam_on_holiday.enabled");
    expect(JSON.parse(put.init!.body as string)).toEqual({ value: "true" });
    const input = screen.getByLabelText("Min free days");
    await userEvent.clear(input); await userEvent.type(input, "2{Enter}");
    expect(calls.filter((c) => c.init?.method === "PUT").at(-1)!.url).toContain("/admin/rules/exam.min_gap_days");
  });

  it("signs off the rules step before moving on", async () => {
    const calls = routes([[/PUT .*\/admin\/workflow\/steps\/rules/, { done: true }]]);
    page();
    await userEvent.click(await screen.findByRole("button", { name: "Proceed to timetable" }));
    expect(JSON.parse(calls.find((c) => c.url.includes("/workflow/steps/rules"))!.init!.body as string)).toEqual({ academic_year: "2025-26", done: true });
  });
});
