import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate } from "react-router-dom";
import { api, download, errorText } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import { useCycle } from "../../cycle/CycleContext";
import { ErrorBox, Spinner, Tabs, cx } from "../../components/ui";
import { RegistrationWorkflow } from "../registration/RegistrationPage";
import { PortalCard } from "./shared";
import { fmtRange, sessionLabel } from "../../lib/time";
import { ExamCalendar } from "../../components/ExamCalendar";
import type { CalendarEvent } from "../../lib/calendar";

interface Fac { id: number; name: string; email: string; phone: string; years: number; is_hod: boolean; is_dean: boolean; is_phd: boolean; duties: string[] }
interface Exam { course_code: string; name: string; date: string; session: string; start_time: string; end_time: string | null }
interface Overview {
  department: string; registrations: number; roster_published: boolean; roster_stale: boolean;
  status: { status: string; students: number; students_registered: number } | null;
  last_upload: { filename: string; status: string; valid_rows: number; error_rows: number; updated_at: string | null } | null;
  faculty: Fac[]; exams: Exam[];
}
type View = "duties" | "timetable" | "contacts";

/* ── Faculty CSV upload panel ──────────────────────────────── */
function FacultyUploadPanel({ onSaved }: { onSaved: () => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ total: number; created: number; updated: number } | null>(null);

  async function submit() {
    if (!file) return;
    setBusy(true); setError(null); setResult(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await api<{ total: number; created: number; updated: number }>("/admin/faculty/import", { method: "POST", body: fd });
      setResult(r);
      onSaved();
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-4 p-5">
      <p className="text-sm text-ink-muted">
        Upload a CSV with your department's faculty. Columns:{" "}
        <span className="font-mono text-xs text-ink">name, email, department, years_of_experience, is_hod, is_phd, is_dean</span>
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <input
          ref={fileRef}
          type="file"
          accept=".csv,text/csv"
          className="block text-sm file:mr-3 file:rounded-md file:border-0 file:bg-brand-light file:px-3 file:py-2 file:font-semibold file:text-brand-dark"
          onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); setError(null); }}
        />
        <button
          type="button"
          disabled={!file || busy}
          onClick={submit}
          className="rounded-lg bg-brand px-5 py-2 text-sm font-semibold text-white hover:bg-brand-dark disabled:opacity-40"
        >
          {busy ? "Uploading…" : "Import faculty"}
        </button>
        <button
          type="button"
          onClick={() => download("/admin/faculty/template", "faculty-list-template.csv").catch(() => undefined)}
          className="text-sm font-semibold text-brand hover:underline"
        >
          Download template
        </button>
      </div>
      {error && <div className="rounded-lg border-l-4 border-brand bg-brand-light px-4 py-3 text-sm text-brand-dark">{error}</div>}
      {result && (
        <div className="rounded-lg border border-line bg-surface-alt p-4 text-sm">
          <p className="font-semibold text-ok">Faculty list imported ✓</p>
          <p className="mt-1 text-ink-muted">{result.total} rows — {result.created} new, {result.updated} updated. Default password: <span className="font-mono font-semibold text-ink">Passw0rd!</span></p>
        </div>
      )}
    </div>
  );
}

