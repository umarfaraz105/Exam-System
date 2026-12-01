import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { Badge, BookIcon, BuildingIcon, Button, Disclosure, EditIcon, EmptyState, ErrorBox, Modal, Notice, PageHeader, SearchIcon, SlidersIcon, Spinner, StatCard, UsersIcon, cx, inputCls } from "../../components/ui";
import type { Clashes, Review, ReviewCourse, SignOffs } from "../workflow/types";
import { sessionLabel } from "../../lib/time";

function EditCourse({ c, onClose, onSaved }: { c: ReviewCourse; onClose: () => void; onSaved: (msg: string) => void }) {
  const [name, setName] = useState(c.name);
  const [credits, setCredits] = useState(String(c.credits));
  const [design, setDesign] = useState(c.is_design);
  const [elective, setElective] = useState(c.is_elective);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    const n = Number(credits);
    if (!Number.isInteger(n) || n < 1 || n > 10) { setError("Credits must be a whole number from 1 to 10"); return; }
    try {
      await api(`/admin/courses/${c.code}`, { method: "PUT", json: { name: name.trim(), credits: n, is_design: design, is_elective: elective } });
      onSaved(`${c.code} saved. Duration and marks follow the credit rules.`);
    } catch (e) { setError(errorText(e)); }
  }
  return (
    <Modal title={`Edit ${c.code}`} onClose={onClose}>
      <div className="space-y-4">
        <label className="block"><span className="label mb-1.5 block">Course name</span><input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="block"><span className="label mb-1.5 block">Credits</span><input className={inputCls} type="number" min={1} max={10} value={credits} onChange={(e) => setCredits(e.target.value)} /></label>
        <label className="flex items-center gap-3 text-sm"><input type="checkbox" checked={design} onChange={(e) => setDesign(e.target.checked)} />Design paper (uses the design duration and marks)</label>
        <label className="flex items-center gap-3 text-sm"><input type="checkbox" checked={elective} onChange={(e) => setElective(e.target.checked)} />Elective</label>
        {error && <ErrorBox message={error} />}
        <div className="flex justify-end gap-3"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={save}>Save course</Button></div>
      </div>
    </Modal>
  );
}

