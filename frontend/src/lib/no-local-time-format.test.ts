import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..");
const walk = (d: string): string[] => readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(d, e.name)) : /\.(ts|tsx)$/.test(e.name) ? [join(d, e.name)] : []));
const files = walk(SRC).filter((f) => !/\.test\.tsx?$/.test(f) && !/[\\/]lib[\\/]time\.ts$/.test(f)).map((f) => [f.slice(SRC.length - 4).replace(/\\/g, "/"), readFileSync(f, "utf8")] as const);

/** Phase 10D: no screen formats a time or a session on its own; everything goes through src/lib/time.ts. */
describe("no screen formats times or sessions itself (change 8)", () => {
  it("scans real files", () => expect(files.length).toBeGreaterThan(40));
  it("no browser or manual time formatting", () => {
    const bad = /toLocaleTimeString|toTimeString|hour12|getHours\(|Intl\.DateTimeFormat|\.slice\(\s*0\s*,\s*5\s*\)/;
    expect(files.filter(([, s]) => bad.test(s)).map(([f]) => f)).toEqual([]);
  });
  it("no raw start_time / end_time / session / shift is drawn as text", () => {
    const rawTime = /\{[\w.?]*\.(?:start_time|end_time)\}/;
    const rawSession = /(?<=[>\s])\{[\w.?]*\.(?:session|shift)\}/;
    expect(files.filter(([, s]) => rawTime.test(s)).map(([f]) => f)).toEqual([]);
    expect(files.filter(([, s]) => rawSession.test(s)).map(([f]) => f)).toEqual([]);
  });
  it("the old session words are gone from the UI (enum values like AFTERNOON are API data and stay)", () => {
    const words = /forenoon|\bnoon\b|afternoon/i;
    const hits = files.filter(([, s]) => words.test(s.replace(/AFTERNOON/g, ""))).map(([f]) => f);
    expect(hits).toEqual([]);
  });
  it("the FN / AN codes are never drawn as visible text", () => {
    const comment = /^\s*(\/\/|\*|\/\*)/;
    const drawn = />\s*(?:FN|AN)\s*</; // <td>FN</td>, <option>AN</option> or a literal label
    const hits = files.filter(([, s]) => s.split("\n").some((l) => !comment.test(l) && drawn.test(l))).map(([f]) => f);
    expect(hits).toEqual([]);
  });
});
