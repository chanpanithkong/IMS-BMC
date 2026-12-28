"use client";
import React, { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, DataList, Day, type Dialog, Facts, Moment, Money, Name, Notice, type Row, Status, Table, useDialog, useLoad, useStatusFilter } from "@/components/kit";
import { Badge, Button, cn, Input, Modal, PageHeader, Select } from "@/components/ui";
import { apiFetch, apiFetchPage, downloadFile } from "@/lib/api";
import { findCustomers, post, todayPlus } from "@/lib/ims";

function ScheduleTable({ rows, currency }: { rows: Row[]; currency: string }) {
  const { tr } = useAuth();
  const m = (k: string) => function Cell(r: Row) { return <Money value={r[k]} currency={currency} />; };
  return <Table rows={rows} rowKey={(r) => r.ordinal} columns={[
    { label: "No.", render: (r) => r.ordinal }, { label: "Due date", render: (r) => <><Day value={r.effective_date} />{r.effective_date !== r.due_date && <span className="block text-xs text-muted-foreground khmer-safe">{tr("Moved from")} <Day value={r.due_date} /></span>}</> },
    { label: "Principal", right: true, render: m("principal") }, { label: "Term charge", right: true, render: m("charge") }, { label: "Payment", right: true, render: m("payment") }, { label: "Balance", right: true, render: m("closing") }]} />;
}

