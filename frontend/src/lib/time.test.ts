import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { fmtRange, fmtTime, sessionLabel } from "./time";

// The same table the backend test reads: the two implementations cannot drift.
const CASES = JSON.parse(readFileSync(join(__dirname, "../../../shared/time_format_cases.json"), "utf8")) as {
  time: [string | null, string][]; range: [string | null, string | null, string][]; session: [string | null, boolean, string][];
};

describe("12-hour time helpers (shared table)", () => {
  it.each(CASES.time)("fmtTime(%j) = %j", (raw, want) => expect(fmtTime(raw)).toBe(want));
  it.each(CASES.range)("fmtRange(%j, %j) = %j", (s, e, want) => expect(fmtRange(s, e)).toBe(want));
  it.each(CASES.session)("sessionLabel(%j, short=%j) = %j", (raw, short, want) => expect(sessionLabel(raw, short)).toBe(want));
  it("the table has the required edge cases", () => {
    const times = CASES.time.map((r) => r[0]);
    for (const t of ["00:00", "12:00", "12:05", "09:05", "23:59"]) expect(times).toContain(t);
    expect(CASES.range.some((r) => r[0] && r[1] && r[0] < "12:00" && r[1] > "12:00")).toBe(true);
  });
});
