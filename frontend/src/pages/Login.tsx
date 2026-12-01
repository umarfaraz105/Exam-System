import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { ApiError, errorText } from "../api/client";
import { homeFor, useAuth, type Portal } from "../auth/AuthContext";
import { ExamGuardMark, Logo } from "../components/Brand";
import { AlertIcon, cx } from "../components/ui";

// ─────────────────────────────────────────────────────────────────────────────
// SVG icon primitives
// ─────────────────────────────────────────────────────────────────────────────
const svg = {
  width: 18, height: 18, viewBox: "0 0 24 24", fill: "none",
  stroke: "currentColor", strokeWidth: 1.7,
  strokeLinecap: "round" as const, strokeLinejoin: "round" as const,
  "aria-hidden": true,
} as const;

const MailIcon    = () => <svg {...svg}><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3 7 9 6 9-6" /></svg>;
const PadlockIcon = () => <svg {...svg}><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></svg>;
const EyeIcon     = ({ off }: { off?: boolean }) => (
  <svg {...svg}><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" /><circle cx="12" cy="12" r="3" />{off && <path d="M4 4l16 16" />}</svg>
);
const IdIcon      = () => <svg {...svg}><rect x="3" y="4" width="18" height="16" rx="2" /><circle cx="9" cy="11" r="2.2" /><path d="M5.5 17c.6-1.7 2-2.5 3.5-2.5s2.9.8 3.5 2.5M15 9.5h3M15 13h3" /></svg>;
const ArrowRight  = () => <svg {...svg} width={16} height={16}><path d="M5 12h14m-6-6 6 6-6 6" /></svg>;

// Role icons — slightly larger for the role card grid
const svgRole = { ...svg, width: 20, height: 20 };
const BriefcaseIcon = () => <svg {...svgRole}><rect x="3" y="7" width="18" height="13" rx="2" /><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M3 13h18" /></svg>;
const PersonIcon    = () => <svg {...svgRole}><circle cx="12" cy="8" r="3.5" /><path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5" /></svg>;
const BoardIcon     = () => <svg {...svgRole}><rect x="3" y="4" width="18" height="12" rx="1.5" /><path d="M8 20l4-4 4 4M12 16v4" /></svg>;
const CapIcon       = () => <svg {...svgRole}><path d="m2 9 10-5 10 5-10 5z" /><path d="M6 11.5V16c0 1.4 2.7 3 6 3s6-1.6 6-3v-4.5M22 9v6" /></svg>;
const FeatIcon      = ({ d }: { d: string }) => <svg {...svg} width={20} height={20}><path d={d} /></svg>;

// ─────────────────────────────────────────────────────────────────────────────
// Static data
// ─────────────────────────────────────────────────────────────────────────────
const ROLES: { id: Portal; label: string; icon: JSX.Element }[] = [
  { id: "staff",   label: "Staff",   icon: <BriefcaseIcon /> },
  { id: "hod",     label: "HOD",     icon: <PersonIcon /> },
  { id: "faculty", label: "Faculty", icon: <BoardIcon /> },
  { id: "student", label: "Student", icon: <CapIcon /> },
];

