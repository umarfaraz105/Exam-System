import { useMemo, useState } from "react";
import { Badge, Button, EmptyState } from "../../components/ui";
import { entriesChanged, needsReview, reviewReasons, rowIssues } from "./issues";
import type { Entry, Report, Shift } from "./types";
import { sessionLabel } from "../../lib/time";

interface Props {
  entries: Entry[];
  report: Report | null;
  saving?: boolean;
  onSave: (entries: Entry[]) => void;
}

/**
 * Editable review grid. Rows needing review (low OCR confidence, missing date/session) are amber,
 * rows with hard-rule violations are red, edited rows carry a "edited" badge. Saving sends corrections;
 * the server revalidates and returns the new report.
 */
export function ReviewGrid({ entries, report, saving, onSave }: Props) {
  const [rows, setRows] = useState<Entry[]>(entries);
  const [flaggedOnly, setFlaggedOnly] = useState(false);
  const dirty = entriesChanged(entries, rows);
  const violations = report?.violations ?? [];

  const visible = useMemo(
    () => rows.map((e, i) => ({ e, i })).filter(({ e, i }) => !flaggedOnly || needsReview(e) || rowIssues(e, i, violations).errors.length > 0),
    [rows, flaggedOnly, violations],
  );
  const flagged = rows.filter(needsReview).length;
  const patch = (i: number, p: Partial<Entry>) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, ...p } : r)));

  if (rows.length === 0) return <EmptyState>No rows were extracted. Add rows manually or re-upload the file.</EmptyState>;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm" aria-live="polite">
          {rows.length} rows · <b>{flagged}</b> need review {dirty && <Badge tone="info">unsaved changes</Badge>}
        </p>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={flaggedOnly} onChange={(e) => setFlaggedOnly(e.target.checked)} /> Show only rows needing attention
        </label>
      </div>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="bg-brand-light text-brand-dark">
            <tr><th className="p-2">#</th><th>Course code</th><th>Date</th><th>Session</th><th>Confidence</th><th>Issues</th></tr>
          </thead>
          <tbody>
            {visible.map(({ e, i }) => {
              const iss = rowIssues(e, i, violations);
              const reasons = needsReview(e) ? reviewReasons(e) : [];
              const tone = iss.errors.length ? "bg-danger/10" : needsReview(e) ? "bg-warn/10" : "";
              return (
                <tr key={i} data-testid={`row-${i}`} data-flagged={needsReview(e)} className={`border-t border-line ${tone}`}>
                  <td className="p-2 text-ink-muted">{i + 1}</td>
                  <td><input aria-label={`Course code row ${i + 1}`} className="w-28 rounded border border-line bg-surface px-2 py-1" value={e.course_code} onChange={(ev) => patch(i, { course_code: ev.target.value.toUpperCase() })} /></td>
                  <td><input aria-label={`Date row ${i + 1}`} type="date" className="rounded border border-line bg-surface px-2 py-1" value={e.date ?? ""} onChange={(ev) => patch(i, { date: ev.target.value || null })} /></td>
                  <td>
                    <select aria-label={`Session row ${i + 1}`} className="rounded border border-line bg-surface px-2 py-1" value={e.shift ?? ""} onChange={(ev) => patch(i, { shift: (ev.target.value || null) as Shift | null })}>
                      <option value="">—</option><option value="MORNING">{sessionLabel("MORNING")}</option><option value="AFTERNOON">{sessionLabel("AFTERNOON")}</option>
                    </select>
                  </td>
                  <td>{e.confidence !== undefined ? `${Math.round(e.confidence * 100)}%` : "—"} {e.edited && <Badge tone="info">edited</Badge>}</td>
                  <td className="space-x-1">
                    {reasons.map((r) => <Badge key={r} tone="warn">{r}</Badge>)}
                    {iss.errors.slice(0, 1).map((v) => <Badge key={v.message} tone="danger">{v.rule.replace(/_/g, " ")}</Badge>)}
                    {iss.errors.length > 1 && <Badge tone="danger">+{iss.errors.length - 1}</Badge>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="flex gap-2">
        <Button onClick={() => onSave(rows)} disabled={!dirty || saving}>{saving ? "Saving…" : "Save corrections"}</Button>
        <Button variant="secondary" onClick={() => setRows(entries)} disabled={!dirty}>Discard</Button>
      </div>
    </div>
  );
}
