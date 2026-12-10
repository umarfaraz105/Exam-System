import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";

export const cx = (...c: (string | false | null | undefined)[]): string => c.filter(Boolean).join(" ");

type Variant = "primary" | "secondary" | "danger" | "dark" | "outline" | "ghost";
/** Buttons follow the component sheet: one primary (red) per screen, outlined red "Back", black secondary actions. */
export function Button({ variant = "primary", size = "md", className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg" }) {
  const styles = {
    primary: "bg-brand text-brand-contrast shadow-sm shadow-brand/30 hover:bg-brand-dark hover:shadow-md hover:shadow-brand/30 active:translate-y-px",
    secondary: "bg-surface text-charcoal border border-line shadow-card hover:border-ink-muted/40 hover:bg-surface-alt",
    danger: "bg-surface text-brand border border-brand hover:bg-brand-light",
    dark: "bg-ink text-white hover:bg-charcoal",
    outline: "bg-surface text-brand border border-brand hover:bg-brand-light",
    ghost: "text-brand hover:bg-brand-light",
  }[variant];
  const sizes = { sm: "min-h-[32px] px-3 text-xs max-sm:min-h-[44px]", md: "min-h-[40px] px-4 text-sm max-sm:min-h-[44px]", lg: "min-h-[48px] px-6 text-sm tracking-wider uppercase" }[size];
  return <button {...p} className={cx("inline-flex items-center justify-center gap-2 rounded-lg font-semibold transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none", styles, sizes, className)} />;
}

export function Card({ title, label, action, children, className, bodyClass }: { title?: string; label?: string; action?: ReactNode; children: ReactNode; className?: string; bodyClass?: string }) {
  return (
    <section className={cx("fade-in rounded-card border border-line bg-surface shadow-card", className)}>
      {(title || label || action) && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
          {title && <h2 className="text-base font-semibold">{title}</h2>}
          {label && <h2 className="flex items-center gap-2.5 text-xs font-bold uppercase tracking-[0.18em] text-ink"><span aria-hidden className="h-3.5 w-1 rounded-full bg-brand" />{label}</h2>}
          {action}
        </div>
      )}
      <div className={cx("p-5", bodyClass)}>{children}</div>
    </section>
  );
}

export type Tone = "ok" | "warn" | "danger" | "info" | "muted" | "dark" | "brand";
export function Badge({ tone, children, className }: { tone: Tone; children: ReactNode; className?: string }) {
  const t = {
    ok: "bg-ok/10 text-ok border-ok/20", warn: "bg-warn/10 text-warn border-warn/25", danger: "bg-danger/10 text-danger border-danger/25",
    info: "bg-info/10 text-info border-info/20", muted: "bg-line/70 text-ink-muted border-line", dark: "bg-ink text-white border-ink", brand: "bg-brand text-white border-brand",
  }[tone];
  return <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[10.5px] font-bold uppercase tracking-wider", t, className)}>{children}</span>;
}

export type StepStatus = "DONE" | "IN_PROGRESS" | "NOT_STARTED" | "BLOCKED";
const STATUS_TONE: Record<StepStatus, Tone> = { DONE: "ok", IN_PROGRESS: "info", NOT_STARTED: "muted", BLOCKED: "danger" };
export const StatusBadge = ({ status }: { status: StepStatus }) => (
  <Badge tone={STATUS_TONE[status]}>{status === "BLOCKED" && <LockIcon />}{status.replace("_", " ")}</Badge>
);

