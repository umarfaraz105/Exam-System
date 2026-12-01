import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { Spinner, cx } from "../../components/ui";
import { useCycle } from "../../cycle/CycleContext";
import { disablePush, enablePush, pushState, type PushState } from "../../push";

export interface Notif { id: number; type: string; title: string; text: string; status: string; created_at: string | null; sent_at?: string | null; read?: boolean }

export function ago(iso: string | null): string {
  if (!iso) return "";
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (m < 60) return `${Math.max(1, m)} min ago`;
  if (m < 1440) return `${Math.round(m / 60)} hours ago`;
  return m < 2880 ? "yesterday" : new Date(iso).toLocaleDateString();
}

export function PortalCard({ title, label, action, children, className }: { title?: string; label?: string; action?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cx("overflow-hidden rounded-card border border-line bg-surface shadow-card", className)}>
      {(title || label) && <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        {title && <h2 className="text-[15px] font-semibold text-ink">{title}</h2>}
        {label && <h2 className="flex items-center gap-2.5 text-[11px] font-bold uppercase tracking-[0.16em] text-ink"><span aria-hidden className="h-3.5 w-1 rounded-full bg-brand" />{label}</h2>}
        {action}
      </div>}
      {children}
    </section>
  );
}

/** Turn on browser push for this device (shown only when the server has push enabled and the browser supports it). */
function PushToggle() {
  const [st, setSt] = useState<PushState | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { pushState().then(setSt).catch(() => setSt(null)); }, []);
  if (!st?.available) return null;
  async function toggle() {
    setMsg(null);
    try {
      if (st!.subscribed) { await disablePush(); setMsg("Push notifications turned off on this device."); }
      else { await enablePush(); setMsg("Push notifications are on. Reminders arrive even when this page is closed."); }
      setSt(await pushState());
    } catch (e) { setMsg(e instanceof Error ? e.message : "Could not change push notifications."); }
  }
  return (
    <div className="px-5 pb-4">
      <button onClick={toggle} disabled={st.denied} className="w-full rounded-md border border-line py-2 text-xs font-semibold text-ink hover:bg-surface-alt disabled:text-ink-muted max-sm:min-h-[44px]">
        {st.denied ? "Notifications are blocked in this browser" : st.subscribed ? "Turn off push on this device" : "Turn on push notifications"}
      </button>
      {msg && <p role="status" className="mt-2 text-xs text-ink-muted">{msg}</p>}
    </div>
  );
}

/** The user's notifications that are already due: unread ones are highlighted; "Mark all read" clears them. */
export function Notifications({ extra = [] }: { extra?: Notif[] }) {
  const { year } = useCycle();
  const [items, setItems] = useState<Notif[] | null>(null);
  const [unread, setUnread] = useState(0);
  const load = () =>
    api<{ items: Notif[]; unread: number }>(
      `/me/notifications?limit=8&academic_year=${encodeURIComponent(year)}`
    )
      .then((r) => { setItems(r.items); setUnread(r.unread ?? 0); })
      .catch(() => setItems([]));
  useEffect(() => { void load(); }, [year]); // re-fetch when cycle changes
  async function markRead() {
    await api("/me/notifications/read", { method: "POST" }).catch(() => undefined);
    await load();
  }
  const all = [...extra, ...(items ?? [])];
  return (
    <PortalCard label={unread ? `Notifications · ${unread} new` : "Notifications"} action={unread ? <button onClick={markRead} className="text-[11px] font-bold uppercase tracking-wider text-brand hover:text-brand-dark hover:underline max-sm:min-h-[44px] max-sm:px-2">Mark all read</button> : undefined}>
      <div className="stagger space-y-3 p-5">
        {!items ? <Spinner /> : all.length === 0 ? <p className="text-sm text-ink-muted">No notifications yet.</p> : all.map((n, i) => {
          const fresh = n.read === false;
          return (
            <div key={`${n.id}-${i}`} data-testid={`notif-${n.id}`} className={cx("rounded-lg border px-4 py-3", fresh ? "border-brand/20 bg-brand-light" : "border-line bg-surface-alt/70")}>
              <div className="flex items-start justify-between gap-3">
                <p className="flex items-center gap-2 text-sm font-semibold text-ink">{fresh && <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-brand" />}{n.title}</p>
                <span className="shrink-0 text-[10px] font-semibold uppercase text-brand">{ago(n.sent_at ?? n.created_at)}</span>
              </div>
              {n.text && <p className={cx("mt-0.5 text-xs", fresh ? "text-brand-dark" : "text-ink-muted")}>{n.text}</p>}
            </div>
          );
        })}
      </div>
      <PushToggle />
    </PortalCard>
  );
}
