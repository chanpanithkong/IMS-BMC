import { getCurrentLang } from "@/lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

export function getApiBase(): string {
  return API_BASE;
}

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("ims_admin_access_token");
}

/** The key of this browser when it is paired with a cash desk (SRS FR-006). It is only a proof of the device, not of the person. */
export function deviceHeaders(): Record<string, string> {
  if (typeof window === "undefined") return {};
  const ref = localStorage.getItem("ims_admin_device");
  return ref ? { "X-Device-Ref": ref } : {};
}

export function setTokens(access: string, refresh?: string) {
  if (typeof window === "undefined") return;
  localStorage.setItem("ims_admin_access_token", access);
  if (refresh) localStorage.setItem("ims_admin_refresh_token", refresh);
}

export function clearTokens() {
  if (typeof window === "undefined") return;
  localStorage.removeItem("ims_admin_access_token");
  localStorage.removeItem("ims_admin_refresh_token");
}

export function formatUSD(amount: number | string | null | undefined): string {
  const num = Number(amount ?? 0);
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number.isFinite(num) ? num : 0);
}

export function formatKHR(amountUsd: number | string | null | undefined, rate = 4050): string {
  const num = Number(amountUsd ?? 0) * rate;
  const rounded = Math.round(num / 100) * 100;
  return `៛${new Intl.NumberFormat("en-US").format(Number.isFinite(rounded) ? rounded : 0)}`;
}

export function formatKHRDirect(amountKhr: number | string | null | undefined): string {
  const num = Math.round(Number(amountKhr ?? 0));
  return `៛${new Intl.NumberFormat("en-US").format(Number.isFinite(num) ? num : 0)}`;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

/** The server sends each message in both languages. */
function errorOf(status: number, json: Record<string, unknown>): ApiError {
  const e = (json?.error as Record<string, unknown>) || {};
  const text = (getCurrentLang() === "km" && e.message_km) || e.message || `Request failed (${status})`;
  return new ApiError(status, String(e.code || "ERR_API"), String(text), e.details);
}

async function tryRefresh(): Promise<string | null> {
  const refresh = typeof window !== "undefined" ? localStorage.getItem("app_refresh_token") : null;
  if (!refresh) return null;
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (!res.ok) return null;
    const json = await res.json();
    const newAccess = json?.data?.access_token;
    const newRefresh = json?.data?.refresh_token;
    if (newAccess) {
      setTokens(newAccess, newRefresh);
      return newAccess;
    }
    return null;
  } catch {
    return null;
  }
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {},
  retry = true
): Promise<T> {
  const token = getAccessToken();
  const branchId = typeof window !== "undefined" ? localStorage.getItem("app.branch") || "" : "";
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (branchId && !headers.has("X-Branch-Id")) {
    headers.set("X-Branch-Id", branchId);
  }

  for (const [name, value] of Object.entries(deviceHeaders())) headers.set(name, value);

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new ApiError(
      0,
      "ERR_NETWORK",
      `Cannot connect to backend API (${API_BASE}). Ensure the FastAPI backend is running on port 8000.`
    );
  }

  if (res.status === 401 && retry && !path.startsWith("/auth/login")) {
    const refreshed = await tryRefresh();
    if (refreshed) {
      return apiFetch<T>(path, options, false);
    }
    clearTokens();
    if (typeof window !== "undefined" && window.location.pathname !== "/login") {
      window.location.href = "/login";
    }
  }

  const text = await res.text();
  let json: Record<string, unknown> = {};
  try {
    json = text ? JSON.parse(text) : {};
  } catch {
    throw new ApiError(res.status, "ERR_PARSE", text || "Unexpected server response");
  }

  if (!res.ok) {
    throw errorOf(res.status, json);
  }

  return (json.data !== undefined ? json.data : json) as T;
}

export async function downloadFile(path: string, filename: string) {
  const token = getAccessToken();
  const branchId = typeof window !== "undefined" ? localStorage.getItem("app.branch") || "" : "";
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (branchId) headers["X-Branch-Id"] = branchId;
  const res = await fetch(`${API_BASE}${path}`, {
    headers,
  });
  if (!res.ok) throw new Error(`Download failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** Opens a PDF or picture of the API in a new tab. The tab is opened first, because browsers block it after waiting. */
export async function openFile(path: string, method: "GET" | "POST" = "GET") {
  const tab = window.open("", "_blank");
  try {
    const res = await fetch(`${API_BASE}${path}`, { method, headers: { Authorization: `Bearer ${getAccessToken()}`, ...deviceHeaders() } });
    if (!res.ok) throw errorOf(res.status, await res.json().catch(() => ({})));
    const url = URL.createObjectURL(await res.blob());
    if (tab) tab.location.href = url;
    else window.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (e) {
    tab?.close();
    throw e;
  }
}

export interface PageMeta {
  page: number;
  page_size: number;
  total: number;
}

/** For server-paginated list endpoints that return { data, meta } (see backend services/common.paginate). */
export async function apiFetchPage<T = unknown>(path: string): Promise<{ data: T[]; meta: PageMeta }> {
  const token = getAccessToken();
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  const branchId = typeof window !== "undefined" ? localStorage.getItem("app.branch") || "" : "";
  if (branchId) headers["X-Branch-Id"] = branchId;
  let res = await fetch(`${API_BASE}${path}`, { headers });
  if (res.status === 401 && (await tryRefresh())) {
    headers.Authorization = `Bearer ${getAccessToken()}`;
    res = await fetch(`${API_BASE}${path}`, { headers });
  }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw errorOf(res.status, json);
  }
  return { data: (json.data ?? []) as T[], meta: (json.meta ?? { page: 1, page_size: 25, total: (json.data ?? []).length }) as PageMeta };
}