export const Spinner = ({ label = "Loading…" }: { label?: string }) => (
  <div className="fade-in">
    <p role="status" className="flex items-center justify-center gap-3 pb-3 pt-8 text-sm text-ink-muted">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-line border-t-brand" aria-hidden />{label}
    </p>
    <div aria-hidden className="mx-auto max-w-md space-y-2.5 px-6 pb-8">
      <div className="skeleton h-3 w-full" /><div className="skeleton h-3 w-5/6" /><div className="skeleton h-3 w-2/3" />
    </div>
  </div>
);
export const ErrorBox = ({ message }: { message: string }) => (
  <p role="alert" className="alert-in flex gap-3 rounded-lg border border-brand/15 border-l-4 border-l-brand bg-brand-light px-4 py-3 text-sm text-brand-dark"><AlertIcon className="mt-0.5 shrink-0" /><span>{message}</span></p>
);
export const Notice = ({ children, tone = "ok" }: { children: ReactNode; tone?: "ok" | "warn" | "info" }) => (
  <p role="status" className={cx("slide-down rounded-lg border border-l-4 px-4 py-3 text-sm", tone === "ok" ? "border-ok/20 border-l-ok bg-ok/10 text-ok" : tone === "warn" ? "border-warn/20 border-l-warn bg-warn/10 text-warn" : "border-info/20 border-l-info bg-info/10 text-info")}>{children}</p>
);
export const EmptyState = ({ children, icon }: { children: ReactNode; icon?: ReactNode }) => (
  <div className="fade-in flex flex-col items-center gap-3 rounded-card border border-dashed border-ink-muted/30 bg-surface-alt/50 px-6 py-10 text-center text-sm text-ink-muted">
    {icon && <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-brand-light text-brand">{icon}</span>}
    <div>{children}</div>
  </div>
);

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block text-sm">
      <span className="label mb-1.5 block">{label}</span>{children}
      {hint && <span className="mt-1 block text-xs text-ink-muted">{hint}</span>}
    </label>
  );
}
export const inputCls = "w-full rounded-lg border border-line bg-surface px-3.5 py-2.5 text-base sm:text-sm text-charcoal shadow-[inset_0_1px_0_rgb(17_17_17/0.02)] transition-colors placeholder:text-ink-muted/70 hover:border-ink-muted/40 focus:border-brand focus:outline-none focus:ring-4 focus:ring-brand/25 disabled:bg-surface-alt";

