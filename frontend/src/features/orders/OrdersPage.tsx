import { useCallback, useEffect, useRef, useState } from "react";
import { api, download, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { Badge, Button, DownloadIcon, EmptyState, ErrorBox, Field, JobModal, Notice, PageHeader, Spinner, StatCard, Tabs, TrashIcon, inputCls, type Tone } from "../../components/ui";
import type { Review } from "../workflow/types";

type OType = "SUPERVISION" | "QP_SETTING" | "VALUATION";
type Tab = OType | "TEMPLATES";
interface Batch { id: number; status: string; total: number; done: number; failed: number; created: number; superseded: number; unchanged: number; progress: number; error: string | null }
interface OrderRow { id: number; order_no: string; revision: number; status: string; faculty: string; department: string | null; issued_at: string | null; viewed_at: string | null; created_at: string | null; error: string | null; items: number }
interface List { counts: Record<string, number>; total: number; items: OrderRow[]; batch: Batch | null }
interface Assignment { id: number; course_code: string; course_name: string; faculty_id: number; faculty: string; department: string | null; due_date: string | null; remarks: string | null }
interface Faculty { id: number; name: string; department: string | null; years: number }
interface Tpl { name: string; used_by: string; source: "custom" | "default"; updated_at: string | null; updated_by: string | null; bytes: number }

const LABEL: Record<OType, string> = { SUPERVISION: "Supervision duty", QP_SETTING: "Question paper setting", VALUATION: "Valuation" };
const TONE: Record<string, Tone> = { GENERATING: "info", GENERATED: "muted", ISSUED: "info", VIEWED: "ok", FAILED: "danger", SUPERSEDED: "muted" };
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString() : "–");

function Assignments({ year, otype }: { year: string; otype: OType }) {
  const [rows, setRows] = useState<Assignment[] | null>(null);
  const [faculty, setFaculty] = useState<Faculty[]>([]);
  const [courses, setCourses] = useState<{ code: string; name: string }[]>([]);
  const [course, setCourse] = useState(""); const [fid, setFid] = useState(""); const [due, setDue] = useState(""); const [remarks, setRemarks] = useState("");
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    api<{ items: Assignment[] }>(`/admin/order-assignments?academic_year=${encodeURIComponent(year)}&order_type=${otype}`).then((r) => setRows(r.items)).catch((e) => setError(errorText(e)));
  }, [year, otype]);
  useEffect(load, [load]);
  useEffect(() => {
    api<{ items: Faculty[] }>("/admin/faculty?size=500").then((r) => setFaculty(r.items)).catch(() => setFaculty([]));
    api<Review>(`/admin/review?academic_year=${encodeURIComponent(year)}`).then((r) => setCourses(r.courses.map((c) => ({ code: c.code, name: c.name })))).catch(() => setCourses([]));
  }, [year]);
  async function add() {
    setError(null);
    try {
      await api("/admin/order-assignments", { method: "POST", json: { academic_year: year, order_type: otype, course_code: course, faculty_id: Number(fid), due_date: due || null, remarks: remarks.trim() || null } });
      setRemarks(""); load();
    } catch (e) { setError(errorText(e)); }
  }
  async function remove(id: number) { setError(null); try { await api(`/admin/order-assignments/${id}`, { method: "DELETE" }); load(); } catch (e) { setError(errorText(e)); } }
  return (
    <section className="rounded-card border border-line bg-surface p-6" aria-label="Assignments">
      <h2 className="text-xs font-bold uppercase tracking-[0.18em]">{otype === "QP_SETTING" ? "Who sets which paper" : "Who evaluates which paper"}</h2>
      <p className="mt-1 text-xs text-ink-muted">One order is generated per faculty member, listing all their courses.{otype === "VALUATION" ? " Scripts are split evenly when a course has several evaluators." : ""}</p>
      <div className="mt-4 grid gap-3 md:grid-cols-[1.4fr_1.4fr_1fr_1.4fr_auto] md:items-end">
        <Field label="Course"><select aria-label="Course" className={inputCls} value={course} onChange={(e) => setCourse(e.target.value)}><option value="">Select…</option>{courses.map((c) => <option key={c.code} value={c.code}>{c.code} · {c.name}</option>)}</select></Field>
        <Field label="Faculty"><select aria-label="Faculty" className={inputCls} value={fid} onChange={(e) => setFid(e.target.value)}><option value="">Select…</option>{faculty.map((f) => <option key={f.id} value={f.id}>{f.name}{f.department ? ` (${f.department})` : ""}</option>)}</select></Field>
        <Field label="Due date"><input aria-label="Due date" type="date" className={inputCls} value={due} onChange={(e) => setDue(e.target.value)} /></Field>
        <Field label="Remarks"><input aria-label="Remarks" className={inputCls} maxLength={300} value={remarks} onChange={(e) => setRemarks(e.target.value)} /></Field>
        <Button onClick={add} disabled={!course || !fid}>Add</Button>
      </div>
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      {!rows ? <Spinner /> : rows.length === 0 ? <p className="mt-4 text-sm text-ink-muted">No assignments yet.</p> : (
        <div className="mt-4 max-h-72 overflow-auto rounded-md border border-line">
          <div className="overflow-x-auto"><table className="w-full min-w-[640px]"><thead className="table-head sticky top-0"><tr><th>Course</th><th>Faculty</th><th>Due</th><th>Remarks</th><th /></tr></thead>
            <tbody className="table-body">{rows.map((a) => (
              <tr key={a.id}><td><b>{a.course_code}</b> <span className="text-ink-muted">{a.course_name}</span></td><td>{a.faculty}</td><td>{a.due_date ?? "–"}</td><td className="text-xs">{a.remarks ?? ""}</td>
                <td className="text-right"><button aria-label={`Remove ${a.course_code} ${a.faculty}`} onClick={() => remove(a.id)} className="rounded p-1.5 text-ink-muted hover:bg-brand-light hover:text-brand"><TrashIcon /></button></td></tr>))}</tbody></table></div>
        </div>
      )}
    </section>
  );
}

