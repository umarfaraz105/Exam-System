import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch } from "../../test/helpers";
import { Notifications } from "../portals/shared";
import { NotificationsPage } from "./NotificationsPage";

const row = (o: object) => ({ id: 1, type: "EXAM_REMINDER", title: "Exam tomorrow: CSE301", text: "Block 1, room C101", status: "SENT", created_at: null, scheduled_for: "2026-11-01T12:30:00+00:00",
  sent_at: "2026-11-01T12:30:05+00:00", user_id: 9, user: "CSE Student 1", email: "s1@demo.edu", attempts: 1, last_error: null, delivered_via: "mock", next_attempt_at: null, ...o });
const log = (items: object[]) => ({ counts: { PENDING: 3, SENDING: 0, RETRY: 0, SENT: 1, DEAD: 1, CANCELLED: 0 }, due_now: 2, next_scheduled: "2026-11-02T02:00:00+00:00",
  providers: ["mock"], total: items.length, page: 1, size: 50, items });

describe("NotificationsPage (admin delivery log)", () => {
  it("shows the dev inbox with delivery state and retries a dead letter", async () => {
    const calls = mockFetch([
      [/POST .*\/admin\/notifications\/2\/retry/, { id: 2, status: "PENDING" }],
      [/GET .*\/admin\/notifications/, log([row({}), row({ id: 2, status: "DEAD", attempts: 5, last_error: "email: SMTP unavailable", delivered_via: null })])],
    ]);
    render(<NotificationsPage />);
    expect(await screen.findByText(/Dev inbox · mock delivery/)).toBeInTheDocument();
    expect(within(screen.getByTestId("msg-1")).getByText("Exam tomorrow: CSE301")).toBeInTheDocument();
    const dead = screen.getByTestId("msg-2");
    expect(dead).toHaveTextContent("SMTP unavailable");
    await userEvent.click(within(dead).getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Message 2 queued again.")).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes("/admin/notifications/2/retry"))).toBe(true);
  });

  it("sends what is due now", async () => {
    mockFetch([[/POST .*\/admin\/notifications\/dispatch/, { SENT: 2 }], [/GET .*\/admin\/notifications/, log([row({})])]]);
    render(<NotificationsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Send due now" }));
    expect(await screen.findByText(/Dispatched: 2 sent/)).toBeInTheDocument();
  });
});

describe("portal notifications card", () => {
  it("highlights unread messages and marks them read", async () => {
    const items = [{ id: 5, type: "EXAM_REMINDER", title: "Exam tomorrow: CSE301", text: "Block 1", status: "SENT", created_at: null, sent_at: null, read: false }];
    const calls = mockFetch([
      [/POST .*\/me\/notifications\/read/, { marked: 1 }],
      [/GET .*\/me\/notifications/, { items, unread: 1 }],
    ]);
    render(<Notifications />);
    expect(await screen.findByText("Notifications · 1 new")).toBeInTheDocument();
    expect(screen.getByTestId("notif-5").className).toContain("bg-brand-light");
    await userEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    expect(calls.some((c) => c.url.includes("/me/notifications/read"))).toBe(true);
  });
});
