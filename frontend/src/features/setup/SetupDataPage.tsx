import { useState } from "react";
import { api, download, errorText } from "../../api/client";
import { Card, ErrorBox, PageHeader } from "../../components/ui";

type InitialPassword = { srn: string; email: string; password: string };
type Result = Record<string, unknown>;

const LABELS: Record<string, string> = {
  total: "Rows imported",
  created: "New",
  updated: "Updated",
  accounts_created: "Student logins created",
};

/** The initial passwords are returned once. Save them as a CSV before leaving this page. */
function passwordsCsv(rows: InitialPassword[]): string {
  const esc = (v: string) => `"${v.replace(/"/g, '""')}"`;
  return ["srn,email,initial_password", ...rows.map((r) => [r.srn, r.email, r.password].map(esc).join(","))].join("\n") + "\n";
}

function savePasswords(rows: InitialPassword[]) {
  const url = URL.createObjectURL(new Blob([passwordsCsv(rows)], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "student-initial-passwords.csv";
  a.click();
  URL.revokeObjectURL(url);
}

interface ImportCardProps {
  step: number;
  title: string;
  columns: string;
  endpoint: string;
  templatePath?: string;
  templateName?: string;
  done: string;
}

/** One CSV import. Any row error rejects the whole file; the message names the row and the column. */
function ImportCard({ step, title, columns, endpoint, templatePath, templateName, done }: ImportCardProps) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);

  async function submit() {
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      setResult(await api<Result>(endpoint, { method: "POST", body: fd }));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card label={`Step ${step} · ${title}`}>
      <div className="space-y-4">
        <p className="text-sm text-ink-muted">Columns: <span className="font-mono text-xs text-ink">{columns}</span></p>
        <input
          type="file"
          accept=".csv,text/csv"
          aria-label={`${title} CSV file`}
          className="block w-full text-sm file:mr-3 file:rounded-md file:border-0 file:bg-brand-light file:px-3 file:py-2 file:font-semibold file:text-brand-dark"
          onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); setError(null); }}
        />
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={!file || busy}
            onClick={submit}
            className="min-h-[44px] rounded-lg bg-brand px-5 text-sm font-semibold text-brand-contrast shadow-sm hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-45 sm:min-h-[40px]"
          >
            {busy ? "Importing…" : `Import ${title.toLowerCase()}`}
          </button>
          {templatePath && templateName && (
            <button
              type="button"
              onClick={() => download(templatePath, templateName).catch((e) => setError(errorText(e)))}
              className="min-h-[44px] text-sm font-semibold text-brand hover:underline sm:min-h-0"
            >
              Download template
            </button>
          )}
        </div>
        {error && <ErrorBox message={error} />}
        {result && (
          <div role="status" className="rounded-lg border border-line bg-surface-alt p-4 text-sm">
            <p className="font-semibold text-ink">{done}</p>
            <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-4">
              {Object.entries(result)
                .filter(([k, v]) => k !== "status" && LABELS[k] && typeof v !== "object")
                .map(([k, v]) => (
                  <div key={k}>
                    <dt className="text-xs text-ink-muted">{LABELS[k]}</dt>
                    <dd className="font-semibold text-ink">{String(v)}</dd>
                  </div>
                ))}
            </dl>
            {Array.isArray(result.initial_passwords) && result.initial_passwords.length > 0 && (
              <div className="mt-4 space-y-3">
                <p className="font-semibold text-brand-dark">
                  Save these now. They are shown only once. {result.initial_passwords.length} new student logins.
                </p>
                <button
                  type="button"
                  onClick={() => savePasswords(result.initial_passwords as InitialPassword[])}
                  className="min-h-[44px] rounded-lg border border-brand px-4 text-sm font-semibold text-brand hover:bg-brand-light sm:min-h-[40px]"
                >
                  Download passwords (CSV)
                </button>
                <div className="max-h-64 overflow-auto rounded-md border border-line bg-surface">
                  <table className="w-full min-w-[480px] text-left text-xs">
                    <thead className="table-head sticky top-0">
                      <tr><th>SRN</th><th>Email</th><th>Initial password</th></tr>
                    </thead>
                    <tbody>
                      {(result.initial_passwords as InitialPassword[]).map((r) => (
                        <tr key={r.srn}><td className="font-mono">{r.srn}</td><td>{r.email}</td><td className="font-mono">{r.password}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

/** Admin setup: the catalog and student list must be loaded before registrations and the timetable. */
export function SetupDataPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Setup data"
        sub="Load in this order: 1 course catalog, 2 student list, 3 faculty list, then registrations and the timetable."
      />
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-2">
        <ImportCard
          step={1}
          title="Course catalog"
          columns="course_code, name, department, credits, is_elective, is_design, marks (optional)"
          endpoint="/admin/courses/import"
          templatePath="/admin/courses/template"
          templateName="course-catalog-template.csv"
          done="Course catalog loaded."
        />
        <ImportCard
          step={2}
          title="Student list"
          columns="srn, name, department, branch, semester, email"
          endpoint="/admin/students/import"
          done="Student list loaded. Each student now has a login with an initial password shown once."
        />
        <ImportCard
          step={3}
          title="Faculty list"
          columns="name, email, department, years_of_experience, is_hod, is_phd, is_dean (optional)"
          endpoint="/admin/faculty/import"
          templatePath="/admin/faculty/template"
          templateName="faculty-list-template.csv"
          done="Faculty list loaded. New accounts use the default password Passw0rd! — remind them to change it."
        />
      </div>
    </div>
  );
}