function OrdersTab({ year, otype }: { year: string; otype: OType }) {
  const [list, setList] = useState<List | null>(null);
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const load = useCallback(() => {
    api<List>(`/admin/orders?academic_year=${encodeURIComponent(year)}&order_type=${otype}&size=200`).then(setList).catch((e) => setError(errorText(e)));
  }, [year, otype]);
  useEffect(() => { setList(null); load(); }, [load]);
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (batch && (batch.status === "PENDING" || batch.status === "RUNNING")) {
      timer.current = window.setTimeout(() => api<Batch>(`/admin/orders/batches/${batch.id}`).then(setBatch).catch((e) => setError(errorText(e))), 1200);
    } else if (batch) {
      setNotice(batch.status === "DONE" ? `Generation finished: ${batch.created} new, ${batch.unchanged} unchanged, ${batch.superseded} replaced${batch.failed ? `, ${batch.failed} failed` : ""}.` : `Generation failed: ${batch.error ?? "unknown error"}`);
      setBatch(null); load();
    }
    return () => window.clearTimeout(timer.current);
  }, [batch, load]);
  async function generate() {
    setError(null); setNotice(null);
    try { setBatch(await api<Batch>("/admin/orders/generate", { method: "POST", json: { academic_year: year, order_type: otype } })); } catch (e) { setError(errorText(e)); }
  }
  async function issue() {
    setError(null);
    try { const r = await api<{ issued: number }>("/admin/orders/issue", { method: "POST", json: { academic_year: year, order_type: otype } }); setNotice(`${r.issued} order(s) issued; each faculty member has been notified.`); load(); }
    catch (e) { setError(errorText(e)); }
  }
  const dl = (path: string, name: string) => download(path, name).catch((e) => setError(errorText(e)));
  const c = list?.counts ?? {};
  return (
    <div className="space-y-6">
      {otype !== "SUPERVISION" && <Assignments year={year} otype={otype} />}
      {otype === "SUPERVISION" && <Notice tone="info">Supervision orders are built from the published duty roster: one per faculty member, itemised by day and session time.</Notice>}
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={generate} disabled={!!batch}>Generate orders</Button>
        <Button variant="dark" onClick={issue} disabled={!c.GENERATED}>Issue {c.GENERATED ? `${c.GENERATED} ` : ""}generated</Button>
        <Button variant="secondary" onClick={() => dl(`/admin/orders/preview.pdf?academic_year=${encodeURIComponent(year)}&order_type=${otype}`, `preview-${otype.toLowerCase()}.pdf`)}><DownloadIcon />Preview one</Button>
      </div>
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Ready to issue" value={c.GENERATED ?? 0} />
        <StatCard label="Issued, not opened" value={c.ISSUED ?? 0} tone={c.ISSUED ? "warn" : undefined} />
        <StatCard label="Viewed" value={c.VIEWED ?? 0} tone="ok" />
        <StatCard label="Failed" value={c.FAILED ?? 0} tone={c.FAILED ? "danger" : undefined} />
      </div>
      <section className="overflow-hidden rounded-card border border-line bg-surface">
        <h2 className="border-b border-line px-6 py-4 text-xs font-bold uppercase tracking-[0.18em]">{LABEL[otype]} orders ({list?.total ?? 0})</h2>
        {!list ? <Spinner /> : list.items.length === 0 ? <div className="p-6"><EmptyState>No orders yet. Generate them to create one PDF per faculty member.</EmptyState></div> : (
          <div className="max-h-[32rem] overflow-auto">
            <div className="overflow-x-auto"><table className="w-full min-w-[820px]"><thead className="table-head sticky top-0"><tr><th>Order no.</th><th>Faculty</th><th>Items</th><th>Status</th><th>Issued</th><th>Viewed</th><th /></tr></thead>
              <tbody className="table-body">{list.items.map((o) => (
                <tr key={o.id} data-testid={`order-${o.id}`}>
                  <td className="font-mono text-xs font-semibold">{o.order_no}{o.revision > 0 && <Badge tone="warn" className="ml-2">rev {o.revision}</Badge>}</td>
                  <td><p className="font-semibold text-ink">{o.faculty}</p><p className="text-[11px] text-ink-muted">{o.department ?? ""}</p></td>
                  <td>{o.items}</td>
                  <td><Badge tone={TONE[o.status] ?? "muted"}>{o.status}</Badge>{o.error && <p className="mt-1 max-w-[14rem] text-[11px] text-danger">{o.error}</p>}</td>
                  <td className="text-xs">{day(o.issued_at)}</td><td className="text-xs">{day(o.viewed_at)}</td>
                  <td className="text-right">{o.status !== "FAILED" && o.status !== "GENERATING" && <Button variant="ghost" size="sm" aria-label={`Download ${o.order_no}`} onClick={() => dl(`/admin/orders/${o.id}/pdf`, `${o.order_no.replace(/\//g, "-")}.pdf`)}><DownloadIcon /></Button>}</td>
                </tr>))}</tbody></table></div>
          </div>
        )}
      </section>
      {batch && <JobModal title="Generating orders" text={`Rendering ${batch.total || "the"} order PDF(s)…`} progress={batch.progress} />}
    </div>
  );
}

