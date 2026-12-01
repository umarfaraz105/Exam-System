import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { download, errorText } from "../../api/client";
import { useCycle } from "../../cycle/CycleContext";
import { BackIcon, Button, CalendarIcon, DownloadIcon, ErrorBox, Notice, PageHeader, UsersIcon, BuildingIcon } from "../../components/ui";

interface Deliverable { 
  id: string; 
  title: string; 
  text: string; 
  icon: JSX.Element; 
  formats: { label: string; path: string; ext: string }[];
  hasGrouping?: boolean; // indicates if this report supports grouping options
}

/** Final examination outputs of the selected cycle: timetable, seating plans, duty rosters, workload; or everything as one zip. */
export function ReportsPage() {
  const nav = useNavigate();
  const { year } = useCycle();
  const y = encodeURIComponent(year);
  const [fmt, setFmt] = useState<Record<string, number>>({});
  const [groupBy, setGroupBy] = useState<Record<string, string>>({ timetable: "semester" }); // default to semester grouping
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const items: Deliverable[] = [
    { 
      id: "timetable", 
      title: "Final timetable", 
      text: "Official schedule for all departments and exam sessions, with student counts.", 
      icon: <CalendarIcon />,
      hasGrouping: true,
      formats: [
        { label: "PDF format", path: `/reports/timetable.pdf?academic_year=${y}`, ext: "pdf" }, 
        { label: "CSV (Excel)", path: `/reports/timetable.csv?academic_year=${y}`, ext: "csv" }
      ] 
    },
    { id: "seating", title: "Seating plans", text: "Hall-wise student charts for posting on exam boards, from the confirmed seating.", icon: <BuildingIcon />,
      formats: [{ label: "PDF format", path: `/reports/seating.pdf?academic_year=${y}`, ext: "pdf" }, { label: "CSV (Excel)", path: `/reports/seating.csv?academic_year=${y}`, ext: "csv" }] },
    { id: "duty-roster", title: "Duty rosters", text: "Invigilation schedule by session: DCS, squad, relievers and room supervisors.", icon: <UsersIcon />,
      formats: [{ label: "CSV (Excel)", path: `/reports/duty-roster.csv?academic_year=${y}`, ext: "csv" }, { label: "PDF format", path: `/reports/duty-roster.pdf?academic_year=${y}`, ext: "pdf" }] },
    { id: "faculty-workload", title: "Faculty workload", text: "Duties per faculty member by type, for fairness review and records.", icon: <UsersIcon />,
      formats: [{ label: "CSV (Excel)", path: `/reports/faculty-workload.csv?academic_year=${y}`, ext: "csv" }] },
  ];
  async function get(id: string, path: string, name: string) {
    setBusy(id); setError(null); setDone(null);
    try { 
      // Add grouping parameter for timetable PDFs
      let finalPath = path;
      if (id === "timetable" && path.includes(".pdf") && groupBy[id]) {
        finalPath = `${path}&group_by=${groupBy[id]}`;
      }
      await download(finalPath, name); 
      setDone(`${name} downloaded.`); 
    } catch (e) { 
      setError(errorText(e)); 
    } finally { 
      setBusy(null); 
    }
  }
  return (
    <>
      <PageHeader title="Generated reports" sub={`Final examination outputs · ${year}`}>
        <Button variant="dark" size="lg" disabled={busy !== null} onClick={() => get("bundle", `/reports/bundle.zip?academic_year=${y}`, `exam-deliverables-${year}.zip`)}>
          <DownloadIcon />{busy === "bundle" ? "Preparing…" : "Bulk export all deliverables"}</Button>
      </PageHeader>
      {error && <ErrorBox message={error} />}
      {done && <Notice>{done}</Notice>}
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-4">
        {items.map((d) => {
          const f = d.formats[fmt[d.id] ?? 0];
          const isPdfFormat = f.ext === "pdf";
          const showGrouping = d.hasGrouping && isPdfFormat;
          
          return (
            <section key={d.id} className="flex flex-col rounded-card border border-line bg-surface p-6">
              <div className="flex items-center gap-4"><span className="flex h-11 w-11 items-center justify-center rounded-lg bg-surface-alt text-brand">{d.icon}</span>
                <h2 className="text-sm font-bold uppercase tracking-wider">{d.title}</h2></div>
              <p className="mt-5 flex-1 text-xs text-ink-muted">{d.text}</p>
              
              {/* Format selector */}
              <div className="mt-5 flex gap-2">
                <select aria-label={`${d.title} format`} value={fmt[d.id] ?? 0} onChange={(e) => setFmt((s) => ({ ...s, [d.id]: Number(e.target.value) }))}
                  className="min-w-0 flex-1 rounded-md border border-line bg-surface-alt px-3 text-[11px] font-bold uppercase tracking-wider">
                  {d.formats.map((x, i) => <option key={x.label} value={i}>{x.label}</option>)}
                </select>
                <Button variant="dark" aria-label={`Download ${d.title}`} disabled={busy !== null} onClick={() => get(d.id, f.path, `${d.id}-${year}.${f.ext}`)}><DownloadIcon /></Button>
              </div>
              
              {/* Grouping selector for timetable PDFs */}
              {showGrouping && (
                <div className="mt-3">
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-ink-muted mb-1.5">
                    PDF Layout
                  </label>
                  <select 
                    aria-label="Timetable grouping" 
                    value={groupBy[d.id] || "semester"} 
                    onChange={(e) => setGroupBy((s) => ({ ...s, [d.id]: e.target.value }))}
                    className="w-full rounded-md border border-line bg-surface px-3 py-2 text-xs"
                  >
                    <option value="semester">By Semester (1, 2, 3, 4...)</option>
                    <option value="year">By Year (1-2, 3-4, 5-6, 7-8)</option>
                    <option value="none">No Grouping (flat list)</option>
                  </select>
                </div>
              )}
            </section>
          );
        })}
      </div>
      <p className="text-xs text-ink-muted">Block-wise attendance sheets and hall tickets are on the Seating step (per hall). Reports cover only published or confirmed data; an empty report means that step is not finished yet.</p>
      <div className="flex justify-end"><Button variant="secondary" size="lg" className="rounded-full shadow-lg" onClick={() => nav("/admin")}><BackIcon />Back to dashboard</Button></div>
    </>
  );
}
