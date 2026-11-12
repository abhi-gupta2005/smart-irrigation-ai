// Typed fetch wrapper for the backend REST API with transparent access-token refresh.

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");

const ACCESS_KEY = "si_access_token";
const REFRESH_KEY = "si_refresh_token";

export class ApiError extends Error {
  status: number;
  code: string;
  data: any;
  constructor(status: number, message: string, code = "error", data: any = null) {
    super(message);
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

export const tokens = {
  get access() { return storage()?.getItem(ACCESS_KEY) ?? null; },
  get refresh() { return storage()?.getItem(REFRESH_KEY) ?? null; },
  set(access: string, refresh: string) {
    storage()?.setItem(ACCESS_KEY, access);
    storage()?.setItem(REFRESH_KEY, refresh);
  },
  clear() {
    storage()?.removeItem(ACCESS_KEY);
    storage()?.removeItem(REFRESH_KEY);
  },
};

let refreshing: Promise<boolean> | null = null;

async function refreshTokens(): Promise<boolean> {
  const refresh = tokens.refresh;
  if (!refresh) return false;
  if (!refreshing) {
    refreshing = fetch(`${API_URL}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    })
      .then(async (res) => {
        if (!res.ok) return false;
        const body = await res.json();
        tokens.set(body.access_token, body.refresh_token);
        return true;
      })
      .catch(() => false)
      .finally(() => { refreshing = null; });
  }
  return refreshing;
}

interface Options { method?: string; body?: unknown; form?: FormData; auth?: boolean }

async function send(path: string, opts: Options, retry = true): Promise<Response> {
  const headers: Record<string, string> = {};
  const access = tokens.access;
  if (opts.auth !== false && access) headers.Authorization = `Bearer ${access}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { method: opts.method ?? "GET", headers, body });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check that the backend is running.", "network_error");
  }
  if (res.status === 401 && retry && opts.auth !== false && tokens.refresh) {
    if (await refreshTokens()) return send(path, opts, false);
    tokens.clear();
    if (typeof window !== "undefined") window.dispatchEvent(new Event("si:logout"));
  }
  if (!res.ok) {
    let data: any = null;
    try { data = await res.json(); } catch { /* not JSON */ }
    throw new ApiError(res.status, data?.detail || `Request failed (${res.status})`, data?.code, data);
  }
  return res;
}

async function json<T>(path: string, opts: Options = {}): Promise<T> {
  const res = await send(path, opts);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T,>(path: string, auth = true) => json<T>(path, { auth }),
  post: <T,>(path: string, body?: unknown, auth = true) => json<T>(path, { method: "POST", body: body ?? {}, auth }),
  put: <T,>(path: string, body?: unknown) => json<T>(path, { method: "PUT", body: body ?? {} }),
  patch: <T,>(path: string, body?: unknown) => json<T>(path, { method: "PATCH", body: body ?? {} }),
  del: (path: string) => json<void>(path, { method: "DELETE" }),
  upload: <T,>(path: string, form: FormData) => json<T>(path, { method: "POST", form }),
  blob: async (path: string) => (await send(path, {})).blob(),
  /** Download a file returned by the API (CSV / PDF exports). */
  download: async (path: string, fallbackName: string) => {
    const res = await send(path, {});
    const match = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
    const url = URL.createObjectURL(await res.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = match?.[1] || fallbackName;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong";
}

export function query(params: Record<string, string | number | boolean | null | undefined>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== "") search.set(key, String(value));
  });
  const text = search.toString();
  return text ? `?${text}` : "";
}
