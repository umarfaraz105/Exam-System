import { useEffect, useState } from "react";
import { api, download, errorText } from "../../api/client";
import { DownloadIcon, ErrorBox, Spinner, cx } from "../../components/ui";
import { PortalCard } from "../portals/shared";

interface Mine { id: number; title: string; order_no: string; revision: number; status: "ISSUED" | "VIEWED"; issued_at: string | null; academic_year: string; items: number }

/** Faculty: my formal orders. Downloading one marks it viewed (the exam section sees that). */
export function MyOrders() {
  const [items, setItems] = useState<Mine[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => api<{ items: Mine[] }>("/me/orders").then((r) => setItems(r.items)).catch(() => setItems([]));
  useEffect(() => { void load(); }, []);
  async function get(o: Mine) {
    setError(null);
    try { await download(`/me/orders/${o.id}/pdf`, `${o.order_no.replace(/\//g, "-")}.pdf`); await load(); } catch (e) { setError(errorText(e)); }
  }
  if (items && items.length === 0) return null;
  return (
    <div id="orders"><PortalCard label="My orders">
      {error && <div className="px-5 pt-4"><ErrorBox message={error} /></div>}
      {!items ? <Spinner /> : (
        <ul className="divide-y divide-line">{items.map((o) => (
          <li key={o.id} data-testid={`myorder-${o.id}`} className="flex items-center justify-between gap-3 px-5 py-3">
            <div className="min-w-0"><p className={cx("text-sm font-semibold", o.status === "ISSUED" ? "text-ink" : "text-ink")}>{o.title}{o.revision > 0 ? " (revised)" : ""}</p>
              <p className="font-mono text-[11px] text-ink-muted">{o.order_no}{o.status === "ISSUED" ? " · new" : ""}</p></div>
            <button onClick={() => get(o)} aria-label={`Download ${o.order_no}`} className="rounded-md border border-line p-2 text-ink hover:bg-surface-alt max-sm:p-3"><DownloadIcon /></button>
          </li>))}</ul>
      )}
    </PortalCard></div>
  );
}
