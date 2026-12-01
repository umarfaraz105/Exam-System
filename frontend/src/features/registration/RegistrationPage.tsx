import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, download, errorText } from "../../api/client";
import { useAuth } from "../../auth/AuthContext";
import { useCycle } from "../../cycle/CycleContext";
import { FileDrop } from "../../components/FileDrop";
import { Badge, Button, Disclosure, EmptyState, ErrorBox, Notice, PageHeader, SearchIcon, SlidersIcon, Spinner, StatCard, Stepper, cx, inputCls } from "../../components/ui";

export interface Row {
  row: number; srn: string; course_code: string; semester: string; registration_type: string;
  errors: string[]; warnings: string[];
}
export interface Upload {
  id: number; department: string; academic_year: string; filename: string; status: string;
  total_rows: number; valid_rows: number; error_rows: number; warning_rows: number; file_error: string | null; duplicate?: boolean;
}
interface Preview extends Upload { rows: Row[]; rows_total: number }
interface DeptRow { department: string; students: number; students_registered: number; status: string }

type Filter = "all" | "errors" | "warnings";

/** Short label for the first problem of a row, shown in the PROBLEM column. */
function problem(r: Row): { label: string; hint: string; tone: "danger" | "warn" } | null {
  const m = r.errors[0] ?? r.warnings[0];
  if (!m) return null;
  const field = m.split(":")[0].trim();
  const label = r.errors.length ? (field.length < 24 ? `Invalid ${field}` : "Invalid row") : "Semester mismatch";
  return { label, hint: m, tone: r.errors.length ? "danger" : "warn" };
}

function toCsv(rows: Row[]): string {
  const q = (s: string) => `"${s.replace(/"/g, '""')}"`;
  return ["row,srn,course_code,semester,registration_type,errors,warnings",
    ...rows.map((r) => [r.row, r.srn, r.course_code, r.semester, r.registration_type, r.errors.join("; "), r.warnings.join("; ")].map((v) => q(String(v))).join(","))].join("\n");
}

/**
 * Upload -> validate -> fix errors -> confirm. Used by the admin Registration step and (embedded) by the HOD portal.
 * HODs upload for their own department only; admins pick a department or leave it blank for cross-department electives.
 */