const PLACEHOLDERS: [string, string][] = [
  ["All orders", "institution, college.name, college.address, academic_year, order_no, issue_date, revision, revised, faculty.name / department / email / years / is_hod / is_dean / is_phd, signatory.name / title"],
  ["Supervision", "duties[] (date_text, day, session, session_label, start_time, end_time, start_time_label, end_time_label, duty_label, where, block_no, room_no, building, scope), total_duties, report_minutes_before"],
  ["QP setting", "courses[] (course_code, course_name, department, credits, max_marks, duration, due_date, remarks), total"],
  ["Valuation", "courses[] (…, scripts, exam_date, due_date, remarks), total, total_scripts"],
];

function Templates({ year }: { year: string }) {
  const [rows, setRows] = useState<Tpl[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const load = useCallback(() => { api<{ items: Tpl[] }>("/admin/order-templates").then((r) => setRows(r.items)).catch((e) => setError(errorText(e))); }, []);
  useEffect(load, [load]);
  async function current(name: string) {
    try {
      const t = await api<{ content: string }>(`/admin/order-templates/${name}`);
      const url = URL.createObjectURL(new Blob([t.content], { type: "text/html" }));
      Object.assign(document.createElement("a"), { href: url, download: `${name}.html` }).click();
      URL.revokeObjectURL(url);
    } catch (e) { setError(errorText(e)); }
  }
  async function replace(name: string, file: File | undefined) {
    if (!file) return;
    setError(null); setNotice(null);
    const fd = new FormData(); fd.append("file", file);
    try { await api(`/admin/order-templates/${name}`, { method: "PUT", body: fd }); setNotice(`${name}.html replaced. Generate the orders again to apply it (changed orders get a new revision).`); load(); }
    catch (e) { setError(errorText(e)); }
  }
  async function reset(name: string) {
    setError(null);
    try { await api(`/admin/order-templates/${name}`, { method: "DELETE" }); setNotice(`${name}.html is back to the built-in default.`); load(); }
    catch (e) { setError(errorText(e)); }
  }
  return (
    <div className="space-y-6">
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      <section className="overflow-hidden rounded-card border border-line bg-surface">
        <h2 className="border-b border-line px-6 py-4 text-xs font-bold uppercase tracking-[0.18em]">Order templates</h2>
        {!rows ? <Spinner /> : (
          <ul className="divide-y divide-line">{rows.map((t) => (
            <li key={t.name} data-testid={`tpl-${t.name}`} className="flex flex-wrap items-center gap-4 px-6 py-4">
              <div className="min-w-[12rem] flex-1"><p className="font-mono text-sm font-semibold">{t.name}.html</p><p className="text-xs text-ink-muted">Used by {t.used_by}{t.updated_at ? ` · replaced ${day(t.updated_at)}${t.updated_by ? ` by ${t.updated_by}` : ""}` : ""}</p></div>
              <Badge tone={t.source === "custom" ? "info" : "muted"}>{t.source}</Badge>
              <Button variant="secondary" size="sm" onClick={() => current(t.name)}><DownloadIcon />Current</Button>
              <label className="inline-flex cursor-pointer items-center rounded-md border border-brand px-3 py-1.5 text-xs font-semibold text-brand hover:bg-brand-light">
                Upload replacement<input type="file" accept=".html,.htm,text/html" aria-label={`Replace ${t.name}.html`} className="sr-only" onChange={(e) => replace(t.name, e.target.files?.[0])} /></label>
              {t.source === "custom" && <Button variant="ghost" size="sm" onClick={() => reset(t.name)}>Reset to default</Button>}
            </li>))}</ul>
        )}
      </section>
      <section className="rounded-card border border-line bg-surface p-6">
        <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Placeholders and supported HTML</h2>
        <p className="mt-2 text-sm text-ink-muted">Templates are Jinja2 HTML: use <code>{"{{ faculty.name }}"}</code> for values and <code>{"{% for d in duties %}"}</code> for lists. Every upload is checked (syntax, unknown placeholders, safety) before it is used. Supported tags: h1–h3, p, div, table, ul/ol, hr, img (embedded data: images only), b, i, u, small; classes center, right, justify, muted, small, signature, page-break, plain. Full list in docs/TEMPLATES.md.</p>
        <dl className="mt-4 space-y-2 text-sm">{PLACEHOLDERS.map(([k, v]) => <div key={k} className="grid gap-1 sm:grid-cols-[9rem_1fr]"><dt className="font-semibold">{k}</dt><dd className="font-mono text-xs text-ink-muted">{v}</dd></div>)}</dl>
        <p className="mt-4 text-xs text-ink-muted">Tip: download the current template, edit it, upload it, then use “Preview one” on an order tab ({year}) before generating.</p>
      </section>
    </div>
  );
}

/** Admin: formal orders (question paper setting, supervision duty, valuation) and their templates. */
export function OrdersPage() {
  const { year } = useCycle();
  const [tab, setTab] = useState<Tab>("SUPERVISION");
  return (
    <>
      <PageHeader title="Formal orders" sub={`Generated PDFs, issued to faculty with tracking · ${year}`} />
      <Tabs label="Order types" value={tab} onChange={setTab} tabs={[
        { id: "SUPERVISION", label: "Supervision duty" }, { id: "QP_SETTING", label: "Question paper setting" },
        { id: "VALUATION", label: "Valuation" }, { id: "TEMPLATES", label: "Templates" }]} />
      {tab === "TEMPLATES" ? <Templates year={year} /> : <OrdersTab key={tab} year={year} otype={tab} />}
    </>
  );
}
