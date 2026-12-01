import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { tokenStore } from "../../api/client";
import { AuthProvider } from "../../auth/AuthContext";
import { mockFetch } from "../../test/helpers";
import { RegistrationPage } from "./RegistrationPage";

const hod = { id: 7, name: "HOD", email: "h@x", role: "FACULTY", department: "CSE", is_hod: true, is_dean: false, is_phd: false, is_principal: false };
const preview = {
  id: 5, department: "CSE", academic_year: "2026-27", filename: "r.csv", status: "PREVIEW",
  total_rows: 3, valid_rows: 2, error_rows: 1, warning_rows: 1, file_error: null, rows_total: 3,
  rows: [
    { row: 1, usn: "U1", course_code: "CSE301", semester: "3", registration_type: "REGULAR", errors: [], warnings: ["semester mismatch: registered for semester 3 but U1 is currently in semester 5 (REGULAR)."] },
    { row: 2, usn: "U2", course_code: "CSE301", semester: "3", registration_type: "BACKLOG", errors: [], warnings: [] },
    { row: 3, usn: "NOPE", course_code: "CSE301", semester: "5", registration_type: "REGULAR", errors: ["usn: NOPE not found"], warnings: [] },
  ],
};

async function renderAndUpload() {
  tokenStore.set("t");
  const calls = mockFetch([
    [/GET \/api\/v1\/auth\/me/, hod],
    [/POST \/api\/v1\/registration\/uploads\/5\/confirm/, { status: "SAVED", inserted: 2, already_present: 0, skipped_invalid: 1 }],
    [/POST \/api\/v1\/registration\/uploads$/, { ...preview, rows: undefined }, 201],
    [/GET \/api\/v1\/registration\/uploads\/5/, preview],
  ]);
  render(<MemoryRouter><AuthProvider><RegistrationPage /></AuthProvider></MemoryRouter>);
  const file = new File(["usn,course_code,semester,academic_year\n"], "r.csv", { type: "text/csv" });
  await userEvent.upload(await screen.findByLabelText(/CSV \(preferred\)/), file);
  await userEvent.click(screen.getByRole("button", { name: /upload and validate/i }));
  return calls;
}

describe("RegistrationPage review step", () => {
  it("shows the HOD's own department locked and flags semester mismatches and errors", async () => {
    await renderAndUpload();
    expect(await screen.findByTestId("reg-row-1")).toHaveClass("bg-warn/10");
    expect(screen.getByTestId("reg-row-1")).toHaveTextContent("semester mismatch");
    expect(screen.getByTestId("reg-row-2")).not.toHaveClass("bg-warn/10"); // BACKLOG mismatch accepted silently
    expect(screen.getByTestId("reg-row-3")).toHaveClass("bg-danger/10");
    expect(screen.getByLabelText("Department")).toBeDisabled();
  });

  it("requires the HOD to confirm warnings and to opt in to partial saves before confirming", async () => {
    const calls = await renderAndUpload();
    const confirm = await screen.findByRole("button", { name: /confirm and save/i });
    expect(confirm).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/semester mismatch\(es\) are intended/i));
    expect(confirm).toBeDisabled(); // still has an error row
    await userEvent.click(screen.getByLabelText(/Save only the valid rows/i));
    expect(confirm).toBeEnabled();
    await userEvent.click(confirm);
    expect(await screen.findByText(/Saved: 2 new/)).toBeInTheDocument();
    const post = calls.find((c) => c.url.includes("/confirm"))!;
    expect(post.url).toContain("allow_partial=true");
    expect(post.url).toContain("confirm_warnings=true");
  });

  it("filters to warnings only", async () => {
    await renderAndUpload();
    await screen.findByTestId("reg-row-1");
    await userEvent.click(screen.getByRole("tab", { name: "warnings" }));
    expect(screen.getByTestId("reg-row-1")).toBeInTheDocument();
    expect(screen.queryByTestId("reg-row-3")).not.toBeInTheDocument();
  });
});