function NewQuote({ onSaved, onClose, replaces }: { onSaved: () => void; onClose: () => void; replaces?: Row }) {
  const { tr, ts, lang } = useAuth();
  const { data: products } = useLoad(async () => (await apiFetchPage<Row>("/products?status=ACTIVE&page_size=100")).data, []);
  const { data: plans } = useLoad(() => apiFetch<Row[]>("/plans"), []);
  const [f, setF] = useState<Row>({ product_id: replaces?.product_id ?? "", currency: replaces?.currency ?? "USD", deposit: replaces?.deposit ?? "", term_count: String(replaces?.term_count ?? ""), first_due_date: replaces?.first_due_date ?? todayPlus(30), chosen: [], asset_id: "" });
  const [who, setWho] = useState<{ q: string; id: string; label: string }>({ q: "", id: replaces?.customer_id ?? "", label: replaces ? `${replaces.customer_no} ${replaces.customer_name_en}` : "" });
  const [offers, setOffers] = useState<Row[] | null>(null);
  const [pick, setPick] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { data: people } = useLoad(() => (who.id ? Promise.resolve([]) : findCustomers(who.q)), [who.q, who.id]);
  const { data: units } = useLoad(async () => (f.product_id ? (await apiFetchPage<Row>(`/assets?free=true&page_size=50&product_id=${f.product_id}`)).data : []), [f.product_id]);
  const set = (v: Row) => { setF((old) => ({ ...old, ...v })); setOffers(null); };
  const product = products?.find((p) => p.id === f.product_id);
  const versions = (plans ?? []).filter((p) => p.currency === f.currency).flatMap((p) => p.versions.filter((v: Row) => v.sellable).map((v: Row) => ({ ...v, name: (lang === "km" && p.name_km) || p.name_en })));
  const terms = [...new Set(versions.filter((v) => f.chosen.length === 0 || f.chosen.includes(v.id)).flatMap((v) => v.tenors as number[]))].sort((a, b) => a - b);
  const base = { product_id: f.product_id, currency: f.currency, deposit: f.deposit || "0", term_count: Number(f.term_count), first_due_date: f.first_due_date };

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try { await work(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };
  const compare = () => run(async () => {
    const list = await post<Row[]>("/quotes/compare", { ...base, plan_version_ids: f.chosen });
    setOffers(list);
    setPick(list.length === 1 ? list[0].plan_version_id : "");
  });
  const save = () => run(async () => {
    await post("/quotes", { ...base, plan_version_id: pick, customer_id: who.id || null, asset_id: f.asset_id || null, replaces_id: replaces?.id ?? null });
    onSaved();
  });
  const label = (text: string, child: React.ReactNode, wide = false) => <label className={cn("block text-xs font-medium text-muted-foreground khmer-safe", wide && "sm:col-span-2")}><span className="mb-1 block">{tr(text)}</span>{child}</label>;
  const chosen = offers?.find((o) => o.plan_version_id === pick);

  return (
    <Modal open onClose={onClose} title={replaces ? tr("Replace quote") : tr("New quote")} maxWidth="max-w-4xl">
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {label("Product", <Select value={f.product_id} onChange={(e) => { const p = products?.find((x) => x.id === e.target.value); set({ product_id: e.target.value, asset_id: "", currency: p?.prices[0]?.currency ?? "USD", chosen: [] }); }}><option value="">{tr("Select...")}</option>
            {products?.map((p) => <option key={p.id} value={p.id}>{`${p.sku}  ${(lang === "km" && p.name_km) || p.name_en}`}</option>)}</Select>, true)}
          {label("Currency", <Select value={f.currency} onChange={(e) => set({ currency: e.target.value, chosen: [] })}>{(product?.prices ?? [{ currency: "USD" }]).map((p: Row) => <option key={p.currency} value={p.currency}>{p.currency}</option>)}</Select>)}
          <div className="text-xs font-medium text-muted-foreground khmer-safe"><span className="mb-1 block">{tr("Net price")}</span><p className="py-2 text-sm text-foreground">{product ? <Money value={product.prices.find((p: Row) => p.currency === f.currency)?.net} currency={f.currency} /> : "-"}</p></div>
        </div>
        <fieldset>
          <legend className="mb-1 text-xs font-medium text-muted-foreground khmer-safe">{tr("Plans to compare (up to three)")}</legend>
          <div className="flex flex-wrap gap-2">
            {versions.map((v) => { const on = f.chosen.includes(v.id); return (
              <button key={v.id} type="button" aria-pressed={on} disabled={!on && f.chosen.length === 3} onClick={() => set({ chosen: on ? f.chosen.filter((x: string) => x !== v.id) : [...f.chosen, v.id] })}
                className={cn("min-h-11 cursor-pointer rounded-lg border px-3 py-2 text-left text-sm khmer-safe disabled:opacity-50", on ? "border-primary bg-accent" : "border-border hover:border-primary/40")}>{v.name}<span className="block text-xs text-muted-foreground">{ts(v.method)} · {tr("Deposit")} ≥ {v.min_deposit_pct}%</span></button>); })}
            {versions.length === 0 && <p className="text-sm text-muted-foreground">{tr("No plan is sold in this currency")}</p>}
          </div>
        </fieldset>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {label("Deposit", <Input inputMode="decimal" value={f.deposit} onChange={(e) => set({ deposit: e.target.value.replace(/[,\s]/g, "") })} />)}
          {label("Installments", <Select value={f.term_count} onChange={(e) => set({ term_count: e.target.value })}><option value="">{tr("Select...")}</option>{terms.map((n) => <option key={n} value={n}>{String(n)}</option>)}</Select>)}
          {label("First due date", <Input type="date" value={f.first_due_date} onChange={(e) => set({ first_due_date: e.target.value })} />)}
        </div>
        {error && <Notice tone="danger">{error}</Notice>}
        {!offers && <div className="flex justify-end"><Button size="lg" disabled={busy || !f.product_id || !f.chosen.length || !f.term_count} onClick={compare}>{tr("Calculate")}</Button></div>}
        {offers && (
          <>
            <div className="grid gap-3 md:grid-cols-3">
              {offers.map((o) => (
                <button key={o.plan_version_id} type="button" aria-pressed={pick === o.plan_version_id} onClick={() => setPick(o.plan_version_id)} className={cn("cursor-pointer rounded-xl border p-3 text-left", pick === o.plan_version_id ? "border-primary bg-accent" : "border-border hover:border-primary/40")}>
                  <span className="block text-sm font-semibold khmer-safe">{(lang === "km" && o.plan_name_km) || o.plan_name_en}</span>
                  <span className="mt-1 block text-xl font-semibold"><Money value={o.installment} currency={o.currency} /></span><span className="block text-xs text-muted-foreground khmer-safe">× {o.term_count} · {ts(o.frequency)}</span>
                  <span className="mt-2 block text-sm khmer-safe">{tr("Total payable")}: <b><Money value={o.total_payable} currency={o.currency} /></b></span>
                  <span className="mt-1 flex flex-wrap gap-1">{offers.length > 1 && o.lowest_total && <Badge tone="emerald">Lowest total</Badge>}{offers.length > 1 && o.lowest_installment && !o.lowest_total && <Badge tone="amber">Lowest installment, not the lowest total</Badge>}</span>
                </button>
              ))}
            </div>
            {chosen && (
              <>
                <Facts columns={4} items={[{ label: "Cash price", value: <Money value={chosen.cash_price} currency={f.currency} /> }, { label: "Discount", value: <Money value={chosen.discount} currency={f.currency} /> }, { label: "Deposit", value: <Money value={chosen.deposit} currency={f.currency} /> }, { label: "Financed amount", value: <Money value={chosen.principal} currency={f.currency} /> },
                  { label: "Term charge", value: <Money value={chosen.charge_total} currency={f.currency} /> }, { label: "Fees", value: <Money value={chosen.fees} currency={f.currency} /> }, { label: "Total payable", value: <Money value={chosen.total_payable} currency={f.currency} /> }]} />
                <div className="max-h-64 overflow-y-auto rounded-lg border border-border px-2"><ScheduleTable rows={chosen.rows} currency={f.currency} /></div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="text-xs font-medium text-muted-foreground khmer-safe"><span className="mb-1 block">{tr("Customer")}</span>
                    {who.id ? <p className="flex items-center justify-between rounded-lg border border-primary/40 bg-accent px-3 py-2 text-sm text-foreground">{who.label}{!replaces && <button type="button" className="cursor-pointer text-xs text-primary underline" onClick={() => setWho({ q: "", id: "", label: "" })}>{tr("Change")}</button>}</p>
                      : <><Input placeholder="Type to search..." aria-label={tr("Customer")} value={who.q} onChange={(e) => setWho({ ...who, q: e.target.value })} /><div className="mt-1 max-h-32 overflow-y-auto rounded-lg border border-border">{people?.map((p) => <button key={p.value} type="button" onClick={() => setWho({ q: "", id: p.value, label: p.label })} className="block w-full cursor-pointer px-3 py-2 text-left text-sm text-foreground hover:bg-accent khmer-safe">{p.label}</button>)}</div></>}
                  </div>
                  {label("Unit", <Select value={f.asset_id} onChange={(e) => setF({ ...f, asset_id: e.target.value })}><option value="">{tr("Choose later")}</option>{units?.map((u) => <option key={u.id} value={u.id}>{`${u.serial} (${u.branch_code})`}</option>)}</Select>)}
                </div>
                <p className="text-xs text-muted-foreground khmer-safe">{tr("The unit is reserved for 30 minutes. An application needs both the customer and the unit.")}</p>
                <div className="flex justify-end gap-2"><Button variant="outline" size="lg" onClick={onClose}>{tr("Cancel")}</Button><Button size="lg" disabled={busy} onClick={save}>{tr("Save quote")}</Button></div>
              </>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}

function Quotes() {
  const { tr, can } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const [turn, setTurn] = useState(0);
  const [making, setMaking] = useState<{ replaces?: Row } | null>(params.get("create") === "1" ? {} : null);
  const [view, setView] = useState<Row | null>(null);
  const [problem, setProblem] = useState("");
  const { open, node } = useDialog();
  const again = () => setTurn((n) => n + 1);
  const ask = (d: Dialog) => open({ done: () => { setView(null); again(); }, ...d });
  const states = useStatusFilter("All statuses", ["OPEN", "USED", "EXPIRED", "SUPERSEDED"]);
  return (
    <div className="space-y-5">
      <PageHeader title="Quotes" subtitle="Compare plans, show every cost and reserve the unit" action={can("quotes", "create") && <Button onClick={() => setMaking({})}>{tr("New quote")}</Button>} />
      <DataList path="/quotes" turn={turn} search="Search quote number or customer..." filters={[states]} initial={{ q: params.get("q") ?? "" }} columns={[
        { label: "Quote", render: (q) => <button type="button" onClick={() => setView(q)} className="cursor-pointer whitespace-nowrap font-mono text-xs font-semibold text-primary hover:underline">{q.quote_no}</button> },
        { label: "Customer", render: (q) => (q.customer_id ? <Name row={q} field="customer_name" /> : "-") }, { label: "Product", render: (q) => <Name row={q} field="product_name" /> }, { label: "Installment", right: true, render: (q) => <span className="whitespace-nowrap"><Money value={q.installment} currency={q.currency} /> × {q.term_count}</span> },
        { label: "Total payable", right: true, render: (q) => <Money value={q.total_payable} currency={q.currency} /> }, { label: "Valid until", render: (q) => <Moment value={q.expires_at} /> }, { label: "Status", render: (q) => <Status value={q.status} /> },
        { label: "", render: (q) => <Acts><Act label="Open" onClick={() => setView(q)} /></Acts> },
      ]} />
      {view && (
        <Modal open onClose={() => setView(null)} title={view.quote_no} maxWidth="max-w-3xl">
          <div className="space-y-4">
            <Facts items={[{ label: "Customer", value: view.customer_id ? <Name row={view} field="customer_name" /> : "-" }, { label: "Product", value: <Name row={view} field="product_name" /> }, { label: "Serial number", value: view.serial ? <Code>{view.serial}</Code> : "-" }, { label: "Cash price", value: <Money value={view.cash_price} currency={view.currency} /> },
              { label: "Discount", value: <Money value={view.discount} currency={view.currency} /> }, { label: "Deposit", value: <Money value={view.deposit} currency={view.currency} /> }, { label: "Financed amount", value: <Money value={view.principal} currency={view.currency} /> }, { label: "Term charge", value: <Money value={view.charge_total} currency={view.currency} /> }, { label: "Total payable", value: <Money value={view.total_payable} currency={view.currency} /> }]} />
            <div className="max-h-72 overflow-y-auto rounded-lg border border-border px-2"><ScheduleTable rows={view.rows} currency={view.currency} /></div>
            {view.confirmed_at && <Notice tone="success">{tr("The customer confirmed this quote")} · <Moment value={view.confirmed_at} /></Notice>}
            {problem && <Notice tone="danger">{problem}</Notice>}
            <div className="flex flex-wrap justify-end gap-2">
              {can("quotes", "export") && <Button variant="outline" onClick={() => downloadFile(`/quotes/${view.id}/pdf`, `${view.quote_no}.pdf`).then(() => setProblem("")).catch((e: Error) => setProblem(e.message))}>PDF</Button>}
              {can("quotes", "create") && ["OPEN", "USED"].includes(view.status) && <Button variant="outline" onClick={() => { setMaking({ replaces: view }); setView(null); }}>{tr("Replace")}</Button>}
              {can("quotes", "update") && view.status === "OPEN" && !view.confirmed_at && view.customer_id && view.asset_id && <Button variant="outline" onClick={() => ask({ title: "Customer confirms", text: "The customer has seen the price, the deposit, all dates and the total, and agrees.", button: "Customer confirms", submit: () => post(`/quotes/${view.id}/confirm`) })}>{tr("Customer confirms")}</Button>}
              {can("applications", "create") && view.status === "OPEN" && view.customer_id && view.asset_id && <Button onClick={() => ask({ title: "Start application", text: "Income, documents and guarantor are added in the next step.", button: "Start application", submit: () => post("/applications", { quote_id: view.id }), done: (a) => router.push(`/app/detail/${(a as Row).id}`) })}>{tr("Start application")}</Button>}
            </div>
          </div>
        </Modal>
      )}
      {making && <NewQuote replaces={making.replaces} onClose={() => setMaking(null)} onSaved={() => { setMaking(null); again(); }} />}
      {node}
    </div>
  );
}

export default function QuotesPage() {
  return <Suspense fallback={null}><Quotes /></Suspense>;
}
