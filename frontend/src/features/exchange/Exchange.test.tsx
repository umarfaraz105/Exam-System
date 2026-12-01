import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { mockFetch } from "../../test/helpers";
import { ExchangePanel, RequestSwap } from "./ExchangePanel";
import { ExchangesPage } from "./ExchangesPage";
import type { Exchange } from "./types";

const x = (o: Partial<Exchange> = {}): Exchange => ({ id: 5, status: "PEER_APPROVED", requester: { id: 1, name: "Dr Satish" }, peer: { id: 2, name: "Prof Sneha" },
  duty_id: 9, date: "2099-05-18", session: "FN", duty_type: "SUPERVISOR", duty_label: "Room supervisor · block 1 · Main L101", reason: "Conference",
  created_at: null, peer_responded_at: null, decided_at: null, decided_by: null, decision_note: null, ...o });
const dash = (can: boolean) => ({ counts: { PENDING_PEER: 1, PEER_APPROVED: 1, APPROVED: 3, REJECTED: 0 }, pending: [x()], history: [x(), x({ id: 4, status: "APPROVED" })], can_decide: can, page: 1, size: 50 });

describe("ExchangesPage (Principal dashboard)", () => {
  it("approves with one click and reports the roster update", async () => {
    const calls = mockFetch([[/POST .*\/admin\/exchanges\/5\/decision/, x({ status: "APPROVED" })], [/GET .*\/admin\/exchanges/, dash(true)]]);
    render(<ExchangesPage />);
    const row = await screen.findByTestId("pending-5");
    expect(row).toHaveTextContent("from Dr Satish to Prof Sneha");
    await userEvent.type(within(row).getByLabelText("Note for request 5"), "ok");
    await userEvent.click(within(row).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/is now Prof Sneha's duty. The roster was updated/)).toBeInTheDocument();
    expect(JSON.parse(calls.find((c) => c.init?.method === "POST")!.init!.body as string)).toEqual({ approve: true, note: "ok" });
  });

  it("shows no decision buttons to the Exam Section admin", async () => {
    mockFetch([[/GET .*\/admin\/exchanges/, dash(false)]]);
    render(<ExchangesPage />);
    expect(await screen.findByText(/only the Principal can approve/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });
});

describe("Faculty exchange", () => {
  it("lists only eligible free colleagues and sends the request", async () => {
    const calls = mockFetch([
      [/GET .*\/exchange\/eligible-peers\?duty_id=9/, { items: [{ id: 2, name: "Prof Sneha", department: "CSE", years: 12 }] }],
      [/POST .*\/exchange$/, x({ status: "PENDING_PEER" }), 201],
    ]);
    const done = vi.fn();
    render(<RequestSwap duties={[{ id: 9, duty_type: "SUPERVISOR", date: "2099-05-18", session: "FN", start_time: "09:30", end_time: null, block_no: 1, room_no: "L101", building: "Main", scope: null }]} openIds={[]} onClose={() => undefined} onDone={done} />);
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: /Hand it to/ }), "2");
    await userEvent.type(screen.getByLabelText("Reason (optional)"), "Conference");
    await userEvent.click(screen.getByRole("button", { name: "Send request" }));
    expect(JSON.parse(calls.find((c) => c.init?.method === "POST")!.init!.body as string)).toEqual({ duty_id: 9, peer_id: 2, reason: "Conference" });
    expect(done).toHaveBeenCalledWith(expect.stringContaining("Prof Sneha"));
  });

  it("lets the peer accept an incoming request", async () => {
    const calls = mockFetch([
      [/POST .*\/exchange\/5\/peer-decision/, x()],
      [/GET .*\/exchange\/mine/, { outgoing: [], incoming: [x({ status: "PENDING_PEER" })], open_duty_ids: [] }],
    ]);
    render(<ExchangePanel refresh={0} onChanged={() => undefined} />);
    await userEvent.click(within(await screen.findByTestId("exchange-5")).getByRole("button", { name: "Accept" }));
    expect(await screen.findByText(/The Principal decides next/)).toBeInTheDocument();
    expect(JSON.parse(calls.find((c) => c.init?.method === "POST")!.init!.body as string)).toEqual({ approve: true });
  });
});
