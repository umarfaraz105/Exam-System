import { describe, expect, it } from "vitest";
import { localDateISO } from "./time";

describe("localDateISO", () => {
  it("uses the local calendar day just after midnight in India", () => {
    // 01:00 IST on 25 Nov is 19:30 UTC on 24 Nov. A UTC-based date would show 24 Nov here and
    // mark yesterday's exam as the next one; the local date is correct.
    const d = new Date(2026, 10, 25, 1, 0);
    expect(localDateISO(d)).toBe("2026-11-25");
  });
  it("pads month and day", () => {
    expect(localDateISO(new Date(2026, 0, 5, 9, 0))).toBe("2026-01-05");
  });
});
