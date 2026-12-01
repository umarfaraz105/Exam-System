import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, api, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { FileDrop } from "../../components/FileDrop";
import { Badge, Button, CalendarIcon, Disclosure, EditIcon, EmptyState, ErrorBox, JobModal, Modal, Notice, PageHeader, SlidersIcon, Spinner, Tabs, inputCls } from "../../components/ui";
import type { Review } from "../workflow/types";
import { ReviewGrid } from "./ReviewGrid";
import { ScheduleGrid, dateRange, type CourseMeta } from "./ScheduleGrid";
import { ValidationPanel } from "./ValidationPanel";
import type { Draft, Entry, Shift } from "./types";
import { sessionLabel } from "../../lib/time";

type CoverageGap = { department: string; semester: number };
/** Missing department/semester pairs from a publish refusal (409 with report.coverage.missing). */
function coverageGaps(err: unknown): CoverageGap[] {
  if (!(err instanceof ApiError) || typeof err.detail !== "object" || err.detail === null) return [];
  const report = (err.detail as { report?: { coverage?: { missing?: CoverageGap[] } } }).report;
  return report?.coverage?.missing ?? [];
}

const DONE = new Set(["READY", "FAILED", "PUBLISHED", "SUPERSEDED"]);

function ConflictReport({ draft, onPick }: { draft: Draft; onPick: (code: string) => void }) {
  const v = draft.validation?.violations ?? [];
  const errors = v.filter((x) => x.severity === "error"), warnings = v.filter((x) => x.severity === "warning");
  const unscheduled = (draft.entries ?? []).filter((e) => !e.date || !e.shift);
  
  // Determine overall status
  const hasBlockers = errors.length > 0 || unscheduled.length > 0;
  const isClean = errors.length === 0 && warnings.length === 0 && unscheduled.length === 0;
  
  const Sec = ({ title, n, tone, children }: { title: string; n: number; tone: string; children: React.ReactNode }) => (
    <div className="border-t border-white/10 py-5 first:border-t-0 first:pt-0">
      <div className="mb-3 flex items-center justify-between"><h3 className="text-xs font-bold uppercase tracking-wider text-white">{title} ({n})</h3>
        <span className={`flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold text-white ${tone}`}>{n}</span></div>
      {children}
    </div>
  );
  const list = (items: typeof v, cls: string) => items.length === 0 ? <p className="text-xs text-white/50">None.</p> : (
    <ul className="max-h-48 space-y-2 overflow-y-auto pr-1">{items.slice(0, 30).map((x, i) => <li key={i} className={`rounded-md px-3 py-2.5 text-xs italic ${cls}`}>{x.message}</li>)}
      {items.length > 30 && <li className="text-[11px] text-white/50">and {items.length - 30} more (see the review table below)</li>}</ul>
  );
  
  return (
    <aside className="rounded-card bg-ink p-6 text-white shadow-xl lg:sticky lg:top-4" aria-label="Conflict report">
      <h2 className="mb-5 border-b border-white/10 pb-4 text-[11px] font-bold uppercase tracking-[0.2em] text-white/80">Conflict report</h2>
      
      {/* Overall status badge */}
      {isClean && (
        <div className="mb-5 rounded-lg bg-ok/20 border border-ok/30 p-4 text-center">
          <div className="text-2xl mb-2">✅</div>
          <p className="text-sm font-semibold text-white">All clear!</p>
          <p className="text-xs text-white/70 mt-1">No conflicts or warnings. Ready to publish.</p>
        </div>
      )}
      {hasBlockers && (
        <div className="mb-5 rounded-lg bg-brand/20 border border-brand/30 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <span className="text-lg">⚠️</span>
            <span>Publishing blocked</span>
          </div>
          <p className="text-xs text-white/70 mt-1">Fix all blocking conflicts and unscheduled exams before publishing.</p>
        </div>
      )}
      
      <Sec title="Blocking conflicts" n={errors.length} tone="bg-brand">{list(errors, "bg-brand/25 text-white/90")}</Sec>
      
      <Sec title="Rule warnings" n={warnings.length} tone="bg-warn">
        {warnings.length === 0 ? <p className="text-xs text-white/50">None.</p> : (
          <>
            <div className="mb-3 rounded-md bg-warn/10 border border-warn/20 px-3 py-2 text-xs text-white/80">
              ℹ️ Warnings are soft rules (e.g., back-to-back exams). They don't block publishing but should be reviewed.
            </div>
            {list(warnings, "border border-white/10 bg-white/5 text-white/70")}
          </>
        )}
      </Sec>
      
      <Sec title="Unscheduled" n={unscheduled.length} tone="bg-white/20">
        {unscheduled.length === 0 ? <p className="text-xs text-white/50">None.</p> : (
          <div className="flex flex-wrap gap-2">{unscheduled.map((e) => (
            <button key={e.course_code} onClick={() => onPick(e.course_code)} className="rounded border border-white/20 bg-white/10 px-2 py-1 font-mono text-[10.5px] font-semibold hover:bg-white/20">{e.course_code}</button>
          ))}</div>
        )}
      </Sec>
    </aside>
  );
}

