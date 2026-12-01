import { useState } from "react";
import { cx } from "./ui";

/** Official KLE Tech logo (public/brand/kle-logo.png). `tone` is kept for call-site compatibility; the logo is always the same. */
export function Logo({ size = "md", className }: { size?: "sm" | "md" | "lg"; className?: string }) {
  return (
    <img src="/brand/kle-logo.png" alt="KLE Technological University logo" draggable={false}
      className={cx("shrink-0 object-contain", size === "lg" ? "h-24 w-auto" : size === "sm" ? "h-8 w-auto" : "h-11 w-auto", className)} />
  );
}

/**
 * ExamGuard product mark. Loads /brand/examguard-logo.png; until that file exists (or if it fails to load) a plain text
 * wordmark is shown instead. (Vite's dev server answers a missing file with index.html and HTTP 200, so `onLoad` also checks naturalWidth.) Never draw or generate a logo here: dropping the real PNG into public/brand is the only change needed.
 */
export function ExamGuardMark({ size = "md", className }: { size?: "sm" | "md" | "lg"; className?: string }) {
  const [missing, setMissing] = useState(false);
  if (missing) {
    return (
      <span className={cx("inline-block max-w-full break-words font-bold tracking-tight text-brand", size === "lg" ? "text-4xl" : size === "sm" ? "text-lg" : "text-2xl", className)}>
        ExamGuard
      </span>
    );
  }
  return (
    <img src="/brand/examguard-logo.png" alt="ExamGuard" draggable={false} onError={() => setMissing(true)} onLoad={(e) => { if (e.currentTarget.naturalWidth === 0) setMissing(true); }}
      className={cx("block h-auto max-w-full object-contain", size === "lg" ? "max-h-20" : size === "sm" ? "max-h-8" : "max-h-12", className)} />
  );
}

export function Footer({ boxed = false }: { boxed?: boolean }) {
  return (
    <footer className={cx("mt-10 text-center", boxed ? "rounded-card border border-line bg-surface px-4 py-8 shadow-card" : "border-t border-line pt-6 pb-8")}>
      <Logo size="sm" className="mx-auto mb-3" />
      <p className={cx("text-sm", boxed ? "font-semibold text-ink" : "text-ink-muted")}>KLE Technological University’s Dr. M. S. Sheshgiri Campus</p>
      <p className="mt-1.5 flex items-center justify-center gap-2 text-[10.5px] font-semibold uppercase tracking-[0.3em] text-ink-muted"><span aria-hidden className="h-px w-6 bg-brand/40" />Powered by ExamGuard<span aria-hidden className="h-px w-6 bg-brand/40" /></p>
    </footer>
  );
}
