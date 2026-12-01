import { afterEach, describe, expect, it, vi } from "vitest";
import { api, errorText } from "./client";

afterEach(() => vi.unstubAllGlobals());

const respond = (body: string, status: number) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status })));

describe("api client", () => {
  it("shows a clear message when the server answers with plain text (not the JSON parser's wording)", async () => {
    respond("Internal Server Error", 500);
    const err = await api("/auth/login", { method: "POST", json: {} }).catch((e: unknown) => e);
    expect(errorText(err)).toBe("The server is unavailable right now. Please try again shortly.");
    expect(errorText(err)).not.toMatch(/Unexpected token/);
  });

  it("uses the server's JSON detail when present", async () => {
    respond(JSON.stringify({ detail: "Account locked", request_id: "x" }), 423);
    const err = await api("/auth/login", { method: "POST", json: {} }).catch((e: unknown) => e);
    expect(errorText(err)).toBe("Account locked");
  });
});
