import type { Problem, Resource } from "./types";

export class ApiError extends Error {
  constructor(
    public problem: Problem,
    public retryAfter: number | null = null,
  ) {
    super(problem.detail || problem.title);
    this.name = "ApiError";
  }
}

let accessToken: string | null = null;
let refreshPromise: Promise<void> | null = null;
let generation = 0;
let onSessionLost: (destination?: string) => void = () => {};
let channel: BroadcastChannel | null = null;

export function configureSession(onLost: (destination?: string) => void) {
  onSessionLost = onLost;
  if (typeof BroadcastChannel !== "undefined" && !channel) {
    channel = new BroadcastChannel("dead-drop-session");
    channel.onmessage = () => clearSession(false);
  }
}
export function clearSession(broadcast = true, destination?: string) {
  accessToken = null;
  generation += 1;
  onSessionLost(destination);
  if (broadcast) channel?.postMessage("changed");
}
function csrf() {
  return (
    document.cookie
      .split("; ")
      .find((v) => v.startsWith("csrf_token="))
      ?.slice("csrf_token=".length) || ""
  );
}
async function sessionLock<T>(action: () => Promise<T>): Promise<T> {
  if (!navigator.locks)
    throw new ApiError({
      title: "Browser update required",
      status: 0,
      code: "UNSUPPORTED_BROWSER",
      detail:
        "Use a current supported browser over HTTPS (or localhost) to sign in securely.",
    });
  return navigator.locks.request("dead-drop-session", action);
}
type RequestOptions = {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  public?: boolean;
  signal?: AbortSignal;
};

async function request<T>(
  path: string,
  options: RequestOptions = {},
): Promise<Resource<T>> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: options.method || "GET",
      credentials: "same-origin",
      cache: "no-store",
      signal: options.signal
        ? AbortSignal.any([options.signal, AbortSignal.timeout(20_000)])
        : AbortSignal.timeout(20_000),
      headers: {
        ...(options.body !== undefined
          ? { "Content-Type": "application/json" }
          : {}),
        ...(!options.public && accessToken
          ? { Authorization: `Bearer ${accessToken}` }
          : {}),
        ...options.headers,
      },
      ...(options.body !== undefined
        ? { body: JSON.stringify(options.body) }
        : {}),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError")
      throw error;
    throw new ApiError({
      title: "Could not reach Dead Drop",
      status: 0,
      code: "NETWORK_ERROR",
      detail:
        "Check your connection and try again. A submitted action may have reached the server; its result has not been confirmed.",
    });
  }
  const text = await response.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    /* The proxy may return an HTML error page. */
  }
  if (!response.ok) {
    const problem =
      data && typeof data === "object" && "code" in data
        ? (data as Problem)
        : {
            title:
              response.status === 503
                ? "Service temporarily unavailable"
                : "Request failed",
            status: response.status,
            code: "HTTP_ERROR",
            detail: "Please try again. The action has not been confirmed.",
          };
    const retry = response.headers.get("Retry-After");
    const seconds =
      retry === null
        ? null
        : /^\d+$/.test(retry)
          ? Number(retry)
          : Math.max(0, Math.ceil((Date.parse(retry) - Date.now()) / 1000));
    throw new ApiError(problem, Number.isFinite(seconds) ? seconds : null);
  }
  if (![202, 204].includes(response.status) && data === null)
    throw new ApiError({
      title: "Unexpected server response",
      status: 0,
      code: "INVALID_RESPONSE",
      detail:
        "Refresh the page before continuing. The action has not been confirmed.",
    });
  return { data: data as T, etag: response.headers.get("ETag") };
}

export function refreshSession() {
  if (!refreshPromise) {
    const expected = generation;
    refreshPromise = sessionLock(async () => {
      if (expected !== generation)
        throw new ApiError({
          title: "Session changed",
          status: 401,
          code: "SESSION_CHANGED",
        });
      // Read the cookie inside the cross-tab lock: every rotation changes CSRF too.
      const token = csrf();
      if (!token)
        throw new ApiError({
          title: "Sign in to continue",
          status: 401,
          code: "AUTHENTICATION_REQUIRED",
        });
      const result = await request<{ accessToken: string }>("/auth/refresh", {
        method: "POST",
        public: true,
        headers: { "X-CSRF-Token": token },
      });
      if (expected === generation) accessToken = result.data.accessToken;
    }).finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
}

export async function api<T>(
  path: string,
  options: RequestOptions = {},
): Promise<Resource<T>> {
  const expected = generation;
  try {
    let result: Resource<T>;
    try {
      result = await request<T>(path, options);
    } catch (error) {
      if (
        !options.public &&
        error instanceof ApiError &&
        error.problem.code === "AUTHENTICATION_REQUIRED"
      ) {
        await refreshSession();
        result = await request<T>(path, options);
      } else throw error;
    }
    if (!options.public && expected !== generation)
      throw new ApiError({
        title: "Session changed",
        status: 401,
        code: "SESSION_CHANGED",
      });
    return result;
  } catch (error) {
    if (
      !options.public &&
      expected === generation &&
      error instanceof ApiError &&
      [
        "SESSION_REVOKED",
        "AUTHENTICATION_REQUIRED",
        "ACCOUNT_SUSPENDED",
      ].includes(error.problem.code)
    )
      clearSession();
    throw error;
  }
}

export async function login(email: string, password: string) {
  await sessionLock(async () => {
    const result = await request<{ accessToken: string }>("/auth/login", {
      method: "POST",
      body: { email, password },
      public: true,
    });
    clearSession();
    accessToken = result.data.accessToken;
  });
}
export async function logout() {
  await sessionLock(async () => {
    await request<void>("/auth/logout", {
      method: "POST",
      public: true,
      headers: { "X-CSRF-Token": csrf() },
    });
    clearSession();
  });
}

export function isUncertain(error: unknown) {
  return (
    error instanceof ApiError &&
    (error.problem.status === 0 || error.problem.status >= 500)
  );
}

export function commandKey(
  previous: { signature: string; key: string } | null,
  signature: string,
) {
  return previous?.signature === signature
    ? previous
    : { signature, key: crypto.randomUUID() };
}
