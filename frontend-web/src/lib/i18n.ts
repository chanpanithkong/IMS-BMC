import km from "./locales/km.json";

export type Lang = "en" | "km";
const dict: Record<string, string> = km as Record<string, string>;

export function tr(key: string, lang: Lang = "en"): string {
  if (lang === "km") return dict[key] ?? key;
  return key;
}

export function formatMoney(value: string | number | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "-";
  const s = String(value);
  const [whole, cents] = s.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return currency === "USD" ? `$${grouped}.${(cents ?? "").padEnd(2, "0")}` : `KHR\u00a0${grouped}`;
}
