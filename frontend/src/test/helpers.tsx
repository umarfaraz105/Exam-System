import { vi } from "vitest";

/** Mock fetch with an ordered list of [matcher, response] pairs; records calls. */
export function mockFetch(routes: [RegExp, unknown, number?][]) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const hit = routes.find(([re]) => re.test(`${init?.method ?? "GET"} ${url}`));
    if (!hit) return new Response(JSON.stringify({ detail: `unmocked ${url}` }), { status: 500 });
    return new Response(JSON.stringify(hit[1]), { status: hit[2] ?? 200 });
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}
