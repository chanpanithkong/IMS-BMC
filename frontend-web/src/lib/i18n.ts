import km from "./locales/km.json";
import zh from "./locales/zh.json";

export type Lang = "en" | "km" | "zh";
const kmDict: Record<string, string> = km as Record<string, string>;
const zhDict: Record<string, string> = zh as Record<string, string>;

export function tr(key: string, lang: Lang = "en"): string {
  if (lang === "km") return kmDict[key] ?? key;
  if (lang === "zh") return zhDict[key] ?? key;
  return key;
}

export function formatMoney(value: string | number | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "-";
  const s = String(value);
  const [whole, cents] = s.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return currency === "USD" ? `$${grouped}.${(cents ?? "").padEnd(2, "0")}` : `KHR\u00a0${grouped}`;
}
