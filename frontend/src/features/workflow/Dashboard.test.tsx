import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { Dashboard } from "./Dashboard";

const step = (key: string, status: string) => ({ key, title: key, status, detail: `${key} detail`, link: `/admin/${key}` });
const dash = {
  academic_year: "2025-26", active: true,
  steps: [step("registration", "DONE"), step("review", "IN_PROGRESS"), step("rules", "NOT_STARTED"), step("timetable", "BLOCKED")],
  next_action: { step: "review", title: "Review and finalize exam data", text: "Check durations.", cta: "Review data", link: "/admin/review" },
  departments: [
    { department: "CSE", students: 110, students_registered: 0, status: "NOT_STARTED", last_saved_at: null, hod: "Dr Sharma" },
    { department: "ME", students: 90, students_registered: 90, status: "COMPLETE", last_saved_at: "2026-05-12T10:00:00", hod: "Dr Verma" },
  ],
  warnings: [{ severity: "error", title: "3 registered course(s) are not in the published timetable", detail: "CSE301", link: "/admin/timetable" }],
};
const page = () => render(<MemoryRouter><Dashboard /></MemoryRouter>);

describe("Dashboard", () => {
  it("shows the next action, workflow states, department uploads and warnings", async () => {
    mockFetch([[/GET .*\/admin\/dashboard\?academic_year=2025-26/, dash]]);
    page();
    expect(await screen.findByText("Review and finalize exam data")).toBeInTheDocument();
    const wf = screen.getByLabelText("Workflow progress");
    expect(within(wf).getByText("BLOCKED")).toBeInTheDocument();
    expect(within(screen.getByTestId("dept-ME")).getByText("2026-05-12")).toBeInTheDocument();
    expect(within(screen.getByTestId("dept-CSE")).getByText("Dr Sharma")).toBeInTheDocument();
    expect(screen.getByText("Open warnings (1)")).toBeInTheDocument();
  });

  it("queues a reminder for a pending department", async () => {
    const calls = mockFetch([
      [/POST .*\/admin\/registration\/remind/, { department: "CSE", hods: ["Dr Sharma"], queued: 1 }],
      [/GET .*\/admin\/dashboard/, dash],
    ]);
    page();
    await userEvent.click(within(await screen.findByTestId("dept-CSE")).getByRole("button", { name: "Remind" }));
    expect(await screen.findByText(/Reminder queued for Dr Sharma \(CSE\)/)).toBeInTheDocument();
    expect(JSON.parse(calls.find((c) => c.init?.method === "POST")!.init!.body as string)).toEqual({ academic_year: "2025-26", department: "CSE" });
    expect(within(screen.getByTestId("dept-CSE")).getByRole("button", { name: "Reminded" })).toBeDisabled();
  });

  it("shows the empty state when nothing has started", async () => {
    mockFetch([[/GET .*\/admin\/dashboard/, { ...dash, active: false }]]);
    page();
    expect(await screen.findByText("No active workflow")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start new registration" })).toBeInTheDocument();
  });
});