const FEATURES = [
  { t: "Timetables",          d: "M8 2v4m8-4v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z" },
  { t: "Seating plans",       d: "M4 20v-6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v6M6 12V8a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v4M4 20h16" },
  { t: "Hall tickets",        d: "M3 9a2 2 0 0 0 0 6v3h18v-3a2 2 0 0 1 0-6V6H3zM9 6v12" },
  { t: "Invigilation duties", d: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zm-3-10 2 2 4-4" },
];

const COLLEGE_DOMAIN = /@(kletech\.ac\.in|klet\.edu\.in|demo\.edu)$/i;

// ─────────────────────────────────────────────────────────────────────────────
// Helpers
// ─────────────────────────────────────────────────────────────────────────────

/** Trim always; upper-case a student registration number (never an email). */
export function normaliseId(raw: string, portal: Portal): string {
  const v = raw.trim();
  return portal === "student" && !v.includes("@") ? v.toUpperCase() : v;
}

const FIELD_TEXT = {
  student: { label: "SRN",                  placeholder: "e.g. 02FE24BCS001",                      subtitle: "Sign in with your SRN and password." },
  staff:   { label: "College email",         placeholder: "name@kletech.ac.in",                     subtitle: "Sign in with your KLE Tech email and password." },
  none:    { label: "College email or SRN",  placeholder: "e.g. 02FE24BCS001 or name@kletech.ac.in", subtitle: "Sign in with your KLE Tech email or SRN and password." },
} as const;
const fieldText = (portal: Portal | null) =>
  portal === "student" ? FIELD_TEXT.student : portal ? FIELD_TEXT.staff : FIELD_TEXT.none;

// ─────────────────────────────────────────────────────────────────────────────
// Hook
// ─────────────────────────────────────────────────────────────────────────────
function useLogin(portal: Portal | null) {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const [error, setError] = useState<{ text: string; locked: boolean } | null>(null);
  const [busy,  setBusy]  = useState(false);

  async function submit(id: string, password: string) {
    if (!portal) { setError({ text: "Choose who you are signing in as.", locked: false }); return; }
    setBusy(true); setError(null);
    try { nav(await login(normaliseId(id, portal), password, portal), { replace: true }); }
    catch (e) { setError({ text: errorText(e), locked: e instanceof ApiError && e.status === 423 }); }
    finally { setBusy(false); }
  }
  return { user, errorVal: error, busy, submit };
}

// ─────────────────────────────────────────────────────────────────────────────
// Shared micro-components
// ─────────────────────────────────────────────────────────────────────────────

function ErrorBanner({ text, locked }: { text: string; locked: boolean }) {
  return (
    <div role="alert" className="alert-in flex gap-3 rounded-lg border border-brand/15 border-l-4 border-l-brand bg-brand-light px-4 py-3 text-brand-dark">
      <AlertIcon className="mt-0.5 shrink-0" />
      <div className="text-xs">
        <p className="font-bold uppercase tracking-wide">{locked ? "Account locked" : "Sign-in failed"}</p>
        <p className="mt-0.5">{text}</p>
      </div>
    </div>
  );
}

function IconField({ invalid, children }: { invalid?: boolean; children: React.ReactNode }) {
  return (
    <div className={cx(
      "flex items-center gap-3 rounded-lg border bg-surface px-3.5 text-ink-muted",
      "transition-all hover:border-ink-muted/40 focus-within:text-brand focus-within:ring-4 focus-within:ring-brand/10",
      invalid ? "border-brand" : "border-line focus-within:border-brand",
    )}>
      {children}
    </div>
  );
}

// Shared class strings
const bare      = "min-w-0 flex-1 bg-transparent py-3 text-sm text-charcoal placeholder:text-ink-muted/70 focus:outline-none";
const submitCls = "group flex w-full items-center justify-center gap-2 rounded-lg bg-brand-gradient py-3.5 text-sm font-bold uppercase tracking-wider text-white shadow-md shadow-brand/30 transition-all hover:shadow-lg hover:shadow-brand/40 active:translate-y-px disabled:opacity-60 disabled:shadow-none";

// ─────────────────────────────────────────────────────────────────────────────
// Desktop split-screen shell (unchanged)
// ─────────────────────────────────────────────────────────────────────────────
function SplitShell({
  children, route,
  title   = "Welcome to ExamGuard",
  tagline = "Examination Management (ESA)",
}: {
  children: React.ReactNode;
  route?:   string;
  title?:   string;
  tagline?: string;
}) {
  return (
    <div className="grid grid-cols-1 min-h-screen lg:grid-cols-[52fr_48fr]">
      {/* Left — campus photo + welcome copy */}
      <section className="relative flex flex-col overflow-hidden bg-brand-deep px-6 py-8 text-white sm:px-10 lg:px-14 lg:py-10">
        <img src="/brand/campus.jpg" alt="" aria-hidden
          className="fade-in absolute inset-0 h-full w-full object-cover object-[25%_85%]" />
        <div aria-hidden className="absolute inset-0 bg-[linear-gradient(160deg,rgba(62,4,18,0.95)_0%,rgba(158,11,35,0.74)_50%,rgba(52,4,16,0.94)_100%)]" />
        <div aria-hidden className="absolute -left-24 top-1/3 h-72 w-72 rounded-full border border-white/10" />
        <div aria-hidden className="absolute -left-12 top-[38%] h-72 w-72 rounded-full border border-white/10" />
        {/* KLE logo pinned to the top-left corner of the desktop panel */}
        <Logo size="lg" className="absolute left-8 top-8 z-10 !h-20 w-auto rounded-xl shadow-pop xl:left-12 xl:top-10" />
        <div className="enter-left relative flex flex-1 flex-col lg:pt-44">
          <h1 className="mt-8 text-3xl font-bold leading-tight tracking-tight text-white sm:text-4xl lg:mt-0">
            KLE Technological University,
          </h1>
          <p className="mt-3 text-lg text-white/90 sm:text-xl">Dr. M. S. Sheshgiri Campus, Belagavi</p>
          <div className="mt-auto hidden pt-16 lg:block">
            <span className="block h-1 w-20 rounded bg-white" />
            <p className="mt-5 text-sm font-bold uppercase tracking-[0.2em] text-white/80">{title}</p>
            <p className="mt-2 text-2xl font-semibold">{tagline}</p>
            <p className="mt-3 max-w-xl text-base leading-relaxed text-white/85">
              Timetables, seating plans, hall tickets and invigilation duties for internal and
              end-semester examinations, in one place.
            </p>
            <ul className="stagger mt-7 grid max-w-xl grid-cols-1 gap-3 sm:grid-cols-2">
              {FEATURES.map((f) => (
                <li key={f.t} className="flex items-center gap-3 rounded-xl border border-white/15 bg-white/10 px-4 py-3 text-sm font-semibold backdrop-blur-sm">
                  <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-white/15">
                    <FeatIcon d={f.d} />
                  </span>
                  {f.t}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* Right — red panel + white card */}
      <section className="relative flex flex-col items-center justify-center overflow-hidden bg-brand-gradient px-4 py-10 sm:px-8">
        <div aria-hidden className="absolute -right-48 -top-48 h-[640px] w-[640px] rounded-full bg-brand-dark/40 blur-3xl" />
        <div aria-hidden className="absolute -bottom-56 -left-40 h-[560px] w-[560px] rounded-full bg-black/15 blur-3xl" />
        <div className="enter-right relative w-full max-w-[520px]">
          <div className="rounded-2xl bg-surface px-7 py-9 shadow-pop sm:px-10">
            {route && (
              <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-line bg-surface-alt px-3 py-1 text-[10px] font-bold uppercase tracking-[0.18em] text-ink-muted">
                Route: {route}
              </p>
            )}
            {children}
          </div>
          <p className="mt-7 text-center text-[12px] font-bold uppercase leading-relaxed tracking-[0.12em] text-white/90">
            KLE Technological University's<br />
            Dr. M. S. Sheshgiri Campus<br />
            <span className="text-white/70">Powered by ExamGuard</span>
          </p>
        </div>
      </section>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Mobile hero — shared between Login and AdminLogin
// ─────────────────────────────────────────────────────────────────────────────
function MobileHero({ showWelcome = false }: { showWelcome?: boolean }) {
  return (
    <div className={cx("relative w-full min-w-0 flex-shrink-0 overflow-hidden md:min-h-[46vh]", showWelcome ? "min-h-[52vh]" : "min-h-[42vh]")}>
      {/* campus photo */}
      <img
        src="/brand/campus.jpg" alt="" aria-hidden
        className="absolute inset-0 h-full w-full object-cover object-[25%_85%]"
      />
      {/* dark overlay */}
      <div
        aria-hidden
        className="absolute inset-0 bg-[linear-gradient(160deg,rgba(62,4,18,0.93)_0%,rgba(158,11,35,0.68)_55%,rgba(52,4,16,0.90)_100%)]"
      />
      {/* decorative concentric circles top-right */}
      <div aria-hidden className="absolute -right-14 -top-14 h-52 w-52 rounded-full border border-white/10" />
      <div aria-hidden className="absolute -right-6  top-3   h-52 w-52 rounded-full border border-white/10" />

      {/* content */}
      <div className="relative flex h-full flex-col px-5 py-6 [min-height:inherit]">
        {/* top row: logo + hamburger placeholder (space-between) */}
        <div className="flex items-start justify-between">
          <Logo size="sm" className="rounded-lg shadow-pop !h-[52px] !w-auto" />
        </div>

        {/* university name */}
        <div className="mt-auto">
          <h1 className="text-[22px] font-bold leading-snug tracking-tight text-white xs:text-2xl">
            KLE Technological<br />University,
          </h1>
          <p className="mt-1.5 text-[13px] text-white/85">
            Dr. M. S. Sheshgiri Campus, Belagavi
          </p>
          <span aria-hidden className="mt-3 block h-[3px] w-10 rounded-full bg-white/70" />

          {/* welcome copy — only on the public Login screen */}
          {showWelcome && (
            <div className="mt-5">
              <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-white/70">
                Welcome to ExamGuard
              </p>
              <p className="mt-1 text-lg font-semibold leading-snug text-white xs:text-xl">
                Examination Management<br />(ESA)
              </p>
              <p className="mt-2 max-w-xs text-[13px] leading-relaxed text-white/80">
                Timetables, seating plans, hall tickets and invigilation duties for internal
                and end-semester examinations, in one place.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Mobile white card shell
// ─────────────────────────────────────────────────────────────────────────────
function MobileCard({
  children, route,
}: {
  children: React.ReactNode;
  route?: string;
}) {
  return (
    <div className="relative mx-auto flex w-full max-w-xl flex-1 flex-col -mt-5 rounded-t-[24px] bg-surface px-5 pb-10 pt-6 shadow-pop md:mt-6 md:mb-10 md:rounded-[24px] md:px-10 md:pt-8">
      {route && (
        <p className="mb-4 inline-flex self-start items-center gap-1.5 rounded-full border border-line bg-surface-alt px-3 py-1 text-[9px] font-bold uppercase tracking-[0.18em] text-ink-muted">
          Route: {route}
        </p>
      )}
      {children}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Mobile footer
// ─────────────────────────────────────────────────────────────────────────────
function MobileFooter() {
  return (
    <p className="mt-auto pt-8 text-center text-[10.5px] font-bold uppercase leading-relaxed tracking-[0.13em] text-ink-muted">
      KLE Technological University's<br />
      Dr. M. S. Sheshgiri Campus<br />
      <span className="font-normal tracking-[0.1em] text-ink-muted/55">Powered by ExamGuard</span>
    </p>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Role selector grid (mobile + desktop)
// ─────────────────────────────────────────────────────────────────────────────
function RoleGrid({
  selected, onChange,
}: {
  selected: Portal | null;
  onChange: (p: Portal) => void;
}) {
  return (
    <div className="grid grid-cols-2 gap-2.5">
      {ROLES.map((r) => {
        const active = selected === r.id;
        return (
          <label
            key={r.id}
            className={cx(
              "flex cursor-pointer items-center gap-2.5 rounded-xl border px-3.5 py-3",
              "text-sm font-medium transition-all duration-150 focus-within:ring-4 focus-within:ring-brand/10",
              "select-none active:scale-[0.98]",
              active
                ? "border-brand bg-brand-light text-brand-dark shadow-sm"
                : "border-line bg-surface text-charcoal hover:border-brand/40 hover:bg-brand-light/40",
            )}
          >
            <input
              type="radio" name="portal" value={r.id}
              checked={active} onChange={() => onChange(r.id)}
              className="sr-only"
            />
            <span className={cx(
              "flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition-colors duration-150",
              active ? "bg-brand text-white" : "bg-surface-alt text-ink-muted",
            )}>
              {r.icon}
            </span>
            <span className="truncate">{r.label}</span>
          </label>
        );
      })}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Public Login page  (/login)
// ─────────────────────────────────────────────────────────────────────────────
export function Login() {
  const [portal,  setPortal]  = useState<Portal | null>(null);
  const [id,      setId]      = useState("");
  const [password,setPassword]= useState("");
  const [showPw,  setShowPw]  = useState(false);
  const [touched, setTouched] = useState(false);
  const { user, errorVal, busy, submit } = useLogin(portal);

  if (user) return <Navigate to={homeFor(user.role)} replace />;

  const txt      = fieldText(portal);
  const emailBad = touched && portal !== null && portal !== "student"
    && id.includes("@") && !COLLEGE_DOMAIN.test(id.trim());

  const onSubmit = (e: FormEvent) => { e.preventDefault(); void submit(id, password); };

  // ── Desktop form card content ─────────────────────
  const desktopForm = (
    <>
      <ExamGuardMark className="mb-5" />
      <h2 className="text-[34px] font-bold leading-tight tracking-tight text-ink">Sign in</h2>
      <p className="mt-1.5 text-sm text-ink-muted">{txt.subtitle}</p>
      <form onSubmit={onSubmit} className="mt-7 space-y-5">
        <fieldset>
          <legend className="label mb-2.5">Login as</legend>
          <RoleGrid selected={portal} onChange={setPortal} />
        </fieldset>

        {errorVal && <ErrorBanner {...errorVal} />}

        <div>
          <label htmlFor="uid-d" className="label mb-1.5 block">{txt.label}</label>
          <IconField invalid={emailBad}>
            {portal === "student" ? <IdIcon /> : <MailIcon />}
            <input
              id="uid-d"
              className={bare}
              value={id}
              onChange={(e) => setId(e.target.value)}
              onBlur={() => setTouched(true)}
              required
              autoComplete="username"
              aria-invalid={emailBad}
              aria-describedby={emailBad ? "uid-err-d" : undefined}
              placeholder={txt.placeholder}
            />
          </IconField>
          {emailBad && (
            <p id="uid-err-d" className="mt-1.5 text-[13px] text-brand">
              Use your college email ending in @kletech.ac.in or @klet.edu.in
            </p>
          )}
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <label htmlFor="pw-d" className="label">Password</label>
            <a
              href="mailto:examsection@kletech.ac.in?subject=Password%20reset"
              className="text-xs font-bold text-brand hover:text-brand-dark hover:underline"
            >
              Forgot password?
            </a>
          </div>
          <IconField>
            <PadlockIcon />
            <input
              id="pw-d"
              className={bare}
              type={showPw ? "text" : "password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              autoComplete="current-password"
              placeholder="Enter your password"
            />
            <button
              type="button"
              onClick={() => setShowPw((v) => !v)}
              aria-label={showPw ? "Hide password" : "Show password"}
              className="-mr-1 rounded p-1 transition-colors hover:text-brand"
            >
              <EyeIcon off={showPw} />
            </button>
          </IconField>
        </div>

        <button type="submit" disabled={busy} className={submitCls}>
          {busy
            ? "Signing in…"
            : <>Login <span className="transition-transform group-hover:translate-x-0.5"><ArrowRight /></span></>
          }
        </button>
      </form>
    </>
  );

  // ── Mobile form card content ─────────────────────
  const mobileForm = (
    <>
      <ExamGuardMark className="mb-3" size="md" />
      <h2 className="text-[26px] font-bold leading-tight tracking-tight text-ink">Sign in</h2>
      <p className="mt-1 text-[13px] text-ink-muted">
        Sign in with your{" "}
        <span className="font-semibold text-charcoal">KLE Tech email or SRN</span>{" "}
        and password.
      </p>

      <form onSubmit={onSubmit} className="mt-5 space-y-4">
        <fieldset>
          <legend className="label mb-2.5">Login as</legend>
          <RoleGrid selected={portal} onChange={setPortal} />
        </fieldset>

        {errorVal && <ErrorBanner {...errorVal} />}

        <div>
          <label htmlFor="uid-m" className="label mb-1.5 block">{txt.label}</label>
          <IconField invalid={emailBad}>
            {portal === "student" ? <IdIcon /> : <MailIcon />}
            <input
              id="uid-m"
              className={bare}
              value={id}
              onChange={(e) => setId(e.target.value)}
              onBlur={() => setTouched(true)}
              required
              autoComplete="username"
              aria-invalid={emailBad}
              aria-describedby={emailBad ? "uid-err-m" : undefined}
              placeholder={txt.placeholder}
            />
          </IconField>
          {emailBad && (
            <p id="uid-err-m" className="mt-1.5 text-[13px] text-brand">
              Use your college email ending in @kletech.ac.in or @klet.edu.in
            </p>
          )}
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <label htmlFor="pw-m" className="label">Password</label>
            <a
              href="mailto:examsection@kletech.ac.in?subject=Password%20reset"
              className="text-xs font-bold text-brand hover:text-brand-dark hover:underline"
            >
              Forgot password?
            </a>
          </div>
          <IconField>
            <PadlockIcon />
            <input
              id="pw-m"
              className={bare}
              type={showPw ? "text" : "password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              autoComplete="current-password"
              placeholder="Enter your password"
            />
            <button
              type="button"
              onClick={() => setShowPw((v) => !v)}
              aria-label={showPw ? "Hide password" : "Show password"}
              className="-mr-1 rounded p-1 transition-colors hover:text-brand"
            >
              <EyeIcon off={showPw} />
            </button>
          </IconField>
        </div>

        <button type="submit" disabled={busy} className={submitCls}>
          {busy
            ? "Signing in…"
            : <>Login <span className="transition-transform group-hover:translate-x-0.5"><ArrowRight /></span></>
          }
        </button>
      </form>
    </>
  );

  return (
    <>
      {/* ════════════════════════════════════════════════════════════════════
          DESKTOP  ≥ lg  — split-screen: left welcome + right login card
          ════════════════════════════════════════════════════════════════════ */}
      <div className="hidden lg:block">
        <SplitShell>
          {desktopForm}
        </SplitShell>
      </div>

      {/* ════════════════════════════════════════════════════════════════════
          MOBILE  < lg  — vertically stacked, full-screen, scrollable
          ════════════════════════════════════════════════════════════════════ */}
      <div className="lg:hidden flex min-h-[100dvh] w-full min-w-0 flex-col overflow-x-hidden bg-brand-deep">
        <MobileHero showWelcome />

        <MobileCard>
          {mobileForm}
          <MobileFooter />
        </MobileCard>
      </div>
    </>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Admin Login page  (/admin-login)
// ─────────────────────────────────────────────────────────────────────────────
export function AdminLogin() {
  const [id,       setId]       = useState("");
  const [password, setPassword] = useState("");
  const [showPw,   setShowPw]   = useState(false);
  const { user, errorVal, busy, submit } = useLogin("admin");

  if (user) return <Navigate to={homeFor(user.role)} replace />;

  const onSubmit = (e: FormEvent) => { e.preventDefault(); void submit(id, password); };

  const adminForm = (idSuffix: string) => (
    <>
      {errorVal && <ErrorBanner {...errorVal} />}

      <div>
        <label htmlFor={`aid-${idSuffix}`} className="label mb-1.5 block">Admin ID</label>
        <IconField>
          <IdIcon />
          <input
            id={`aid-${idSuffix}`}
            className={bare}
            value={id}
            onChange={(e) => setId(e.target.value)}
            required
            autoComplete="username"
            placeholder="Admin email address"
          />
        </IconField>
      </div>

      <div>
        <label htmlFor={`apw-${idSuffix}`} className="label mb-1.5 block">Password</label>
        <IconField>
          <PadlockIcon />
          <input
            id={`apw-${idSuffix}`}
            className={bare}
            type={showPw ? "text" : "password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoComplete="current-password"
            placeholder="Enter your password"
          />
          <button
            type="button"
            onClick={() => setShowPw((v) => !v)}
            aria-label={showPw ? "Hide password" : "Show password"}
            className="-mr-1 rounded p-1 transition-colors hover:text-brand"
          >
            <EyeIcon off={showPw} />
          </button>
        </IconField>
      </div>

      <button type="submit" disabled={busy} className={submitCls}>
        {busy
          ? "Signing in…"
          : <>Enter Dashboard <span className="transition-transform group-hover:translate-x-0.5"><ArrowRight /></span></>
        }
      </button>
    </>
  );

  return (
    <>
      {/* ════════════════════════════════════════════════════════════════════
          DESKTOP  ≥ lg
          ════════════════════════════════════════════════════════════════════ */}
      <div className="hidden lg:block">
        <SplitShell route="/admin-login" title="Administrator access" tagline="Exam Section Control Panel">
          <div>
            <ExamGuardMark className="mb-4" />
            <h1 className="text-2xl font-bold leading-tight tracking-tight">Administrator Portal</h1>
            <p className="mt-0.5 text-sm text-ink-muted">Internal Exam Management</p>
          </div>
          <form onSubmit={onSubmit} className="mt-7 space-y-5">
            {adminForm("d")}
          </form>
        </SplitShell>
      </div>

      {/* ════════════════════════════════════════════════════════════════════
          MOBILE  < lg
          ════════════════════════════════════════════════════════════════════ */}
      <div className="lg:hidden flex min-h-[100dvh] w-full min-w-0 flex-col overflow-x-hidden bg-brand-deep">
        <MobileHero />

        <MobileCard route="/admin-login">
          <ExamGuardMark className="mb-3" size="md" />
          <h2 className="text-[22px] font-bold leading-tight tracking-tight text-ink">
            Administrator Portal
          </h2>
          <p className="mt-1 text-[13px] text-ink-muted">Internal Exam Management</p>

          <form onSubmit={onSubmit} className="mt-5 space-y-4">
            {adminForm("m")}
          </form>

          <MobileFooter />
        </MobileCard>
      </div>
    </>
  );
}