function ClashMatrix({ data }: { data: Clashes }) {
  const max = Math.max(1, ...data.matrix.flat().map((v) => v ?? 0));
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] border-collapse text-center text-xs">
        <thead><tr><th className="border border-line bg-surface-alt p-3" />
          {data.courses.map((c) => <th key={c.code} scope="col" title={c.name} className="border border-line bg-surface-alt p-3 font-semibold uppercase tracking-wider text-ink-muted">{c.code}</th>)}</tr></thead>
        <tbody>
          {data.courses.map((r, i) => (
            <tr key={r.code}>
              <th scope="row" title={r.name} className="border border-line bg-surface-alt/60 p-3 text-left font-bold uppercase">{r.code}</th>
              {data.matrix[i].map((v, j) => {
                const high = v !== null && v > 0 && v >= max * 0.5;
                return <td key={j} aria-label={`${r.code} and ${data.courses[j].code}: ${v ?? "same course"}`}
                  className={cx("border border-line p-3", v === null ? "bg-line/50" : high ? "bg-brand-light font-bold text-brand" : v > 0 ? "font-semibold text-charcoal" : "text-ink-muted")}>{v ?? ""}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-[11px] italic text-ink-muted">Each cell counts the students registered for both courses. Red cells (half of the largest overlap or more) must sit in different sessions; the timetable solver already enforces this for every pair.</p>
    </div>
  );
}

/** Admin step 2 of 7: master course list (duration/marks from the credit rules), clash matrix, finalize. */
export function ReviewPage() {
  const { year } = useCycle();
  const nav = useNavigate();
  const [data, setData] = useState<Review | null>(null);
  const [clash, setClash] = useState<Clashes | null>(null);
  const [signs, setSigns] = useState<SignOffs>({});
  const [q, setQ] = useState("");
  const [dept, setDept] = useState("");
  const [onlyReview, setOnlyReview] = useState(false);
  const [edit, setEdit] = useState<ReviewCourse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(() => {
    const y = encodeURIComponent(year);
    api<Review>(`/admin/review?academic_year=${y}`).then(setData).catch((e) => setError(errorText(e)));
    api<SignOffs>(`/admin/workflow/steps?academic_year=${y}`).then(setSigns).catch(() => setSigns({}));
  }, [year]);
  useEffect(() => { setData(null); load(); }, [load]);
  useEffect(() => {
    const p = new URLSearchParams({ academic_year: year, limit: "8" });
    if (dept) p.set("department", dept);
    api<Clashes>(`/admin/review/clashes?${p}`).then(setClash).catch(() => setClash(null));
  }, [year, dept]);

  const depts = useMemo(() => [...new Set((data?.courses ?? []).map((c) => c.department))].sort(), [data]);
  const needs = (data?.courses ?? []).filter((c) => c.status === "REVIEW_NEEDED").length;
  const rows = (data?.courses ?? []).filter((c) => (!dept || c.department === dept) && (!onlyReview || c.status === "REVIEW_NEEDED")
    && (!q || `${c.code} ${c.name}`.toLowerCase().includes(q.toLowerCase())));
  const finalized = !!signs.review;

  async function finalize(done: boolean) {
    setError(null); setNotice(null);
    try {
      await api(`/admin/workflow/steps/review`, { method: "PUT", json: { academic_year: year, done } });
      setNotice(done ? "Exam data finalized. Next: confirm the scheduling rules." : "Review reopened.");
      load();
    } catch (e) { setError(errorText(e)); }
  }

  return (
    <>
      <PageHeader title="Review exam data" step={2} state={finalized ? <Badge tone="ok">Finalized</Badge> : <Badge tone="warn">Pending approval</Badge>}>
        <Button variant="outline" onClick={() => nav("/admin/registration")}>Back</Button>
        {finalized ? <Button variant="secondary" onClick={() => finalize(false)}>Reopen review</Button>
          : <Button onClick={() => finalize(true)} disabled={!data || data.totals.courses === 0}>Finalize data</Button>}
      </PageHeader>
      {error && <ErrorBox message={error} />}
      {notice && <Notice>{notice}</Notice>}
      {finalized && <Notice tone="info">Finalized by {signs.review.done_by ?? "an admin"} on {signs.review.done_at.slice(0, 10)}.</Notice>}
      {!data ? <Spinner /> : data.totals.courses === 0 ? <EmptyState icon={<BookIcon />}>No registrations for {year} yet. Upload them on the Registration step first.</EmptyState> : (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard label="Total students" value={data.totals.students.toLocaleString()} icon={<UsersIcon />} />
            <StatCard label="Total courses" value={data.totals.courses} icon={<BookIcon />} />
            <StatCard label="Departments" value={data.totals.departments} icon={<BuildingIcon />} />
          </div>
          <section className="overflow-hidden rounded-card border border-line bg-surface">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-6 py-4">
              <h2 className="text-xs font-bold uppercase tracking-[0.18em]">Master course list</h2>
              <div className="flex flex-wrap items-center gap-2">
                <label className="relative"><span className="sr-only">Search code or name</span>
                  <SearchIcon className="pointer-events-none absolute left-2.5 top-2.5 text-ink-muted" />
                  <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search code/name…" className="w-48 rounded-md border border-line py-1.5 pl-8 pr-2 text-xs focus:border-brand focus:outline-none" />
                </label>
                <select aria-label="Department filter" value={dept} onChange={(e) => setDept(e.target.value)} className="rounded-md border border-line py-1.5 pl-2 pr-7 text-[11px] font-bold uppercase tracking-wider">
                  <option value="">All depts</option>{depts.map((d) => <option key={d}>{d}</option>)}
                </select>
                <button aria-pressed={onlyReview} onClick={() => setOnlyReview((v) => !v)} className={cx("rounded-md px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider", onlyReview ? "bg-brand text-white" : "bg-ink text-white")}>Needs review ({needs})</button>
              </div>
            </div>
            <div className="max-h-[30rem] overflow-auto">
              <div className="overflow-x-auto"><table className="w-full min-w-[820px]">
                <thead className="table-head sticky top-0"><tr><th>Code</th><th>Course name</th><th>Type</th><th>Credits</th><th>Duration</th><th>Marks</th><th>Session</th><th>Students</th><th>Status</th><th className="!text-right">Actions</th></tr></thead>
                <tbody className="table-body">
                  {rows.map((c) => (
                    <tr key={c.code} data-testid={`course-${c.code}`}>
                      <td className="font-bold text-ink">{c.code}</td><td className="font-medium">{c.name}</td>
                      <td className="text-[11px] font-semibold uppercase text-ink-muted">{c.type}</td><td>{c.credits}</td>
                      <td className="font-mono">{c.duration_minutes}m</td><td>{c.max_marks}</td>
                      <td className="font-semibold">{c.session ? `${c.session.date.slice(5)} ${sessionLabel(c.session.session, true)}` : "–"}</td>
                      <td>{c.students}</td>
                      <td>{c.status === "VERIFIED" ? <span className="text-[11px] font-bold uppercase text-ok">Verified</span> : <span title={c.issues.join("; ")}><Badge tone="dark">Review needed</Badge></span>}
                        {c.issues.length > 0 && <p className="mt-1 max-w-[14rem] text-[11px] text-ink-muted">{c.issues.join("; ")}</p>}</td>
                      <td className="text-right"><button aria-label={`Edit ${c.code}`} onClick={() => setEdit(c)} className={cx("rounded p-1.5 hover:bg-surface-alt", c.status === "REVIEW_NEEDED" ? "text-brand" : "text-ink-muted")}><EditIcon /></button></td>
                    </tr>
                  ))}
                  {rows.length === 0 && <tr><td colSpan={10} className="py-8 text-center text-ink-muted">No courses match.</td></tr>}
                </tbody>
              </table></div>
            </div>
          </section>
          <section className="rounded-card border border-line bg-surface p-6">
            <h2 className="mb-5 text-xs font-bold uppercase tracking-[0.18em]">Course clash matrix (shared students)</h2>
            {clash && clash.courses.length > 1 ? <ClashMatrix data={clash} /> : <EmptyState>Not enough courses to compare.</EmptyState>}
          </section>
          <Disclosure title="Scheduling conflict logic" icon={<SlidersIcon />}>
            <p className="max-w-2xl text-sm">Two courses that share any student can never be in the same session (rule <b>one paper per day</b>, a hard rule). The minimum gap between a student's papers is a soft rule and is only reported. Turn rules on or off and change their values on the <button className="link" onClick={() => nav("/admin/rules")}>Rules</button> step.</p>
          </Disclosure>
        </>
      )}
      {edit && <EditCourse c={edit} onClose={() => setEdit(null)} onSaved={(m) => { setEdit(null); setNotice(m); load(); }} />}
    </>
  );
}
