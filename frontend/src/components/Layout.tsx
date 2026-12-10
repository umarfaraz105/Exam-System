import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useCycle } from "../cycle/CycleContext";
import { Footer, Logo } from "./Brand";
import { ArrowIcon, Badge, CalendarIcon, LogoutIcon, cx } from "./ui";
import { NotificationBell } from "./NotificationBell";
import { PWAInstallPrompt } from "./PWAInstallPrompt";

/** Admin workflow order; used by the nav and by the "next step" button. */
export const ADMIN_NAV = [
  { to: "/admin", label: "Dashboard" },
  { to: "/admin/registration", label: "Registration" },
  { to: "/admin/review", label: "Review" },
  { to: "/admin/rules", label: "Rules" },
  { to: "/admin/timetable", label: "Timetable" },
  { to: "/admin/rooms", label: "Rooms" },
  { to: "/admin/seating", label: "Seating" },
  { to: "/admin/duty", label: "Duty" },
  { to: "/admin/reports", label: "Reports" },
  { to: "/admin/exchanges", label: "Exchanges" },
  { to: "/admin/orders", label: "Orders" },
  { to: "/admin/cycles", label: "Cycles" },
  { to: "/admin/notifications", label: "Notifications" },
  { to: "/admin/setup", label: "Setup" },
];

/** Principal navigation: monitoring, reporting, approvals only (no operational tasks). */
export const PRINCIPAL_NAV = [
  { to: "/admin", label: "Dashboard" },
  { to: "/admin/reports", label: "Reports" },
  { to: "/admin/exchanges", label: "Swaps" },
  { to: "/admin/notifications", label: "Notifications" },
  { to: "/admin/cycles", label: "Cycles" },
];

const LAST_STEP = 7; // Registration (1) .. Duty (7) are the workflow steps that get a "next step" button

function CycleSelect({ compact }: { compact?: boolean }) {
  const { user } = useAuth();
  const { currentCycle, cycles, setCycleById } = useCycle();
  
  const isAdmin = user?.role === "ADMIN";
  
  return (
    <label className={cx("items-center gap-2", compact ? "flex" : "hidden md:flex")}>
      <span className="sr-only">Exam cycle (academic year)</span>
      <span aria-hidden className="text-ink-muted">
        <CalendarIcon />
      </span>
      <select
        value={currentCycle?.id || ""}
        onChange={(e) => {
          const id = parseInt(e.target.value, 10);
          if (!isNaN(id)) {
            setCycleById(id);
          }
        }}
        className="rounded-lg border border-line bg-surface-alt py-1.5 pl-3 pr-8 text-sm font-semibold text-charcoal transition-colors hover:border-ink-muted/40 focus:border-brand focus:outline-none focus:ring-4 focus:ring-brand/25"
      >
        {cycles.map((c) => {
          // Show: "2026-27 - Even term (OPEN)" or "2026-27 - Odd term (ARCHIVED)"
          const termLabel = c.term ? ` - ${c.term} term` : "";
          const statusLabel = isAdmin && c.status ? ` (${c.status})` : "";
          return (
            <option key={c.id} value={c.id}>
              {c.academic_year}{termLabel}{statusLabel}
            </option>
          );
        })}
      </select>
      {isAdmin && currentCycle && currentCycle.status !== "OPEN" && (
        <Badge tone={currentCycle.status === "CLOSED" ? "warn" : "muted"}>
          {currentCycle.status}
        </Badge>
      )}
    </label>
  );
}

const TITLES = /^(dr|prof|mr|mrs|ms|shri|smt)\.?$/i;
const initials = (name: string) => name.split(/\s+/).filter((p) => p && !TITLES.test(p)).slice(0, 2).map((p) => p[0]!.toUpperCase()).join("") || "U";

