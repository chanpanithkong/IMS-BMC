"use client";
// Building blocks of the IMS pages: server lists, one dialog for every action, money and dates.
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { ApiError, apiFetchPage, type PageMeta } from "@/lib/api";
import { formatDateTime, formatDay } from "@/lib/i18n";
import { Badge, Button, Card, cn, Input, Modal, PaginationBar, Select, statusTone, Th } from "@/components/ui";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Row = Record<string, any>;

/** Amounts arrive as text and stay text, so no cent is lost to floating point. */
export function money(value: string | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "-";
  const [whole, cents] = value.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return currency === "USD" ? `$${grouped}.${(cents ?? "").padEnd(2, "0")}`.replace("$-", "-$") : `KHR\u00a0${grouped}`; // the riel sign is too small to read in most fonts
}

export function Money({ value, currency, className }: { value: string | null | undefined; currency: string; className?: string }) {
  return <span className={cn("whitespace-nowrap tabular-nums", className)}>{money(value, currency)}</span>;
}

export function Status({ value }: { value: string }) {
  const { ts } = useAuth();
  return <Badge tone={statusTone(value)} dot>{ts(value)}</Badge>;
}

/** The name in the language of the screen, the other spelling below it. */
export function Name({ row, field = "name" }: { row: Row; field?: string }) {
  const { lang } = useAuth();
  const [en, km] = [row[`${field}_en`], row[`${field}_km`]];
  const [first, second] = lang === "km" && km ? [km, en] : [en, km];
  return (
    <span className="block min-w-28">
      <span className="block font-medium khmer-safe">{first ?? "-"}</span>
      {second && <span className="block text-xs text-muted-foreground khmer-safe">{second}</span>}
    </span>
  );
}

export function Day({ value }: { value: string | null | undefined }) {
  const { lang } = useAuth();
  return <span className="whitespace-nowrap tabular-nums">{value ? formatDay(value, lang, "date") : "-"}</span>;
}

export function Moment({ value }: { value: string | null | undefined }) {
  const { lang } = useAuth();
  return <span className="whitespace-nowrap tabular-nums">{value ? formatDateTime(value, lang) : "-"}</span>;
}

export function Code({ children }: { children: React.ReactNode }) {
  return <span className="whitespace-nowrap font-mono text-xs font-semibold">{children}</span>;
}

export function LinkCode({ href, children }: { href: string; children: React.ReactNode }) {
  return <Link href={href} className="whitespace-nowrap font-mono text-xs font-semibold text-primary underline-offset-2 hover:underline focus-visible:underline">{children}</Link>;
}

