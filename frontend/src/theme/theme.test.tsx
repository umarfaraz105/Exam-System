import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
// @ts-expect-error plain JS config without types
import tailwind from "../../tailwind.config.js";
import { FileDrop } from "../components/FileDrop";
import { Button } from "../components/ui";
import { StudentPortal } from "../features/portals/StudentPortal";
import { mockFetch } from "../test/helpers";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const SRC = join(__dirname, "..");
const walk = (d: string): string[] => readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(d, e.name)) : /\.(ts|tsx|css)$/.test(e.name) ? [join(d, e.name)] : []));
const sources: Record<string, string> = Object.fromEntries(walk(SRC).map((f) => [f.slice(SRC.length - 4).replace(/\\/g, "/"), readFileSync(f, "utf8")]));
const tokens = sources["/src/theme/tokens.css"];
const stripCssComments = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "");

describe("student token group (change 5)", () => {
  it("is defined in tokens.css, defaulting to the brand tokens, and exposed in the Tailwind theme", () => {
    const css = stripCssComments(tokens);
    for (const [name, target] of [["student-accent", "var(--brand)"], ["student-surface", "var(--surface)"], ["student-header", "var(--brand-dark)"]]) {
      expect(css).toMatch(new RegExp(`--${name}:\\s*${target.replace(/[()]/g, "\\$&")}`));
    }
    const student = tailwind.theme.extend.colors.student;
    expect(student.accent).toContain("--student-accent");
    expect(student.surface).toContain("--student-surface");
    expect(student.header).toContain("--student-header");
    expect(tailwind.theme.extend.backgroundImage["student-gradient"]).toContain("--student-header");
    expect(tailwind.theme.extend.colors.brand.deep).toContain("--brand-deep");
  });
  it("the scan really reads the CSS files", () => {
    expect(tokens).toContain("--brand:");
    expect(sources["/src/index.css"]).toContain("@media print");
  });
  it("the student next-exam header uses the student tokens", async () => {
    mockFetch([
      [/GET .*\/me\/timetable/, { items: [{ course_code: "22CS41", date: "2099-05-18", shift: "MORNING", start_time: "09:30", end_time: "11:30" }] }],
      [/GET .*\/me\/seat/, { seats: [] }], [/GET .*\/me\/courses/, { items: [] }], [/GET .*\/me\/notifications/, { items: [] }],
    ]);
    render(<StudentPortal />);
    const header = await screen.findByLabelText("Next scheduled exam");
    expect(header).toHaveClass("bg-student-gradient", "text-student-surface");
    expect(header.className).not.toMatch(/bg-brand|text-white/);
    expect(await screen.findByRole("button", { name: /Download hall ticket/ })).toHaveClass("min-h-[44px]");
  });
  it("other portals do not use the student tokens", () => {
    const users = Object.entries(sources).filter(([f, s]) => /student-(accent|surface|header|gradient)/.test(s) && !/tokens\.css|tailwind|theme\.test/.test(f)).map(([f]) => f);
    expect(users).toEqual(["/src/features/portals/StudentPortal.tsx"]);
  });
});

describe("no navy and no hard-coded colour left (change 5)", () => {
  const code = Object.entries(sources).filter(([f]) => !/\.test\.tsx?$/.test(f));
  it("no navy anywhere in the source", () => {
    const hits = code.filter(([, s]) => /navy/i.test(stripCssComments(s))).map(([f]) => f);
    expect(hits).toEqual([]);
    expect(JSON.stringify(tailwind)).not.toMatch(/navy/i);
  });
  it("no hex colour in source (tokens.css comments excluded) or in the Tailwind config", () => {
    const hits = code.filter(([, s]) => /#[0-9a-fA-F]{3,8}\b/.test(stripCssComments(s))).map(([f]) => f);
    expect(hits).toEqual([]);
    expect(JSON.stringify(tailwind)).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });
});

describe("keyboard focus and touch targets (change 5)", () => {
  it("the hidden file input's zone shows a brand focus ring", () => {
    render(<FileDrop id="f" accept=".csv" inputLabel="x" file={null} onFile={() => {}} hint="h" />);
    expect(screen.getByTestId("file-drop")).toHaveClass("focus-within:ring-4", "focus-within:ring-brand/25", "focus-within:border-brand");
  });
  it("buttons are at least 44 px tall on phones", () => {
    render(<><Button size="sm">a</Button><Button>b</Button></>);
    for (const b of screen.getAllByRole("button")) expect(b).toHaveClass("max-sm:min-h-[44px]");
  });
});