/** Round monogram avatar in the KLE red gradient. */
function Avatar({ name }: { name: string }) {
  return (
    <span aria-hidden className={cx("flex h-9 w-9 shrink-0 select-none items-center justify-center rounded-full text-[12px] font-bold tracking-wide text-white shadow-sm ring-2 ring-white",
      "bg-brand-gradient")}>{initials(name)}</span>
  );
}

/** Thin KLE red strip that tops every signed-in screen. */
const BrandStrip = () => <div aria-hidden className="h-1 w-full bg-brand-gradient" />;

/** Admin shell: red top strip, brand header with cycle selector, workflow tabs, footer, next-step button. */
export function AdminLayout() {
  const { user, logout } = useAuth();
  const { currentCycle } = useCycle();
  const loc = useLocation();
  if (!user) return null;

  const isPrincipal = user.is_principal;
  const NAV = isPrincipal ? PRINCIPAL_NAV : ADMIN_NAV;

  const isCycleOpen = !currentCycle || currentCycle.status === "OPEN";

  // Workflow steps that should be disabled when cycle is not OPEN
  const WORKFLOW_STEPS = new Set([
    "/admin/registration", "/admin/review", "/admin/rules",
    "/admin/timetable", "/admin/rooms", "/admin/seating", "/admin/duty",
  ]);

  const i = ADMIN_NAV.findIndex((n) => n.to === loc.pathname);
  const next = !isPrincipal && isCycleOpen && i >= 1 && i <= LAST_STEP ? ADMIN_NAV[i + 1] : null;
  return (
    <div className="flex min-h-screen w-full min-w-0 flex-col">
      <BrandStrip />
      <div key={loc.pathname} aria-hidden className="route-bar pointer-events-none fixed inset-x-0 top-0 z-50 h-[3px] bg-brand-dark" />
      <header className="sticky top-0 z-30 w-full min-w-0 border-b border-line bg-surface/95 shadow-card backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-3">
            <Logo />
            <div className="leading-tight">
              <p className="text-[15px] font-semibold text-ink">KLE Technological University</p>
              <p className="hidden text-[10px] font-semibold uppercase tracking-[0.18em] text-brand sm:block">Exam management system</p>
            </div>
            <span className="mx-3 hidden h-8 w-px bg-line md:block" />
            <CycleSelect />
          </div>
          <div className="flex items-center gap-3">
            <div className="hidden text-right leading-tight sm:block">
              <p className="text-xs font-bold uppercase text-ink">{user.name}</p>
              <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-muted">{user.is_principal ? "Principal" : "Exam section admin"}</p>
            </div>
            <Avatar name={user.name} />
            <NotificationBell />
            <button onClick={logout} aria-label="Log out" title="Log out" className="rounded-lg p-2 text-ink-muted transition-colors hover:bg-brand-light hover:text-brand max-sm:p-3"><LogoutIcon /></button>
          </div>
        </div>
        <div className="border-t border-line px-4 py-2 md:hidden"><CycleSelect compact /></div>
        <nav aria-label="Main" className="border-t border-line bg-surface overflow-x-auto">
          <div className="mx-auto flex w-max min-w-full max-w-7xl gap-1 px-3 sm:px-5 lg:w-auto">
            {NAV.map((n) => {
              const isWorkflowStep = WORKFLOW_STEPS.has(n.to);
              const isDisabled = isWorkflowStep && !isCycleOpen;
              if (isDisabled) {
                return (
                  <span
                    key={n.to}
                    title={`${n.label} — cycle is ${currentCycle?.status?.toLowerCase()}`}
                    className="relative cursor-not-allowed whitespace-nowrap px-3 py-3 text-[11.5px] font-bold uppercase tracking-[0.14em] text-ink-muted/40 max-sm:min-h-[44px]"
                  >
                    {n.label}
                  </span>
                );
              }
              return (
                <NavLink key={n.to} to={n.to} end
                  className={({ isActive }) => cx("relative whitespace-nowrap px-3 py-3 text-[11.5px] font-bold uppercase tracking-[0.14em] focus-visible:-outline-offset-2 max-sm:min-h-[44px] transition-colors duration-200 after:absolute after:inset-x-0 after:bottom-0 after:h-[3px] after:origin-left after:rounded-t after:bg-brand after:transition-transform after:duration-300 after:ease-out",
                    isActive ? "text-brand-dark after:scale-x-100" : "text-ink-muted after:scale-x-0 hover:text-charcoal hover:after:scale-x-50 hover:after:bg-ink-muted/40")}>
                  {n.label}
                </NavLink>
              );
            })}
          </div>
        </nav>
      </header>
      <main key={loc.pathname} className="fade-in mx-auto w-full min-w-0 max-w-7xl flex-1 space-y-6 px-4 py-6 sm:px-6"><Outlet /><Footer boxed={loc.pathname === "/admin"} /></main>
      {next && (
        <Link to={next.to} aria-label={`Next step: ${next.label}`} title={`Next: ${next.label}`}
          className="group no-print fade-in fixed bottom-4 right-4 flex h-14 w-14 sm:bottom-6 sm:right-6 items-center justify-center rounded-full bg-brand-gradient text-white shadow-pop transition-transform hover:scale-105 active:scale-95">
          <span className="transition-transform duration-200 group-hover:translate-x-1"><ArrowIcon /></span>
        </Link>
      )}
      <PWAInstallPrompt />
    </div>
  );
}

