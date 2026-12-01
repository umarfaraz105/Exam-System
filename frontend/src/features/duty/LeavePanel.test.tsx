import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { LeavePanel } from "./LeavePanel";

const faculty = { items: [
  { id: 3, name: "Dr Dean", department: "CSE", years: 30, is_phd: true, is_hod: false, is_dean: true },
  { id: 9, name: "Mr Junior", department: "ECE", years: 2, is_phd: false, is_hod: false, is_dean: false }] };
const leaves = [{ id: 5, faculty_id: 3, name: "Dr Dean", start_date: "2026-11-02", end_date: "2026-11-03", reason: "Conference" }];

async function fill(from: string, to: string) {
  await userEvent.selectOptions(await screen.findByLabelText("Faculty"), "9");
  await userEvent.type(screen.getByLabelText("From"), from);
  await userEvent.type(screen.getByLabelText("To"), to);
}

describe("LeavePanel", () => {
  it("lists recorded leave and the faculty to choose from", async () => {
    mockFetch([[/GET .*\/admin\/faculty/, faculty], [/GET .*\/admin\/leave/, leaves]]);
    render(<LeavePanel />);
    expect(await screen.findByText(/Dr Dean/, { selector: "b" })).toBeInTheDocument();
    expect(screen.getByText(/2026-11-02 to 2026-11-03 · Conference/)).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Mr Junior (2 yrs)" })).toBeInTheDocument();
  });

  it("adds leave and warns when published duties fall inside it", async () => {
    const calls = mockFetch([
      [/POST .*\/admin\/leave/, { id: 6, affected_duties: [{ date: "2026-11-05", session: "FN", duty_type: "SUPERVISOR" }] }, 201],
      [/GET .*\/admin\/faculty/, faculty], [/GET .*\/admin\/leave/, leaves]]);
    render(<LeavePanel />);
    await fill("2026-11-05", "2026-11-06");
    await userEvent.click(screen.getByRole("button", { name: "Add leave" }));
    expect(await screen.findByText(/1 published duty\(ies\) fall in this period/)).toBeInTheDocument();
    const post = calls.find((c) => c.init?.method === "POST")!;
    expect(JSON.parse(post.init!.body as string)).toEqual({ faculty_id: 9, start_date: "2026-11-05", end_date: "2026-11-06", reason: null });
  });

  it("says plainly when nothing published is affected", async () => {
    mockFetch([[/POST .*\/admin\/leave/, { id: 6, affected_duties: [] }, 201], [/GET .*\/admin\/faculty/, faculty], [/GET .*\/admin\/leave/, []]]);
    render(<LeavePanel />);
    await fill("2026-11-05", "2026-11-06");
    await userEvent.click(screen.getByRole("button", { name: "Add leave" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Leave added.");
    expect(screen.getByText("No leave recorded.")).toBeInTheDocument();
  });

  it("rejects an end date before the start date without calling the API", async () => {
    const calls = mockFetch([[/GET .*\/admin\/faculty/, faculty], [/GET .*\/admin\/leave/, []]]);
    render(<LeavePanel />);
    await fill("2026-11-06", "2026-11-05");
    await userEvent.click(screen.getByRole("button", { name: "Add leave" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("before the first day");
    expect(calls.some((c) => c.init?.method === "POST")).toBe(false);
  });

  it("removes a leave", async () => {
    const calls = mockFetch([[/DELETE .*\/admin\/leave\/5/, { deleted: true }], [/GET .*\/admin\/faculty/, faculty], [/GET .*\/admin\/leave/, leaves]]);
    render(<LeavePanel />);
    const row = (await screen.findByText(/Conference/)).closest("li")!;
    await userEvent.click(within(row).getByRole("button", { name: /Remove leave of Dr Dean/ }));
    expect(calls.some((c) => c.init?.method === "DELETE" && c.url.endsWith("/admin/leave/5"))).toBe(true);
  });
});