export function Facts({ items, columns = 3 }: { items: { label: string; value: React.ReactNode }[]; columns?: 2 | 3 | 4 }) {
  const { tr } = useAuth();
  return (
    <dl className={cn("grid grid-cols-2 gap-x-6 gap-y-3 text-sm", columns === 3 && "md:grid-cols-3", columns === 4 && "md:grid-cols-4")}>
      {items.map((x) => (
        <div key={x.label} className="min-w-0">
          <dt className="text-xs text-muted-foreground khmer-safe">{tr(x.label)}</dt>
          <dd className="mt-0.5 break-words font-medium khmer-safe">{x.value ?? "-"}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warning" | "danger" | "success"; children: React.ReactNode }) {
  const tones = { info: "border-info/25 bg-info-soft text-info", warning: "border-warning/30 bg-warning-soft text-warning", danger: "border-danger/25 bg-danger-soft text-danger", success: "border-success/25 bg-success-soft text-success" };
  return <div role={tone === "danger" ? "alert" : "status"} className={cn("rounded-lg border px-3 py-2 text-sm khmer-safe", tones[tone])}>{children}</div>;
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  const { tr } = useAuth();
  if (tabs.length < 2) return null;
  return (
    <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-border">
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cn("khmer-safe -mb-px cursor-pointer whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium transition-colors", value === t.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
          {tr(t.label)}
        </button>
      ))}
    </div>
  );
}

/** Loads something and loads it again on demand. A late answer never replaces a newer one. */
export function useLoad<T>(load: () => Promise<T>, deps: React.DependencyList): { data: T | null; error: string; reload: () => void } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [turn, setTurn] = useState(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(load, deps);
  useEffect(() => {
    let current = true;
    run().then((d) => { if (current) { setData(d); setError(""); } }).catch((e: Error) => current && setError(e.message));
    return () => { current = false; };
  }, [run, turn]);
  return { data, error, reload: useCallback(() => setTurn((n) => n + 1), []) };
}

export interface Column { label: string; render: (r: Row) => React.ReactNode; right?: boolean }

export function Table({ columns, rows, loading, dense, rowKey = (r, i) => r.id ?? i }: { columns: Column[]; rows: Row[]; loading?: boolean; dense?: boolean; rowKey?: (r: Row, i: number) => string | number }) {
  const { tr } = useAuth();
  return (
    <div className="relative overflow-x-auto">
      <table className={cn("w-full text-left", dense ? "text-xs" : "text-sm")}>
        <thead>
          <tr className="border-b border-border text-xs font-semibold text-muted-foreground">
            {columns.map((c, i) => <Th key={i} align={c.right ? "right" : "left"} className={dense ? undefined : "whitespace-nowrap"}>{c.label ? tr(c.label) : <span className="sr-only">{tr("Actions")}</span>}</Th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {rows.map((r, n) => (
            <tr key={rowKey(r, n)} className="hover:bg-muted/40">
              {columns.map((c, i) => <td key={i} className={cn("px-2 py-2.5 align-middle", c.right && "text-right")}>{c.render(r)}</td>)}
            </tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={columns.length} className="py-8 text-center text-sm text-muted-foreground khmer-safe">{loading ? tr("Loading...") : tr("No records found")}</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

export interface Filter { key: string; label: string; options: { value: string; label: string }[] }

/** A list of the API: search, filters and pages are done by the server when it sends page numbers, otherwise here. */
export function DataList({ path, columns, search, filters = [], initial = {}, turn = 0, header }: {
  path: string; columns: Column[]; search?: string; filters?: Filter[]; initial?: Record<string, string>; turn?: number; header?: React.ReactNode;
}) {
  const { tr, lang } = useAuth();
  const [q, setQ] = useState(initial.q ?? "");
  const [chosen, setChosen] = useState<Record<string, string>>(initial);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);
  const [answer, setAnswer] = useState<{ rows: Row[]; meta: PageMeta } | null>(null);
  const [error, setError] = useState("");
  const key = JSON.stringify(chosen);

  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => {
      const query = new URLSearchParams({ page: String(page), page_size: String(size) });
      Object.entries({ ...(JSON.parse(key) as Record<string, string>), q }).forEach(([k, v]) => v && query.set(k, v));
      apiFetchPage<Row>(`${path}${path.includes("?") ? "&" : "?"}${query}`)
        .then((d) => { if (current) { setAnswer({ rows: d.data, meta: d.meta }); setError(""); } })
        .catch((e: Error) => current && setError(e.message));
    }, 200);
    return () => { current = false; clearTimeout(timer); };
  }, [path, key, q, page, size, turn, lang]);

  const { rows, meta } = answer ?? { rows: [], meta: { page: 1, page_size: size, total: 0 } };
  const here = rows.length === meta.total && meta.total > size; // the endpoint has no pages
  const shown = here ? rows.slice((page - 1) * size, page * size) : rows;
  return (
    <Card className="p-4">
      {(search || filters.length > 0 || header) && (
        <div className="mb-3 flex flex-wrap items-center gap-3">
          {search && (
            <div className="relative min-w-52 flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input className="pl-9" placeholder={search} aria-label={tr(search)} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
            </div>
          )}
          {filters.map((f) => (
            <div key={f.key} className="w-48">
              <Select aria-label={tr(f.label)} value={chosen[f.key] ?? ""} onChange={(e) => { setChosen({ ...chosen, [f.key]: e.target.value }); setPage(1); }}>
                <option value="">{tr(f.label)}</option>
                {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </Select>
            </div>
          ))}
          {header}
        </div>
      )}
      {error && <div className="mb-3"><Notice tone="danger">{error}</Notice></div>}
      <Table columns={columns} rows={shown} loading={!answer} />
      {meta.total > 10 && (
        <PaginationBar page={page} totalPages={Math.max(1, Math.ceil(meta.total / size))} totalItems={meta.total} pageSize={size} onPageChange={setPage} onPageSizeChange={(s) => { setSize(s); setPage(1); }} />
      )}
    </Card>
  );
}

export function useStatusFilter(label: string, values: string[], key = "status"): Filter {
  const { ts } = useAuth();
  return { key, label, options: values.map((v) => ({ value: v, label: ts(v) })) };
}

// ------------------------------------------------------------------------------------------------ dialogs
export interface Field {
  name: string;
  label: string;
  type?: "text" | "number" | "money" | "date" | "datetime" | "select" | "area" | "check" | "file" | "password" | "pick";
  options?: { value: string; label: string }[];
  /** For "pick": looks records up while typing. */
  find?: (q: string) => Promise<{ value: string; label: string }[]>;
  hint?: string;
  optional?: boolean;
  wide?: boolean;
  when?: (v: Row) => boolean;
}

export interface Dialog {
  title: string;
  text?: string;
  fields?: Field[];
  initial?: Row;
  button?: string;
  danger?: boolean;
  body?: (v: Row) => React.ReactNode;
  /** What it returns is passed on to `done`; an error stays visible in the dialog. */
  submit: (v: Row) => Promise<unknown>;
  done?: (result: unknown) => void;
}

function Picker({ field, value, onChange }: { field: Field; value: string; onChange: (v: string) => void }) {
  const { tr } = useAuth();
  const [q, setQ] = useState("");
  const [items, setItems] = useState<{ value: string; label: string }[] | null>(null);
  const [picked, setPicked] = useState("");
  const find = useRef(field.find);
  find.current = field.find;
  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => find.current?.(q).then((x) => current && setItems(x)).catch(() => current && setItems([])), 200);
    return () => { current = false; clearTimeout(timer); };
  }, [q]);
  return (
    <div>
      {value && picked ? (
        <div className="flex items-center justify-between gap-2 rounded-lg border border-primary/40 bg-accent px-3 py-2 text-sm khmer-safe">
          <span>{picked}</span>
          <button type="button" className="cursor-pointer text-xs font-medium text-primary underline" onClick={() => { onChange(""); setPicked(""); }}>{tr("Change")}</button>
        </div>
      ) : (
        <>
          <Input value={q} placeholder="Type to search..." aria-label={tr(field.label)} onChange={(e) => setQ(e.target.value)} />
          <div className="mt-1 max-h-40 overflow-y-auto rounded-lg border border-border">
            {(items ?? []).map((i) => (
              <button key={i.value} type="button" onClick={() => { onChange(i.value); setPicked(i.label); }} className="block w-full cursor-pointer px-3 py-2 text-left text-sm hover:bg-accent focus-visible:bg-accent khmer-safe">{i.label}</button>
            ))}
            {items?.length === 0 && <p className="px-3 py-2 text-xs text-muted-foreground khmer-safe">{tr("No records found")}</p>}
          </div>
        </>
      )}
    </div>
  );
}

export function DialogForm({ dialog, onClose }: { dialog: Dialog; onClose: () => void }) {
  const { tr } = useAuth();
  const fields = useMemo(() => dialog.fields ?? [], [dialog]);
  const [v, setV] = useState<Row>(() => ({ ...Object.fromEntries(fields.map((f) => [f.name, f.type === "check" ? false : f.type === "select" && !f.optional ? f.options?.[0]?.value ?? "" : ""])), ...dialog.initial }));
  const [error, setError] = useState<{ text: string; items: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (name: string, value: unknown) => setV((old) => ({ ...old, [name]: value }));

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    const empty = fields.find((f) => f.type === "pick" && !f.optional && !v[f.name] && (!f.when || f.when(v)));
    if (empty) return setError({ text: `${tr("Please choose")}: ${tr(empty.label)}`, items: [] });
    setBusy(true);
    setError(null);
    try {
      const values = Object.fromEntries(fields.filter((f) => !f.when || f.when(v)).map((f) => [f.name, v[f.name] === "" ? null : v[f.name]]));
      const result = await dialog.submit(values);
      onClose();
      dialog.done?.(result);
    } catch (ex) {
      const details = ex instanceof ApiError && ex.code === "ERR_VALIDATION_FAILED" && Array.isArray(ex.details) ? ex.details as { field: string; message_en: string }[] : [];
      setError({ text: ex instanceof Error ? ex.message : String(ex), items: details.map((d) => `${d.field.replace("body.", "")}: ${d.message_en}`) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open onClose={onClose} title={dialog.title}>
      <form onSubmit={send} className="space-y-4">
        {dialog.text && <p className="text-sm text-muted-foreground khmer-safe">{tr(dialog.text)}</p>}
        {fields.length > 0 && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {fields.filter((f) => !f.when || f.when(v)).map((f) => {
              const wide = f.wide || f.type === "area" || f.type === "pick" || fields.length === 1;
              const common = { required: !f.optional, "aria-label": tr(f.label) };
              if (f.type === "check") {
                return (
                  <label key={f.name} className="flex min-h-11 items-center gap-2 text-sm khmer-safe sm:col-span-2">
                    <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={Boolean(v[f.name])} onChange={(e) => set(f.name, e.target.checked)} /> {tr(f.label)}
                  </label>
                );
              }
              return (
                <div key={f.name} className={cn("text-xs font-medium text-muted-foreground khmer-safe", wide && "sm:col-span-2")}>
                  <span className="mb-1 block">{tr(f.label)}{f.optional ? "" : " *"}</span>
                  {f.type === "select" ? (
                    <Select {...common} value={v[f.name] ?? ""} onChange={(e) => set(f.name, e.target.value)}>
                      {f.optional && <option value="">-</option>}
                      {f.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </Select>
                  ) : f.type === "area" ? (
                    <textarea {...common} rows={3} value={v[f.name] ?? ""} onChange={(e) => set(f.name, e.target.value)}
                      className="w-full rounded-lg border border-input bg-card px-3 py-2 text-sm text-foreground shadow-sm focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/25 focus-visible:outline-none" />
                  ) : f.type === "pick" ? (
                    <Picker field={f} value={v[f.name] ?? ""} onChange={(x) => set(f.name, x)} />
                  ) : f.type === "file" ? (
                    <input {...common} type="file" accept="image/jpeg,image/png,application/pdf" onChange={(e) => set(f.name, e.target.files?.[0] ?? "")} className="block w-full text-sm text-foreground file:mr-3 file:rounded-lg file:border file:border-input file:bg-card file:px-3 file:py-2 file:text-sm" />
                  ) : (
                    <Input {...common} type={f.type === "money" || !f.type ? "text" : f.type === "datetime" ? "datetime-local" : f.type} inputMode={f.type === "money" ? "decimal" : undefined} value={v[f.name] ?? ""}
                      autoComplete={f.type === "password" ? "new-password" : "off"} onChange={(e) => set(f.name, f.type === "money" ? e.target.value.replace(/[,\s]/g, "") : e.target.value)} />
                  )}
                  {f.hint && <span className="mt-1 block font-normal">{tr(f.hint)}</span>}
                </div>
              );
            })}
          </div>
        )}
        {dialog.body?.(v)}
        {error && <Notice tone="danger">{error.text}{error.items.length > 0 && <ul className="mt-1 list-disc pl-5 text-xs">{error.items.map((x) => <li key={x}>{x}</li>)}</ul>}</Notice>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" size="lg" onClick={onClose}>{tr("Cancel")}</Button>
          <Button type="submit" size="lg" variant={dialog.danger ? "danger" : "primary"} disabled={busy}>{busy ? tr("Please wait...") : tr(dialog.button ?? "Save")}</Button>
        </div>
      </form>
    </Modal>
  );
}

/** One dialog at a time: `open({...})` shows it, `node` belongs at the end of the page. */
export function useDialog(): { open: (d: Dialog) => void; node: React.ReactNode } {
  const [dialog, setDialog] = useState<{ d: Dialog; n: number } | null>(null);
  const count = useRef(0);
  const open = useCallback((d: Dialog) => setDialog({ d, n: ++count.current }), []);
  return { open, node: dialog && <DialogForm key={dialog.n} dialog={dialog.d} onClose={() => setDialog(null)} /> };
}

export const REASON: Field = { name: "reason", label: "Reason", type: "area" };

export function Act({ label, onClick, tone = "outline" }: { label: string; onClick: () => void; tone?: "outline" | "primary" | "danger" }) {
  const { tr } = useAuth();
  return <Button size="sm" variant={tone} className="whitespace-nowrap" onClick={onClick}>{tr(label)}</Button>;
}

export function Acts({ children }: { children: React.ReactNode }) {
  return <div className="flex justify-end gap-1.5">{children}</div>;
}
