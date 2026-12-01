import { Badge } from "../../components/ui";
import type { Report } from "./types";

/** Hard-rule errors (block publish) and soft warnings (e.g. back-to-back papers), grouped by rule. */
export function ValidationPanel({ report }: { report: Report }) {
  const groups = new Map<string, { severity: "error" | "warning"; items: string[] }>();
  for (const v of report.violations) {
    const g = groups.get(v.rule) ?? { severity: v.severity, items: [] };
    g.items.push(v.message);
    groups.set(v.rule, g);
  }
  return (
    <div className="space-y-3">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        {report.ok ? <Badge tone="ok">Ready to publish</Badge> : <Badge tone="danger">{report.errors} blocking error(s)</Badge>}
        {report.warnings > 0 && <Badge tone="warn">{report.warnings} warning(s)</Badge>}
      </p>
      {[...groups.entries()].map(([rule, g]) => (
        <details key={rule} className="rounded-lg border border-line p-3" open={g.severity === "error"}>
          <summary className="cursor-pointer text-sm font-medium">
            {rule.replace(/_/g, " ")} <Badge tone={g.severity === "error" ? "danger" : "warn"}>{g.items.length}</Badge>
          </summary>
          <ul className="mt-2 max-h-48 list-disc space-y-1 overflow-y-auto pl-5 text-sm text-ink-muted">
            {g.items.map((m, i) => <li key={i}>{m}</li>)}
          </ul>
        </details>
      ))}
    </div>
  );
}