export function RegistrationWorkflow({ embedded = false, onSaved }: { embedded?: boolean; onSaved?: () => void }) {
  const { user } = useAuth();
  const { year } = useCycle();
  const isAdmin = user?.role === "ADMIN";
  const [dept, setDept] = useState("");
  const [depts, setDepts] = useState<DeptRow[] | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [up, setUp] = useState<Upload | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [ack, setAck] = useState(false);
  const [partial, setPartial] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  const loadDepts = useCallback(() => {
    if (!isAdmin) return;
    api<{ departments: DeptRow[] }>(`/admin/registration/status?academic_year=${encodeURIComponent(year)}`).then((r) => setDepts(r.departments)).catch(() => setDepts([]));
  }, [isAdmin, year]);
  useEffect(loadDepts, [loadDepts]);

  const loadPreview = useCallback(async (id: number) => {
    const p = await api<Preview>(`/registration/uploads/${id}?size=500`);
    setPreview(p); setUp(p);
    return p;
  }, []);

  useEffect(() => {
    window.clearTimeout(timer.current);
    if (up?.status === "PROCESSING") timer.current = window.setTimeout(() => loadPreview(up.id).catch((e) => setError(errorText(e))), 1500);
    return () => window.clearTimeout(timer.current);
  }, [up, loadPreview]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) { setError("Choose a CSV or PDF file first"); return; }
    if (file.size > 10 * 1024 * 1024) { setError("The file is larger than 10 MB"); return; }
    setBusy(true); setError(null); setResult(null); setPreview(null); setAck(false); setPartial(false);
    try {
      const fd = new FormData();
      fd.append("file", file); fd.append("academic_year", year);
      if (isAdmin && dept) fd.append("department", dept);
      const u = await api<Upload>("/registration/uploads", { method: "POST", body: fd });
      setUp(u);
      if (u.status !== "PROCESSING") await loadPreview(u.id);
    } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }

  async function confirm() {
    if (!up) return;
    setBusy(true); setError(null);
    try {
      const q = new URLSearchParams({ allow_partial: String(partial), confirm_warnings: String(ack) });
      const r = await api<{ inserted: number; already_present: number; skipped_invalid: number }>(`/registration/uploads/${up.id}/confirm?${q}`, { method: "POST" });
      setResult(`Saved: ${r.inserted} new, ${r.already_present} already present, ${r.skipped_invalid} skipped.`);
      await loadPreview(up.id);
      loadDepts(); onSaved?.();
    } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }

  const q = query.trim().toLowerCase();
  const rows = (preview?.rows ?? [])
    .filter((r) => filter === "all" || (filter === "errors" ? r.errors.length : r.warnings.length))
    .filter((r) => !q || `${r.row} ${r.srn} ${r.course_code} ${r.errors.join(" ")} ${r.warnings.join(" ")}`.toLowerCase().includes(q));
  const canConfirm = !!preview && preview.status === "PREVIEW" && (preview.warning_rows === 0 || ack) && (preview.error_rows === 0 || partial);
  const stage = !preview ? 0 : preview.status === "SAVED" ? 4 : preview.error_rows > 0 && !partial ? 2 : 3;
  const problems = (preview?.rows ?? []).filter((r) => r.errors.length || r.warnings.length);

  return (
    <div className="space-y-6">
      {!embedded && <Stepper steps={["Upload", "Validate", "Fix errors", "Confirm"]} current={Math.min(stage, 3)} />}
      <div className={cx("grid grid-cols-1 gap-6", isAdmin && !embedded && "lg:grid-cols-[2fr_1fr]")}>
        <form onSubmit={submit} className="rounded-card border border-line bg-surface px-6 py-8">
          <FileDrop id="reg-file" accept=".csv,.pdf" inputLabel="Registration file: CSV (preferred) or text PDF" file={file} onFile={setFile} hint="CSV (preferred) or text PDF · max 10 MB" />
          <div className="mx-auto mt-5 max-w-md space-y-3">
            {isAdmin ? (
              <label className="block"><span className="sr-only">Department</span>
                <select aria-label="Department" className={inputCls} value={dept} onChange={(e) => setDept(e.target.value)}>
                  <option value="">All departments (cross-department electives)</option>
                  {(depts ?? []).map((d) => <option key={d.department} value={d.department}>{d.department}</option>)}
                </select>
              </label>
            ) : (
              <label className="block"><span className="label mb-1.5 block">Department</span><input aria-label="Department" className={inputCls} value={user?.department ?? ""} disabled /></label>
            )}
            <Button type="submit" size="lg" className="w-full" disabled={busy}>{busy && !preview ? "Uploading…" : "Upload and validate"}</Button>
            <button type="button" className="link mx-auto block" onClick={() => download("/registration/template.csv", "registration_template.csv").catch((e) => setError(errorText(e)))}>Download CSV template</button>
          </div>
        </form>
        {isAdmin && !embedded && (
          <section className="rounded-card border border-line bg-surface p-6" aria-label="Department status">
            <h2 className="label tracking-[0.2em]">Department status</h2>
            {!depts ? <Spinner /> : (
              <ul className="mt-5 space-y-3">
                {depts.map((d) => (
                  <li key={d.department} className={cx("flex items-center justify-between rounded-md border px-4 py-3 text-sm font-semibold", d.status === "COMPLETE" ? "border-ok/30 bg-ok/5" : "border-line bg-surface-alt/60")}>
                    <span>{d.department} <span className="ml-1 text-xs font-normal text-ink-muted">{d.students_registered}/{d.students}</span></span>
                    {d.status === "COMPLETE" ? <Badge tone="ok">Done</Badge> : d.status === "PARTIAL" ? <Badge tone="info">Partial</Badge> : <Badge tone="muted">Pending</Badge>}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </div>

      {error && <ErrorBox message={error} />}
      {up?.status === "PROCESSING" && <Spinner label="Large file: parsing in the background…" />}
      {up?.status === "FAILED" && <ErrorBox message={up.file_error ?? "The file could not be read"} />}

      {preview && preview.status !== "PROCESSING" && preview.status !== "FAILED" && (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard label="Rows OK" value={preview.valid_rows.toLocaleString()} />
            <StatCard label="Warnings" value={preview.warning_rows} tone="warn" />
            <StatCard label="Errors" value={preview.error_rows} tone="danger" />
          </div>
          {preview.duplicate && <Notice tone="info">This exact file was uploaded before; showing the earlier result.</Notice>}
          <section className="overflow-hidden rounded-card border border-line bg-surface">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line border-l-4 border-l-brand bg-brand-light/40 px-6 py-4">
              <h2 className="text-xs font-bold uppercase tracking-[0.18em] text-brand-dark">Validation details</h2>
              <div className="flex flex-wrap items-center gap-2">
                <label className="relative"><span className="sr-only">Search rows</span>
                  <SearchIcon className="pointer-events-none absolute left-2.5 top-2.5 text-ink-muted" />
                  <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search rows…" className="w-44 rounded-md border border-line py-1.5 pl-8 pr-2 text-xs focus:border-brand focus:outline-none" />
                </label>
                <div role="tablist" aria-label="Filter rows" className="flex rounded-md border border-line text-[11px] font-bold uppercase tracking-wider">
                  {(["all", "errors", "warnings"] as Filter[]).map((f) => (
                    <button key={f} role="tab" aria-selected={filter === f} onClick={() => setFilter(f)} className={cx("px-3 py-1.5", filter === f ? "bg-brand text-white" : "text-ink-muted hover:bg-surface-alt")}>{f}</button>
                  ))}
                </div>
                <Button variant="outline" size="sm" disabled={!problems.length} onClick={() => {
                  const url = URL.createObjectURL(new Blob([toCsv(problems)], { type: "text/csv" }));
                  Object.assign(document.createElement("a"), { href: url, download: `registration-errors-${preview.id}.csv` }).click();
                  URL.revokeObjectURL(url);
                }}>Export errors</Button>
              </div>
            </div>
            {rows.length === 0 ? <div className="p-6"><EmptyState>No rows in this view.</EmptyState></div> : (
              <div className="max-h-[28rem] overflow-auto">
                <div className="overflow-x-auto"><table className="w-full min-w-[720px]">
                  <thead className="table-head sticky top-0"><tr><th>Row</th><th>SRN</th><th>Course</th><th>Sem</th><th>Type</th><th>Problem</th><th>Fix hint</th></tr></thead>
                  <tbody className="table-body">
                    {rows.map((r) => {
                      const p = problem(r);
                      return (
                        <tr key={r.row} data-testid={`reg-row-${r.row}`} className={cx("align-top", r.errors.length ? "bg-danger/10" : r.warnings.length ? "bg-warn/10" : "")}>
                          <td className="text-ink-muted">{r.row}</td><td className="font-semibold text-ink">{r.srn}</td><td>{r.course_code}</td><td>{r.semester}</td><td>{r.registration_type}</td>
                          <td>{p ? <span className={cx("text-[11px] font-bold uppercase", p.tone === "danger" ? "text-danger" : "text-warn")}>{p.label}</span> : <Badge tone="ok">OK</Badge>}</td>
                          <td className="max-w-md space-y-0.5 italic text-ink-muted">
                            {r.errors.map((m) => <div key={m} className="text-danger">{m}</div>)}
                            {r.warnings.map((m) => <div key={m} className="text-warn">{m}</div>)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table></div>
              </div>
            )}
          </section>

          {preview.status === "PREVIEW" && (
            <section className="space-y-3 rounded-card border border-line bg-surface p-6" aria-label="Confirm">
              <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Confirm and save</h2>
              {preview.warning_rows > 0 && (
                <label className="flex items-start gap-3 text-sm"><input type="checkbox" className="mt-1 accent-[rgb(var(--brand))]" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                  <span>I confirm the {preview.warning_rows} semester mismatch(es) are intended. (Backlog/repeat papers should be marked BACKLOG or REPEAT in the file.)</span></label>)}
              {preview.error_rows > 0 && (
                <label className="flex items-start gap-3 text-sm"><input type="checkbox" className="mt-1 accent-[rgb(var(--brand))]" checked={partial} onChange={(e) => setPartial(e.target.checked)} />
                  <span>Save only the valid rows and skip the {preview.error_rows} row(s) with errors.</span></label>)}
              <Button onClick={confirm} disabled={!canConfirm || busy}>Confirm and save</Button>
            </section>
          )}
          {result && <Notice>{result}</Notice>}
        </>
      )}
      {!embedded && (
        <Disclosure title="Advanced technical settings" icon={<SlidersIcon />}>
          <dl className="grid gap-4 text-sm sm:grid-cols-3">
            <div><dt className="label">Exam cycle</dt><dd className="mt-1 font-semibold">{year} (change it in the header)</dd></div>
            <div><dt className="label">Accepted formats</dt><dd className="mt-1">CSV with columns srn, course_code, semester, academic_year, registration_type; text-layer PDF</dd></div>
            <div><dt className="label">Large files</dt><dd className="mt-1">Parsed in the background; this screen refreshes until the preview is ready</dd></div>
          </dl>
        </Disclosure>
      )}
    </div>
  );
}

/** Admin step 1 of 7. */
export function RegistrationPage() {
  const nav = useNavigate();
  const { user } = useAuth();
  if (!user) return <Spinner />;
  if (user.role !== "ADMIN") return <RegistrationWorkflow embedded />;
  return (
    <>
      <PageHeader title="Course registration" step={1} state={<Badge tone="info">In progress</Badge>}>
        <Button variant="outline" onClick={() => nav("/admin")}>Back</Button>
        <Button variant="dark" onClick={() => nav("/admin/review")}>Next step</Button>
      </PageHeader>
      <RegistrationWorkflow />
    </>
  );
}
