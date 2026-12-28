// Calls and choices that several pages share.
import { apiFetch, apiFetchPage } from "@/lib/api";
import type { Row } from "@/components/kit";

export const post = <T = Row>(path: string, body: unknown = {}, headers?: Record<string, string>) => apiFetch<T>(path, { method: "POST", body: JSON.stringify(body), headers });
export const patch = <T = Row>(path: string, body: unknown) => apiFetch<T>(path, { method: "PATCH", body: JSON.stringify(body) });
export const put = <T = Row>(path: string, body: unknown) => apiFetch<T>(path, { method: "PUT", body: JSON.stringify(body) });

/** One key per attempt of a person: a repeated click or a lost answer does not post twice. */
export const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`);

export const CURRENCIES = [{ value: "USD", label: "USD" }, { value: "KHR", label: "KHR" }];

const both = (en?: string, km?: string) => [en, km].filter(Boolean).join(" / ");

export async function findCustomers(q: string, only = "") {
  const { data } = await apiFetchPage<Row>(`/customers?page_size=8&q=${encodeURIComponent(q)}${only}`);
  return data.map((c) => ({ value: c.id as string, label: `${c.customer_no}  ${both(c.name_en, c.name_km)}` }));
}

export async function findContracts(q: string) {
  const { data } = await apiFetchPage<Row>(`/contracts?page_size=8&q=${encodeURIComponent(q)}`);
  return data.map((c) => ({ value: c.id as string, label: `${c.contract_no}  ${both(c.customer_name_en, c.customer_name_km)}` }));
}

export function todayPlus(days: number): string {
  const d = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Phnom_Penh" }).format(d);
}