type DeptOption = { department: string; semesters: number[] };
type HolidayEntry = { date: string; reason: string };
const ROMAN_NUMERALS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"];
const ALL_SEMESTERS = [1, 2, 3, 4, 5, 6, 7, 8];
const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MON_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Shows all holidays that fall between start and end dates. */
function HolidayPreview({ holidays, start, end }: { holidays: HolidayEntry[]; start: string; end: string }) {
  if (!start || !end) return null;
  const filtered = holidays.filter((h) => h.date >= start && h.date <= end);
  if (filtered.length === 0) return (
    <div className="rounded-lg border border-ok/30 bg-ok/5 px-4 py-3 text-xs text-ink-muted">
      ✅ No government holidays in this date range. All days are available for scheduling.
    </div>
  );
  return (
    <div className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="mb-2 text-xs font-bold uppercase tracking-wide text-ink">
        🏛️ {filtered.length} Government Holiday{filtered.length > 1 ? "s" : ""} in this window
      </p>
      <p className="mb-3 text-xs text-ink-muted">The solver will automatically skip these days. No exams will be scheduled on them.</p>
      <ul className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
        {filtered.map((h) => {
          const dt = new Date(`${h.date}T00:00:00Z`);
          return (
            <li key={h.date} className="flex items-start gap-2 text-xs">
              <span className="shrink-0 rounded bg-warn/20 px-1.5 py-0.5 font-mono font-bold text-warn-dark">
                {DAY_NAMES[dt.getUTCDay()]} {MON_NAMES[dt.getUTCMonth()]} {dt.getUTCDate()}
              </span>
              <span className="text-ink-muted leading-snug">{h.reason}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Setup({ year, onClose, onStarted, initial, appendTo, missing }: { year: string; onClose: () => void; onStarted: (id: number) => void; initial?: { start: string; end: string }; appendTo?: number; missing?: CoverageGap[] }) {
  const appending = appendTo !== undefined;
  const [mode, setMode] = useState<"auto" | "upload">(appending ? "upload" : "auto");
  const [start, setStart] = useState(initial?.start ?? "");
  const [end, setEnd] = useState(initial?.end ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [options, setOptions] = useState<DeptOption[]>([]);
  const [department, setDepartment] = useState("");
  const [semesters, setSemesters] = useState<number[]>([]);
  const [holidays, setHolidays] = useState<HolidayEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // Load departments and all holidays in parallel
    Promise.all([
      api<{ departments: DeptOption[] }>("/timetable/departments"),
      api<HolidayEntry[]>("/timetable/holidays"),
    ])
      .then(([deptRes, holidayRes]) => {
        setOptions(deptRes.departments);
        setHolidays(holidayRes);
        if (missing?.length) {
          const first = missing[0].department;
          setDepartment(first);
          setSemesters(missing.filter((g) => g.department === first).map((g) => g.semester));
        }
      })
      .catch((e) => setError(errorText(e)));
  }, [missing]);

  const selectorsApply = !file || file.name.toLowerCase().endsWith(".csv");
  const pool = department ? options.find((o) => o.department === department)?.semesters ?? [] : ALL_SEMESTERS;
  function toggleSemester(n: number) {
    setSemesters((prev) => (prev.includes(n) ? prev.filter((x) => x !== n) : [...prev, n].sort((a, b) => a - b)));
  }

  async function go() {
    setBusy(true); setError(null);
    try {
      let d: { id: number };
      if (mode === "auto") {
        if (!start || !end) throw new Error("Choose the first and last exam day");
        if (start > end) throw new Error("The first exam day must be before the last exam day");
        d = await api("/timetable/drafts/auto", { method: "POST", json: { academic_year: year, start_date: start, end_date: end } });
      } else {
        if (!file) throw new Error("Choose a PDF or CSV file first");
        const fd = new FormData(); fd.append("file", file); fd.append("academic_year", year);
        if (selectorsApply && department) fd.append("department", department);
        if (selectorsApply && semesters.length) fd.append("semesters", semesters.join(","));
        if (appending) fd.append("append_to", String(appendTo));
        d = await api("/timetable/drafts/upload", { method: "POST", body: fd });
      }
      onStarted(d.id);
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }

  return (
    <Modal title={appending ? "Upload remaining semesters" : "Timetable setup"} onClose={onClose}>
      {!appending && <Tabs label="How to build the timetable" value={mode} onChange={setMode} tabs={[{ id: "auto", label: "Auto-generate" }, { id: "upload", label: "Upload university timetable" }]} />}
      <div className="mt-5 space-y-4">
        {mode === "auto" ? (
          <>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="label mb-1.5 block">First exam day</span>
                <input type="date" className={inputCls} value={start} onChange={(e) => setStart(e.target.value)} />
              </label>
              <label className="block">
                <span className="label mb-1.5 block">Last exam day</span>
                <input type="date" className={inputCls} value={end} onChange={(e) => setEnd(e.target.value)} />
              </label>
              <p className="text-xs text-ink-muted sm:col-span-2">
                The solver schedules every registered course of {year} between these days, skipping weekends and all government holidays automatically.
              </p>
            </div>

            {/* Holiday preview panel — appears as soon as both dates are set */}
            <HolidayPreview holidays={holidays} start={start} end={end} />

            {/* Full holiday list for the year */}
            {holidays.length > 0 && (
              <details className="rounded-lg border border-line">
                <summary className="cursor-pointer select-none px-4 py-3 text-xs font-bold uppercase tracking-wide text-ink hover:bg-surface-alt">
                  🏛️ View all {holidays.length} government holidays on record
                </summary>
                <div className="border-t border-line px-4 py-3">
                  <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                    {holidays.map((h) => {
                      const dt = new Date(`${h.date}T00:00:00Z`);
                      return (
                        <div key={h.date} className="flex items-start gap-2 text-xs">
                          <span className="shrink-0 w-24 font-mono font-semibold text-ink-muted">
                            {DAY_NAMES[dt.getUTCDay()]}, {MON_NAMES[dt.getUTCMonth()]} {String(dt.getUTCDate()).padStart(2, "0")}
                          </span>
                          <span className="text-ink leading-snug">{h.reason}</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </details>
            )}
          </>
        ) : (
          <div className="space-y-4">
            {appending && missing?.length ? (
              <p className="text-xs text-ink-muted">Still missing: {missing.map((g) => `${g.department}, semester ${ROMAN_NUMERALS[g.semester - 1]}`).join("; ")}. Rows for the same department and semester replace the existing rows; everything else is kept.</p>
            ) : null}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="block"><span className="label mb-1.5 block">Department (optional)</span>
                <select className={inputCls} value={department} disabled={!selectorsApply} onChange={(e) => { setDepartment(e.target.value); setSemesters([]); }}>
                  <option value="">All departments in the file</option>
                  {options.map((o) => <option key={o.department} value={o.department}>{o.department}</option>)}
                </select>
              </label>
              <fieldset>
                <legend className="label mb-1.5 block">Semesters (optional)</legend>
                <div className="flex flex-wrap gap-3 text-sm">
                  {pool.map((n) => (
                    <label key={n} className="flex items-center gap-1.5">
                      <input type="checkbox" disabled={!selectorsApply} checked={semesters.includes(n)} onChange={() => toggleSemester(n)} />
                      Semester {ROMAN_NUMERALS[n - 1]}
                    </label>
                  ))}
                </div>
              </fieldset>
            </div>
            <p className="text-xs text-ink-muted">{selectorsApply ? "The department and semester filters apply to the department-wise CSV. A row outside them rejects the file." : "Department and semester filters apply only to the department-wise CSV, not to PDFs."}</p>
            <FileDrop id="tt-file" accept=".pdf,.csv" inputLabel="Timetable file: PDF (scanned or text) or CSV" file={file} onFile={setFile} hint="PDF (scanned or text) or CSV" />
            <p className="text-center text-xs text-ink-muted">Scanned pages are read with OCR; low-confidence cells are highlighted for review.</p>
          </div>
        )}
        {error && <ErrorBox message={error} />}
        <div className="flex justify-end gap-3">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={go} disabled={busy}>{mode === "auto" ? "Generate timetable" : appending ? "Upload and add" : "Upload and extract"}</Button>
        </div>
      </div>
    </Modal>
  );
}

/** Admin step 4 of 7: generate or upload, review on the schedule grid (drag to reschedule), fix conflicts, publish. */
export function TimetablePage() {
  const { year } = useCycle();
  const nav = useNavigate();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [meta, setMeta] = useState<Record<string, CourseMeta>>({});
  const [setup, setSetup] = useState(false);
  const [appendCtx, setAppendCtx] = useState<{ appendTo: number; missing: CoverageGap[] } | null>(null);
  const [gaps, setGaps] = useState<CoverageGap[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  const load = useCallback(async (id: number) => { const d = await api<Draft>(`/timetable/drafts/${id}`); setDraft(d); return d; }, []);

  useEffect(() => {
    setDraft(null); setLoaded(false);
    const y = encodeURIComponent(year);
    api<Draft>(`/timetable/drafts/latest?academic_year=${y}`).then(setDraft)
      .catch((e) => { if (!(e instanceof ApiError && e.status === 404)) setError(errorText(e)); }).finally(() => setLoaded(true));
    api<Review>(`/admin/review?academic_year=${y}`)
      .then((r) => setMeta(Object.fromEntries(r.courses.map((c) => [c.code, { name: c.name, students: c.students }])))).catch(() => setMeta({}));
  }, [year]);

  useEffect(() => {
    window.clearTimeout(timer.current);
    if (draft && !DONE.has(draft.status)) timer.current = window.setTimeout(() => load(draft.id).catch((e) => setError(errorText(e))), 1500);
    return () => window.clearTimeout(timer.current);
  }, [draft, load]);

  async function save(entries: Entry[], msg = "Changes saved and revalidated.") {
    if (!draft) return;
    setBusy(true); setError(null); setNotice(null);
    try {
      const body = entries.map((e) => ({ course_code: e.course_code, date: e.date, shift: e.shift }));
      setDraft(await api<Draft>(`/timetable/drafts/${draft.id}/entries`, { method: "PUT", json: body }));
      setNotice(msg);
    } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }
  function move(i: number, date: string, shift: Shift) {
    if (!draft?.entries) return;
    const e = draft.entries[i];
    if (e.date === date && e.shift === shift) return;
    void save(draft.entries.map((x, k) => (k === i ? { ...x, date, shift } : x)), `${e.course_code} moved to ${date} ${sessionLabel(shift, true)} and revalidated.`);
  }
  async function publish(confirmMissing = false) {
    if (!draft) return;
    setBusy(true); setError(null);
    try {
      await api(`/timetable/drafts/${draft.id}/publish`, { method: "POST", json: { confirm_missing_semesters: confirmMissing } });
      await load(draft.id);
      setNotice("Timetable published. Students have been queued for notification.");
    } catch (err) {
      const missing = coverageGaps(err);
      if (missing.length && !confirmMissing) setGaps(missing);
      else setError(errorText(err));
      await load(draft.id).catch(() => undefined);
    } finally { setBusy(false); }
  }
  async function regenerate() {
    const p = draft?.params as { start_date?: string; end_date?: string } | null | undefined;
    if (!p?.start_date || !p.end_date) { setSetup(true); return; }
    setBusy(true); setError(null); setNotice(null);
    try { 
      const d = await api<{ id: number }>("/timetable/drafts/auto", { 
        method: "POST", 
        json: { 
          academic_year: year, 
          start_date: p.start_date, 
          end_date: p.end_date 
        } 
      }); 
      await load(d.id);
      setNotice("Timetable regeneration started. The solver is recomputing the optimal schedule...");
    } catch (e) { 
      setError(errorText(e)); 
    } finally {
      setBusy(false);
    }
  }

  const entries = useMemo(() => draft?.entries ?? [], [draft]);
  const dates = useMemo(() => {
    const p = draft?.params as { start_date?: string; end_date?: string } | null | undefined;
    const ds = entries.map((e) => e.date).filter(Boolean).sort() as string[];
    const lo = [p?.start_date, ds[0]].filter(Boolean).sort()[0];
    const hi = [p?.end_date, ds[ds.length - 1]].filter(Boolean).sort().reverse()[0];
    return lo && hi ? dateRange(lo, hi) : [];
  }, [draft, entries]);
  const ready = draft?.status === "READY", published = draft?.status === "PUBLISHED";
  const state = !draft ? null : published ? <Badge tone="ok">Published</Badge> : draft.status === "FAILED" ? <Badge tone="danger">Failed</Badge> : <Badge tone="info">Draft mode</Badge>;

  return (
    <>
      <PageHeader title="Timetable management" step={4} state={state}>
        <Button variant="secondary" onClick={() => setSetup(true)} disabled={busy}>
          {busy ? "Processing..." : "Generate timetable"}
        </Button>
        {draft && draft.source === "AUTO" && (
          <Button variant="outline" onClick={regenerate} disabled={busy || !DONE.has(draft.status)}>
            {busy ? "Regenerating..." : "Regenerate"}
          </Button>
        )}
        <Button 
          variant="dark" 
          size="lg" 
          onClick={() => void publish()} 
          disabled={!ready || busy || !draft?.validation?.ok}
          title={!draft?.validation?.ok ? "Fix all blocking conflicts before publishing" : ""}
        >
          {busy ? "Publishing..." : "Publish schedule"}
        </Button>
      </PageHeader>
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      
      {/* Fullscreen grid - render at top level when active */}
      {fullscreen && draft && dates.length > 0 && (
        <ScheduleGrid 
          entries={entries} 
          dates={dates} 
          meta={meta} 
          violations={draft.validation?.violations ?? []} 
          editable={ready && !busy} 
          onMove={move} 
          fullscreen={true} 
          onToggleFullscreen={() => setFullscreen(false)} 
        />
      )}
      
      {!loaded ? <Spinner /> : !draft ? (
        <EmptyState icon={<CalendarIcon />}>
          <p className="font-semibold text-ink">No timetable draft for {year} yet.</p>
          <p className="mt-1">Generate one from the registrations or upload the university timetable.</p>
          <Button className="mt-4" onClick={() => setSetup(true)}>Start timetable setup</Button>
        </EmptyState>
      ) : (
        <>
          {draft.status === "FAILED" && <ErrorBox message={draft.error ?? "The job failed"} />}
          {(ready || published) && !fullscreen && (
            <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[1fr_300px]">
              <div className="min-w-0 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                  <h2 className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em]"><CalendarIcon />Exam schedule grid</h2>
                  <div className="flex items-center gap-3">
                    <p className="text-[11px] italic text-ink-muted">{ready ? "Drag cards to reschedule" : "Published: read-only"}</p>
                  </div>
                </div>
                {dates.length ? <ScheduleGrid entries={entries} dates={dates} meta={meta} violations={draft.validation?.violations ?? []} editable={ready && !busy} onMove={move} fullscreen={false} onToggleFullscreen={() => setFullscreen(true)} />
                  : <EmptyState>No entries have a date yet; fix them in the review table below.</EmptyState>}
              </div>
              <ConflictReport draft={draft} onPick={() => document.getElementById("review-table")?.scrollIntoView({ behavior: "smooth" })} />
            </div>
          )}
          {(ready || published) && draft.entries && (
            <div id="review-table">
              <Disclosure title={`Review table${draft.source === "UPLOAD" && draft.low_confidence_count ? ` · ${draft.low_confidence_count} low-confidence cell(s)` : ""}`} icon={<EditIcon />} defaultOpen={draft.source === "UPLOAD"}>
                <div className="space-y-6">
                  <ReviewGrid key={JSON.stringify(draft.entries)} entries={draft.entries} report={draft.validation} saving={busy} onSave={(e) => save(e, "Corrections saved and revalidated.")} />
                  {draft.validation && <ValidationPanel report={draft.validation} />}
                </div>
              </Disclosure>
            </div>
          )}
          <Disclosure title="Automated optimization parameters" icon={<SlidersIcon />}>
            <dl className="grid gap-4 text-sm sm:grid-cols-4">
              <div><dt className="label">Draft</dt><dd className="mt-1 font-semibold">#{draft.id} · {draft.source === "AUTO" ? "auto-generated" : "uploaded"}</dd></div>
              <div><dt className="label">Method</dt><dd className="mt-1 font-semibold">{draft.method ?? "–"}</dd></div>
              <div><dt className="label">Exam window</dt><dd className="mt-1 font-semibold">{(draft.params as { start_date?: string })?.start_date ?? "–"} to {(draft.params as { end_date?: string })?.end_date ?? "–"}</dd></div>
              <div><dt className="label">Rules</dt><dd className="mt-1"><button className="link" onClick={() => nav("/admin/rules")}>Edit rules and solver time limit</button></dd></div>
            </dl>
          </Disclosure>
        </>
      )}
      {draft && !DONE.has(draft.status) && <JobModal title={draft.source === "AUTO" ? "Generating schedule" : "Reading the timetable"} text={draft.source === "AUTO" ? `Evaluating ${Object.keys(meta).length} courses against the active rules and hall capacities…` : "Extracting dates and sessions from the uploaded file…"} progress={draft.progress} />}
      {setup && <Setup year={year} initial={draft?.params ? { start: String((draft.params as { start_date?: string }).start_date ?? ""), end: String((draft.params as { end_date?: string }).end_date ?? "") } : undefined}
        appendTo={appendCtx?.appendTo} missing={appendCtx?.missing}
        onClose={() => { setSetup(false); setAppendCtx(null); }} onStarted={(id) => { setSetup(false); setAppendCtx(null); setNotice(null); void load(id); }} />}
      {gaps && draft && (
        <Modal title="Some semesters have no exam" onClose={() => setGaps(null)}>
          <div className="space-y-4">
            <p className="text-sm">These department and semester pairs have students but no exam in this timetable:</p>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {gaps.map((g) => <li key={`${g.department}-${g.semester}`}>{g.department}, semester {ROMAN_NUMERALS[g.semester - 1]}</li>)}
            </ul>
            <div className="flex flex-wrap justify-end gap-3">
              <Button variant="secondary" onClick={() => { setGaps(null); setNotice("Publish cancelled. The draft is unchanged."); }}>Cancel</Button>
              <Button variant="outline" onClick={() => { setAppendCtx({ appendTo: draft.id, missing: gaps }); setGaps(null); setSetup(true); }}>Upload remaining semesters</Button>
              <Button onClick={() => { setGaps(null); void publish(true); }}>Publish without them</Button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