/** HOD portal: department registration status + upload, and the department's faculty duties, timetable and contacts. */
export function HodPortal() {
  const { user } = useAuth();
  const { year } = useCycle();
  const [o, setO] = useState<Overview | null>(null);
  const [view, setView] = useState<View>("duties");
  const [upload, setUpload] = useState(false);
  const [facultyUpload, setFacultyUpload] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => { api<Overview>(`/hod/overview?academic_year=${encodeURIComponent(year)}`).then(setO).catch((e) => setError(errorText(e))); }, [year]);
  useEffect(load, [load]);
  if (user && !user.is_hod) return <Navigate to="/faculty" replace />;
  const st = o?.status?.status ?? "NOT_STARTED";
  const label = st === "COMPLETE" ? "Uploaded" : st === "PARTIAL" ? "Partially uploaded" : "Pending upload";
  const isCycleClosed = o && "cycle_closed" in o && o.cycle_closed === true;
  
  return (
    <div className="space-y-6">
      {isCycleClosed && (
        <div className="rounded-lg border-l-4 border-warn bg-warn-light px-5 py-4">
          <p className="font-semibold text-warn-dark">Cycle Closed</p>
          <p className="mt-1 text-sm text-warn-dark/80">
            The {year} exam cycle has been closed. Data shown here is for reference only and cannot be modified.
          </p>
        </div>
      )}
      {error && <ErrorBox message={error} />}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[1fr_2fr]">
        <div className="space-y-5">
          <PortalCard>
            <div className="p-5 sm:p-6">
              <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-ink-muted">
                Department registration · {o?.department ?? user?.department}
              </p>
              <div className="mt-4 flex items-center justify-between gap-4">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Status</p>
                  <p className={cx("mt-0.5 text-xl font-bold", st === "COMPLETE" ? "text-ok" : "text-warn")}>
                    {o ? label : "…"}
                  </p>
                  {o?.status && (
                    <p className="mt-1 text-xs text-ink-muted">
                      {o.status.students_registered} of {o.status.students} students registered for {year}
                    </p>
                  )}
                </div>
                <div className={cx("flex h-14 w-14 shrink-0 items-center justify-center rounded-full text-2xl",
                  st === "COMPLETE" ? "bg-ok/10 text-ok" : "bg-warn/10 text-warn")}>
                  {st === "COMPLETE" ? "✓" : "⚠"}
                </div>
              </div>
              {o?.last_upload && (
                <p className="mt-3 text-xs text-ink-muted">
                  Last file: {o.last_upload.filename} ({o.last_upload.status.toLowerCase()},&nbsp;
                  {o.last_upload.valid_rows} valid / {o.last_upload.error_rows} errors)
                </p>
              )}
              <button
                onClick={() => setUpload((u) => !u)}
                className="mt-5 w-full rounded-lg bg-brand py-2.5 text-sm font-semibold text-white transition hover:bg-brand-dark active:scale-95"
              >
                {upload ? "Close upload" : "Upload registration CSV"}
              </button>
              <button
                onClick={() => setFacultyUpload((u) => !u)}
                className="mt-2 w-full rounded-lg border border-brand py-2.5 text-sm font-semibold text-brand transition hover:bg-brand-light active:scale-95"
              >
                {facultyUpload ? "Close faculty upload" : "Upload faculty list CSV"}
              </button>
            </div>
          </PortalCard>
          <PortalCard label="Quick links">
            <ul className="divide-y divide-line">
              {([["timetable", "Department timetable"], ["contacts", "Faculty contact list"], ["duties", "Faculty duties"]] as [View, string][]).map(([v, t]) => (
                <li key={v}><button onClick={() => setView(v)} className={cx("flex w-full items-center justify-between px-6 py-4 text-left text-sm font-semibold text-ink hover:bg-surface-alt", view === v && "bg-surface-alt")}>{t}<span aria-hidden>→</span></button></li>
              ))}
            </ul>
          </PortalCard>
        </div>
        <div className="space-y-6">
          {upload && <PortalCard title="Upload registrations"><div className="p-5"><RegistrationWorkflow embedded onSaved={load} /></div></PortalCard>}
          {facultyUpload && <PortalCard title="Upload faculty list"><FacultyUploadPanel onSaved={load} /></PortalCard>}
          <PortalCard>
            <div className="px-6 pt-2"><Tabs label="Department views" value={view} onChange={setView} tabs={[{ id: "duties", label: "Faculty duties" }, { id: "timetable", label: "Department timetable" }, { id: "contacts", label: "Faculty contacts" }]} /></div>
            {!o ? <Spinner /> : view === "duties" ? (
              <>
                <p className="px-4 pt-4 text-xs text-ink-muted sm:px-6">
                  {o.roster_published
                    ? `Published duty roster${o.roster_stale ? " (out of date: the exam section is regenerating it)" : ""}. Duties are allocated by the exam section; swaps go through the exchange workflow.`
                    : "The exam section has not published the duty roster yet."}
                </p>
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full min-w-[480px] text-sm">
                    <thead>
                      <tr className="bg-surface-alt text-left text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                        <th className="px-4 py-3 sm:px-6">Faculty name</th>
                        <th className="px-3 py-3">Phone</th>
                        <th className="px-3 py-3">Experience</th>
                        <th className="px-3 py-3">Duties</th>
                        <th className="px-4 py-3 sm:px-6">Sessions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {o.faculty.map((f) => (
                        <tr key={f.id} className="border-t border-line">
                          <td className="px-4 py-3 font-semibold text-ink sm:px-6">
                            {f.name}{f.is_hod ? " (HOD)" : f.is_dean ? " (Dean)" : ""}
                          </td>
                          <td className="px-3 text-sm">
                            {f.phone
                              ? <a href={`tel:${f.phone}`} className="font-semibold text-brand hover:underline">📞 {f.phone}</a>
                              : <span className="text-ink-muted/50">—</span>}
                          </td>
                          <td className="px-3 text-ink-muted">{f.years} yrs{f.is_phd ? " · PhD" : ""}</td>
                          <td className="px-3">
                            <span className={cx("rounded px-2 py-0.5 text-[10.5px] font-bold uppercase",
                              f.duties.length ? "bg-brand text-white" : "bg-line/60 text-ink-muted")}>
                              {f.duties.length}
                            </span>
                          </td>
                          <td className="px-4 text-xs text-charcoal sm:px-6">{f.duties.join(", ") || "–"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : view === "timetable" ? (
              <div className="space-y-4 p-4">
                <ExamCalendar
                  title="Department exam calendar"
                  events={o.exams.map((e): CalendarEvent => ({ date: e.date, shift: e.session, title: e.course_code, start: e.start_time, end: e.end_time, kind: "exam" }))}
                />
                {o.exams.length === 0
                  ? <p className="px-2 text-sm text-ink-muted">No published exams for {o.department} in {year}.</p>
                  : <ul className="divide-y divide-line">
                      {o.exams.map((e) => (
                        <li key={e.course_code} className="flex flex-col gap-1 px-2 py-3 text-sm sm:flex-row sm:justify-between sm:gap-3">
                          <span><b className="text-ink">{e.course_code}</b> · {e.name}</span>
                          <span className="text-ink-muted">{e.date} {sessionLabel(e.session, true)} · {fmtRange(e.start_time, e.end_time)}</span>
                        </li>
                      ))}
                    </ul>
                }
              </div>
            ) : (
              <ul className="divide-y divide-line">
                {o.faculty.map((f) => (
                  <li key={f.id} className="flex flex-col gap-1 px-4 py-4 text-sm sm:flex-row sm:items-center sm:justify-between sm:gap-3 sm:px-6">
                    <div>
                      <p className="font-semibold text-ink">{f.name}{f.is_hod ? " (HOD)" : f.is_dean ? " (Dean)" : ""}</p>
                      {f.is_phd && <p className="text-[11px] text-ink-muted">PhD</p>}
                    </div>
                    <div className="flex flex-col gap-1 text-right">
                      <a href={`mailto:${f.email}`} className="break-all text-ink-muted hover:underline">{f.email}</a>
                      {f.phone && (
                        <a href={`tel:${f.phone}`} className="text-sm font-semibold text-brand hover:underline">📞 {f.phone}</a>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </PortalCard>
        </div>
      </div>
    </div>
  );
}