export function ProgressBar({ value }: { value: number }) {
  return (
    <div role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100} className="h-2 w-full overflow-hidden rounded-full bg-line/80">
      <div className="grow-x h-full rounded-full bg-brand-gradient" style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

/** Title row of every admin step screen: title, "STEP n OF 7", state badge, actions (Back + one primary). */
export function PageHeader({ title, step, state, sub, children }: { title: string; step?: number; state?: ReactNode; sub?: string; children?: ReactNode }) {
  return (
    <div className="rise relative mb-6 overflow-hidden rounded-card border border-line bg-surface px-5 py-5 shadow-card sm:px-6"><span aria-hidden className="absolute inset-y-0 left-0 w-1 bg-brand-gradient" />
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-[26px] font-semibold leading-tight tracking-tight sm:text-[28px]">{title}</h1>
          {step && <span className="rounded-full border border-brand/20 bg-brand-light px-3 py-1 text-[10.5px] font-bold uppercase tracking-wider text-brand-dark">Step {step} of 7</span>}
          {state}
          {sub && <p className="w-full text-xs font-semibold uppercase tracking-[0.14em] text-ink-muted">{sub}</p>}
        </div>
        {children && <div className="flex flex-wrap items-center gap-3">{children}</div>}
      </div>
    </div>
  );
}

/** Counts up to a numeric value (also "1,234" strings) on first show; any other value is rendered as is. Instant when motion is reduced. */
function CountUp({ value }: { value: ReactNode }) {
  const raw = typeof value === "number" ? value : typeof value === "string" && /^\d[\d,]*$/.test(value) ? Number(value.replace(/,/g, "")) : null;
  const instant = typeof window === "undefined" || typeof window.matchMedia !== "function" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const [n, setN] = useState<number | null>(raw === null || instant ? raw : 0);
  const shown = useRef(false);
  useEffect(() => {
    if (raw === null) { setN(null); return; }
    if (instant || shown.current) { setN(raw); return; }
    shown.current = true;
    let id = 0; const t0 = performance.now(), dur = 900;
    const tick = (t: number) => { const p = Math.min(1, (t - t0) / dur); setN(Math.round(raw * (1 - Math.pow(1 - p, 4)))); if (p < 1) id = requestAnimationFrame(tick); };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [raw, instant]);
  if (n === null) return <>{value}</>;
  return <>{typeof value === "string" ? n.toLocaleString() : n}</>;
}

export function StatCard({ label, value, unit, tone, icon }: { label: string; value: ReactNode; unit?: string; tone?: "warn" | "danger" | "ok"; icon?: ReactNode }) {
  return (
    <div className={cx("lift flex items-center gap-4 rounded-card border border-line bg-surface p-5 shadow-card", tone === "warn" && "border-l-4 border-l-warn", tone === "danger" && "border-l-4 border-l-brand")}>
      {icon && <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-brand-light text-brand">{icon}</span>}
      <div>
        <p className={cx("label", tone === "warn" && "!text-warn", tone === "danger" && "!text-brand")}>{label}</p>
        <p className={cx("mt-1 text-[28px] font-bold leading-none tabular-nums", tone === "warn" ? "text-warn" : tone === "danger" ? "text-brand" : tone === "ok" ? "text-ok" : "text-ink")}>
          <CountUp value={value} />{unit && <span className="ml-1.5 text-xs font-medium text-ink-muted">{unit}</span>}
        </p>
      </div>
    </div>
  );
}

/** Horizontal stepper (Upload -> Validate -> Fix errors -> Confirm). */
export function Stepper({ steps, current }: { steps: string[]; current: number }) {
  return (
    <ol className="mb-6 flex flex-wrap items-center justify-center gap-y-3 border-b border-line pb-6" aria-label="Progress">
      {steps.map((s, i) => {
        const done = i < current, active = i === current;
        return (
          <li key={s} className="flex items-center" aria-current={active ? "step" : undefined}>
            <span className={cx("flex h-7 w-7 items-center justify-center rounded-full border text-xs font-semibold", active ? "border-brand bg-brand text-white ring-4 ring-brand/15" : done ? "border-ok bg-ok/10 text-ok" : "border-line bg-surface text-ink-muted")}>{done ? <span className="pop-in flex"><CheckIcon /></span> : i + 1}</span>
            <span className={cx("ml-3 text-xs font-bold uppercase tracking-[0.14em]", active ? "text-brand" : done ? "text-ok" : "text-ink-muted")}>{s}</span>
            {i < steps.length - 1 && <span className={cx("mx-4 hidden h-0.5 w-16 rounded-full sm:block lg:w-28", i < current ? "bg-ok/50" : "bg-line")} />}
          </li>
        );
      })}
    </ol>
  );
}

/** Collapsible "advanced" panel (Advanced technical settings, Fine-tune seating algorithm, …). */
export function Disclosure({ title, icon, children, defaultOpen = false }: { title: string; icon?: ReactNode; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <section className="overflow-hidden rounded-card border border-line bg-surface shadow-card">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)} className="flex w-full items-center justify-between gap-3 px-5 py-4 text-left transition-colors hover:bg-surface-alt">
        <span className="flex items-center gap-3 text-xs font-semibold uppercase tracking-[0.18em] text-ink-muted">{icon}{title}</span>
        <ChevronIcon className={cx("text-ink-muted transition-transform", open && "rotate-180")} />
      </button>
      {open && <div id={id} className="slide-down border-t border-line p-5">{children}</div>}
    </section>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange, label }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-7 overflow-x-auto border-b border-line">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cx("relative whitespace-nowrap py-3 text-xs font-bold uppercase tracking-[0.14em] focus-visible:-outline-offset-2 max-sm:min-h-[44px] transition-colors duration-200 after:absolute after:inset-x-0 after:bottom-0 after:h-[3px] after:origin-left after:rounded-t after:bg-brand after:transition-transform after:duration-300 after:ease-out", value === t.id ? "text-brand-dark after:scale-x-100" : "text-ink-muted after:scale-x-0 hover:text-charcoal")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={cx("relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors disabled:opacity-40", checked ? "bg-brand" : "bg-line")}>
      <span className={cx("inline-block h-4 w-4 rounded-full bg-white shadow transition-transform", checked ? "translate-x-[18px]" : "translate-x-0.5")} />
    </button>
  );
}

