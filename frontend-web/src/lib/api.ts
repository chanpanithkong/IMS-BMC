/** Namespaced Customer Portal API client (zero staff token overlap with frontend-admin). */
const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

export const WEB_ACCESS_KEY = "ims_web_access_token";
export const WEB_REFRESH_KEY = "ims_web_refresh_token";
export const WEB_LANG_KEY = "ims_web_lang";

export function getWebToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(WEB_ACCESS_KEY);
}

export function setWebTokens(access: string, refresh?: string): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(WEB_ACCESS_KEY, access);
  if (refresh) localStorage.setItem(WEB_REFRESH_KEY, refresh);
}

export function clearWebTokens(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem(WEB_ACCESS_KEY);
  localStorage.removeItem(WEB_REFRESH_KEY);
}

export async function webFetch<T = Record<string, unknown>>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getWebToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...((init.headers as Record<string, string>) || {}),
  };
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(json?.error?.message || json?.detail || `Request failed (${res.status})`);
  }
  return (json.data ?? json) as T;
}

export async function webDownload(path: string, filename: string): Promise<void> {
  const token = getWebToken();
  const res = await fetch(`${API_BASE}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new Error(`Download failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
