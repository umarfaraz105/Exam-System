export type ExchangeStatus = "PENDING_PEER" | "PEER_APPROVED" | "APPROVED" | "REJECTED";
export interface Exchange {
  id: number; status: ExchangeStatus; requester: { id: number; name: string | null }; peer: { id: number; name: string | null };
  duty_id: number | null; date: string | null; session: string | null; duty_type: string | null; duty_label: string | null; reason: string | null;
  created_at: string | null; peer_responded_at: string | null; decided_at: string | null; decided_by: string | null; decision_note: string | null;
}
export interface Mine { outgoing: Exchange[]; incoming: Exchange[]; open_duty_ids: number[] }
export interface Dash { counts: Record<ExchangeStatus, number>; pending: Exchange[]; history: Exchange[]; can_decide: boolean; page: number; size: number }
export const STATUS_TEXT: Record<ExchangeStatus, string> = { PENDING_PEER: "Waiting for peer", PEER_APPROVED: "Waiting for Principal", APPROVED: "Approved", REJECTED: "Rejected" };
export const STATUS_TONE = { PENDING_PEER: "muted", PEER_APPROVED: "info", APPROVED: "ok", REJECTED: "danger" } as const;
