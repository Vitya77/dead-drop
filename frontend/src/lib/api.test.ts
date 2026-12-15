import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

let lockTail = Promise.resolve();
beforeEach(() => {
  vi.resetModules();
  lockTail = Promise.resolve();
  Object.defineProperty(navigator, "locks", {
    configurable: true,
    value: {
      request: (_name: string, action: () => Promise<unknown>) => {
        const current = lockTail.then(action);
        lockTail = current.then(
          () => undefined,
          () => undefined,
        );
        return current;
      },
    },
  });
  document.cookie = "csrf_token=first; path=/";
});
afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrf_token=; max-age=0; path=/";
});
const json = (
  data: unknown,
  status = 200,
  headers: Record<string, string> = {},
) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });

describe("API and session coordination", () => {
  it("accepts the backend's empty 202 registration and recovery responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 202 })),
    );
    const { api } = await import("./api");
    await expect(
      api("/auth/register", {
        public: true,
        method: "POST",
        body: { email: "sample@example.test" },
      }),
    ).resolves.toEqual({ data: null, etag: null });
  });
  it("deduplicates refresh in one tab and reads CSRF after acquiring the lock", async () => {
    const fetcher = vi.fn(async (_url: string, init: RequestInit) => {
      expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe(
        "first",
      );
      return json({ accessToken: "access-in-memory" });
    });
    vi.stubGlobal("fetch", fetcher);
    const { refreshSession } = await import("./api");
    await Promise.all([refreshSession(), refreshSession()]);
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });
  it("serializes independent tab modules against rotating cookies", async () => {
    let inFlight = 0;
    let maxInFlight = 0;
    let count = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init: RequestInit) => {
        inFlight++;
        maxInFlight = Math.max(maxInFlight, inFlight);
        expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe(
          count ? "rotated" : "first",
        );
        await new Promise((resolve) => setTimeout(resolve, 5));
        count++;
        document.cookie = "csrf_token=rotated; path=/";
        inFlight--;
        return json({ accessToken: "memory-only" });
      }),
    );
    const tabA = await import("./api");
    vi.resetModules();
    const tabB = await import("./api");
    await Promise.all([tabA.refreshSession(), tabB.refreshSession()]);
    expect(count).toBe(2);
    expect(maxInFlight).toBe(1);
  });
  it("retries an expired access request once while retaining mutation headers", async () => {
    let calls = 0;
    const fetcher = vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/refresh")) return json({ accessToken: "renewed" });
      calls++;
      expect((init.headers as Record<string, string>)["Idempotency-Key"]).toBe(
        "stable-command",
      );
      return calls === 1
        ? json(
            { title: "Expired", status: 401, code: "AUTHENTICATION_REQUIRED" },
            401,
          )
        : json({ ok: true }, 200, { ETag: 'W/"capsule-2"' });
    });
    vi.stubGlobal("fetch", fetcher);
    const { api } = await import("./api");
    const result = await api("/capsules", {
      method: "POST",
      body: { message: "private" },
      headers: { "Idempotency-Key": "stable-command" },
    });
    expect(result.etag).toBe('W/"capsule-2"');
    expect(fetcher).toHaveBeenCalledTimes(3);
    expect(
      (fetcher.mock.calls[2][1].headers as Record<string, string>)
        .Authorization,
    ).toBe("Bearer renewed");
  });
  it("does not retry lost refresh responses or revoked sessions", async () => {
    const fetcher = vi.fn().mockRejectedValue(new TypeError("offline"));
    vi.stubGlobal("fetch", fetcher);
    const { refreshSession, api } = await import("./api");
    await expect(refreshSession()).rejects.toMatchObject({
      problem: { code: "NETWORK_ERROR" },
    });
    expect(fetcher).toHaveBeenCalledTimes(1);
    fetcher.mockResolvedValue(
      json({ title: "Revoked", status: 401, code: "SESSION_REVOKED" }, 401),
    );
    await expect(api("/me")).rejects.toMatchObject({
      problem: { code: "SESSION_REVOKED" },
    });
    expect(fetcher).toHaveBeenCalledTimes(2);
  });
  it("preserves conflict details and rate-limit feedback", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValue(
        json({ title: "Conflict", status: 412, code: "VERSION_MISMATCH" }, 412),
      );
    vi.stubGlobal("fetch", fetcher);
    const { api } = await import("./api");
    await expect(api("/capsules/id")).rejects.toMatchObject({
      problem: { code: "VERSION_MISMATCH" },
    });
    fetcher.mockResolvedValue(
      json({ title: "Wait", status: 429, code: "RATE_LIMITED" }, 429, {
        "Retry-After": "45",
      }),
    );
    await expect(api("/me")).rejects.toMatchObject({ retryAfter: 45 });
  });
  it("retains a command key only when the command payload is unchanged", async () => {
    const { commandKey } = await import("./api");
    const first = commandKey(null, "payload-A");
    expect(commandKey(first, "payload-A")).toEqual(first);
    expect(commandKey(first, "payload-B").key).not.toBe(first.key);
  });
});
