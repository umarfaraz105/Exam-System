import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { mockFetch } from "../../test/helpers";
import { MyOrders } from "./MyOrders";
import { OrdersPage } from "./OrdersPage";

const order = (o: object = {}) => ({ id: 3, order_no: "EXAM/2025-26/SUP/0003", revision: 0, status: "GENERATED", faculty: "Faculty 3", department: "CSE", issued_at: null, viewed_at: null, created_at: null, error: null, items: 4, ...o });
const list = (items: object[], counts: object = {}) => ({ counts: { GENERATING: 0, GENERATED: 1, ISSUED: 0, VIEWED: 0, FAILED: 0, SUPERSEDED: 0, ...counts }, total: items.length, items, batch: null });

describe("OrdersPage", () => {
  it("generates in the background, then issues", async () => {
    const calls = mockFetch([
      [/POST .*\/admin\/orders\/generate/, { id: 9, status: "DONE", total: 1, done: 1, failed: 0, created: 1, superseded: 0, unchanged: 0, progress: 100, error: null }, 202],
      [/POST .*\/admin\/orders\/issue/, { issued: 1 }],
      [/GET .*\/admin\/orders\?/, list([order()])],
    ]);
    render(<OrdersPage />);
    expect(await screen.findByTestId("order-3")).toHaveTextContent("EXAM/2025-26/SUP/0003");
    await userEvent.click(screen.getByRole("button", { name: "Generate orders" }));
    expect(await screen.findByText(/Generation finished: 1 new/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Issue 1 generated/ }));
    expect(await screen.findByText(/1 order\(s\) issued/)).toBeInTheDocument();
    expect(JSON.parse(calls.find((c) => c.url.includes("/issue"))!.init!.body as string)).toEqual({ academic_year: "2025-26", order_type: "SUPERVISION" });
  });

  it("adds a question paper setting assignment", async () => {
    const calls = mockFetch([
      [/POST .*\/admin\/order-assignments/, { id: 1 }, 201],
      [/GET .*\/admin\/order-assignments/, { items: [] }],
      [/GET .*\/admin\/faculty/, { items: [{ id: 7, name: "Dr Rao", department: "CSE", years: 12 }] }],
      [/GET .*\/admin\/review/, { courses: [{ code: "CSE301", name: "CSE Core 1" }] }],
      [/GET .*\/admin\/orders\?/, list([], { GENERATED: 0 })],
    ]);
    render(<OrdersPage />);
    await userEvent.click(screen.getByRole("tab", { name: "Question paper setting" }));
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Course" }), "CSE301");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Faculty" }), "7");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    const post = calls.find((c) => c.init?.method === "POST")!;
    expect(JSON.parse(post.init!.body as string)).toMatchObject({ order_type: "QP_SETTING", course_code: "CSE301", faculty_id: 7 });
  });

  it("shows why an uploaded template was rejected", async () => {
    mockFetch([
      [/PUT .*\/admin\/order-templates\/supervision/, { detail: "Syntax error (in supervision, line 3): unexpected end of template" }, 422],
      [/GET .*\/admin\/order-templates/, { items: [{ name: "supervision", used_by: "supervision", source: "default", updated_at: null, updated_by: null, bytes: 900 }] }],
      [/GET .*\/admin\/orders\?/, list([])],
    ]);
    render(<OrdersPage />);
    await userEvent.click(screen.getByRole("tab", { name: "Templates" }));
    const row = await screen.findByTestId("tpl-supervision");
    await userEvent.upload(within(row).getByLabelText("Replace supervision.html"), new File(["{% for %}"], "s.html", { type: "text/html" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("line 3");
  });
});

describe("MyOrders (faculty)", () => {
  it("lists issued orders and downloads one", async () => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    const calls = mockFetch([
      [/GET .*\/me\/orders\/3\/pdf/, "%PDF-1.4"],
      [/GET .*\/me\/orders$/, { items: [{ id: 3, title: "Supervision duty order", order_no: "EXAM/2025-26/SUP/0003", revision: 1, status: "ISSUED", issued_at: null, academic_year: "2025-26", items: 4 }] }],
    ]);
    render(<MyOrders />);
    const row = await screen.findByTestId("myorder-3");
    expect(row).toHaveTextContent("Supervision duty order (revised)");
    expect(row).toHaveTextContent("new");
    await userEvent.click(within(row).getByRole("button", { name: /Download EXAM/ }));
    expect(calls.some((c) => c.url.includes("/me/orders/3/pdf"))).toBe(true);
  });
});