/** Centred modal for small forms. Escape closes it. */
export function Modal({ title, children, onClose }: { title: string; children: ReactNode; onClose?: () => void }) {
  const id = useId();
  useEffect(() => {
    if (!onClose) return;
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center fade-in bg-ink/40 p-0 sm:items-center sm:p-4 backdrop-blur-sm">
      <div role="dialog" aria-modal="true" aria-labelledby={id} className="pop-in max-h-[88dvh] w-full max-w-md overflow-y-auto rounded-t-2xl rounded-b-none border-t-4 border-t-brand bg-surface p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-pop sm:max-h-[90vh] sm:rounded-2xl sm:p-6 sm:pb-6">
        <h2 id={id} className="mb-4 text-lg font-semibold">{title}</h2>
        {children}
      </div>
    </div>
  );
}

/** Progress modal for compute-heavy background jobs: spinner + deterministic progress from the job's status. */
export function JobModal({ title, text, progress }: { title: string; text: string; progress: number }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-page/80 p-4 backdrop-blur-sm">
      <div role="dialog" aria-modal="true" aria-label={title} className="pop-in w-full max-w-sm rounded-2xl border-t-4 border-t-brand bg-surface p-8 text-center shadow-pop">
        <span className="mx-auto mb-5 block h-14 w-14 animate-spin rounded-full border-[3px] border-line border-t-brand" aria-hidden />
        <h2 className="text-lg font-semibold">{title}</h2>
        <p className="mx-auto mt-1 max-w-[16rem] text-sm text-ink-muted">{text}</p>
        <div className="mt-6"><ProgressBar value={progress} /></div>
        <p role="status" className="mt-2 text-[10.5px] font-bold uppercase tracking-[0.16em] text-ink-muted">{progress}% done</p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- icons (inline SVG, currentColor)
const I = ({ d, className, size = 16 }: { d: string; className?: string; size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
    <path d={d} />
  </svg>
);
type IP = { className?: string };
export const CheckIcon = (p: IP) => <I {...p} size={14} d="M20 6 9 17l-5-5" />;
export const LockIcon = (p: IP) => <I {...p} size={11} d="M7 11V7a5 5 0 0 1 10 0v4M5 11h14v10H5z" />;
export const AlertIcon = (p: IP) => <I {...p} d="M12 9v4m0 4h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />;
export const ChevronIcon = (p: IP) => <I {...p} d="m6 9 6 6 6-6" />;
export const DownloadIcon = (p: IP) => <I {...p} d="M12 3v12m0 0 4-4m-4 4-4-4M4 21h16" />;
export const UploadIcon = (p: IP) => <I {...p} size={22} d="M12 16V4m0 0-4 4m4-4 4 4M4 20h16" />;
export const EditIcon = (p: IP) => <I {...p} d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />;
export const TrashIcon = (p: IP) => <I {...p} d="M3 6h18M8 6V4h8v2m-9 0 1 14h8l1-14" />;
export const PlusIcon = (p: IP) => <I {...p} d="M12 5v14M5 12h14" />;
export const LogoutIcon = (p: IP) => <I {...p} size={18} d="M12 2v10M5.6 6.6a8 8 0 1 0 12.8 0" />;
export const UserIcon = (p: IP) => <I {...p} size={18} d="M20 21a8 8 0 0 0-16 0M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z" />;
export const SlidersIcon = (p: IP) => <I {...p} d="M4 21v-7m0-4V3m8 18v-9m0-4V3m8 18v-5m0-4V3M1 14h6m2-6h6m2 8h6" />;
export const HistoryIcon = (p: IP) => <I {...p} d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 3" />;
export const ArrowIcon = (p: IP) => <I {...p} d="M5 12h14m-6-6 6 6-6 6" />;
export const BackIcon = (p: IP) => <I {...p} d="M19 12H5m6 6-6-6 6-6" />;
export const CalendarIcon = (p: IP) => <I {...p} d="M8 2v4m8-4v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z" />;
export const UsersIcon = (p: IP) => <I {...p} size={20} d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z" />;
export const BookIcon = (p: IP) => <I {...p} size={20} d="M2 4h7a3 3 0 0 1 3 3v14a2 2 0 0 0-2-2H2zm20 0h-7a3 3 0 0 0-3 3v14a2 2 0 0 1 2-2h8z" />;
export const BuildingIcon = (p: IP) => <I {...p} size={20} d="M3 21h18M5 21V7l7-4 7 4v14M9 21v-6h6v6M9 10h.01M15 10h.01" />;
export const SearchIcon = (p: IP) => <I {...p} d="m21 21-4.3-4.3M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z" />;
export const PrintIcon = (p: IP) => <I {...p} d="M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v8H6z" />;
export const PinIcon = (p: IP) => <I {...p} size={14} d="M12 22s7-7.5 7-13a7 7 0 1 0-14 0c0 5.5 7 13 7 13zm0-10a3 3 0 1 0 0-6 3 3 0 0 0 0 6z" />;
export const ShieldIcon = (p: IP) => <I {...p} size={26} d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zm-3-10 2 2 4-4" />;
export const DatabaseIcon = (p: IP) => <I {...p} size={22} d="M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zm0 0v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" />;
export const BellIcon = (p: IP) => <I {...p} size={20} d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0" />;