const PORTAL_NAME = { STUDENT: "Student portal", FACULTY: "Faculty portal", STAFF: "Staff portal", ADMIN: "Admin" } as const;

/** Role portal shell (student / faculty / HOD / staff): same KLE red strip and header, footer. */
export function PortalLayout() {
  const { user, logout } = useAuth();
  const loc = useLocation();
  if (!user) return null;
  const hod = loc.pathname.startsWith("/hod");
  const sub = user.role === "STUDENT" ? user.srn ?? user.usn ?? "" : user.role === "STAFF" ? "Exam office" : user.department ? `Dept: ${user.department}` : "";
  return (
    <div className="flex min-h-screen w-full min-w-0 flex-col bg-page">
      <BrandStrip />
      <header className="sticky top-0 z-30 w-full min-w-0 border-b border-line bg-surface/95 shadow-card backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-3">
            <Logo />
            <span className="mx-1 hidden h-8 w-px bg-line sm:block" />
            <div className="leading-tight">
              <p className="text-[15px] font-semibold text-ink">{hod ? "HOD portal" : PORTAL_NAME[user.role]}</p>
              <p className="hidden text-[10px] font-semibold uppercase tracking-[0.18em] text-brand sm:block">ExamGuard · ESA</p>
            </div>
            {user.role === "FACULTY" && user.is_hod && (
              <NavLink to={hod ? "/faculty" : "/hod"} className="ml-2 inline-flex items-center rounded-full border border-line px-3 py-1 text-xs font-semibold max-sm:min-h-[44px] text-ink transition-colors hover:border-brand/40 hover:bg-brand-light hover:text-brand-dark">
                {hod ? "My duties" : "HOD view"}
              </NavLink>
            )}
          </div>
          <div className="flex items-center gap-3">
            <div className="hidden text-right leading-tight sm:block">
              <p className="text-sm font-semibold text-ink">{user.name}</p>
              <p className="text-[11px] text-ink-muted">{sub}</p>
            </div>
            <Avatar name={user.name} />
            <NotificationBell />
            <button onClick={logout} aria-label="Log out" title="Log out" className="rounded-lg p-2 text-ink-muted transition-colors hover:bg-brand-light hover:text-brand max-sm:p-3"><LogoutIcon /></button>
          </div>
        </div>
      </header>
      <main key={loc.pathname} className="fade-in mx-auto w-full min-w-0 max-w-7xl flex-1 space-y-6 px-4 py-6 sm:px-6"><Outlet /><Footer /></main>
      <PWAInstallPrompt />
    </div>
  );
}
