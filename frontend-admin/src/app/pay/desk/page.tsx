"use client";
import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Search } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Code, Day, Money, Name, Notice, type Row, Status, Table, useLoad } from "@/components/kit";
import { Button, Card, cn, Input, PageHeader } from "@/components/ui";
import { ApiError, apiFetch, apiFetchPage, openFile } from "@/lib/api";
import { newKey, post } from "@/lib/ims";

const digits = (v: string) => v.replace(/[^0-9.]/g, "");

function Desk() {
  const { tr, ts, can } = useAuth();
  const params = useSearchParams();
  const [q, setQ] = useState("");
  const [id, setId] = useState(params.get("contract") ?? "");
  const [method, setMethod] = useState<"CASH" | "KHQR">("CASH");
  const [amount, setAmount] = useState("");
  const [tendered, setTendered] = useState("");
  const [advance, setAdvance] = useState(false);
  const [plan, setPlan] = useState<Row | null>(null);
  const [result, setResult] = useState<Row | null>(null);
  const [intent, setIntent] = useState<Row | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const key = useRef(newKey());
  const { data: found } = useLoad(async () => (id ? [] : (await apiFetchPage<Row>(`/contracts?page_size=8&q=${encodeURIComponent(q)}`)).data.filter((c) => ["ACTIVE", "SIGNED"].includes(c.status))), [q, id]);
  const { data: c, reload, error: loadError } = useLoad<Row | null>(() => (id ? apiFetch<Row>(`/contracts/${id}`) : Promise.resolve(null)), [id]);
  const { data: drawers } = useLoad(() => apiFetch<Row[]>("/shifts?status=OPEN&mine=true"), [result]);
  const deposit = c?.status === "SIGNED";
  const current = c && c.id === id ? c : null;
  const drawer = drawers?.find((d) => d.currency === current?.currency);

  // The proposed amount is what is payable now; the cashier can change it
  useEffect(() => {
    if (!current) return;
    setError("");
    if (current.status === "SIGNED") { setAmount(current.deposit); setTendered(current.deposit); return; }
    if (current.status !== "ACTIVE") return;
    post(`/contracts/${current.id}/preview`, { amount: current.currency === "USD" ? "0.01" : "1" }).then((p) => { setAmount(p.payable_now); setTendered(p.payable_now); }).catch((e: Error) => setError(e.message));
  }, [current]);

  // What the amount would pay, as the server calculates it
  useEffect(() => {
    if (!current || current.status !== "ACTIVE" || !Number(amount)) { setPlan(null); return; }
    let now = true;
    const t = setTimeout(() => post(`/contracts/${current.id}/preview`, { amount, advance }).then((p) => { if (now) { setPlan(p); setError(""); } }).catch((e: Error) => { if (now) { setPlan(null); setError(e.message); } }), 250);
    return () => { now = false; clearTimeout(t); };
  }, [current, amount, advance]);

  const poll = useCallback(async (quiet = true) => {
    if (!intent) return;
    try {
      const next = quiet ? await apiFetch<Row>(`/intents/${intent.id}`) : await post(`/intents/${intent.id}/refresh`);
      setIntent(next);
      setError("");
      if (next.status === "PAID") reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setIntent({ ...intent, status: "UNKNOWN" });
    }
  }, [intent, reload]);
  useEffect(() => {
    if (!intent || intent.status !== "ACTIVE") return;
    const t = setTimeout(() => poll(true), 3000);
    return () => clearTimeout(t);
  }, [intent, poll]);

  const choose = (next: string) => { setId(next); setQ(""); setResult(null); setIntent(null); setPlan(null); setAdvance(false); setError(""); key.current = newKey(); };
  const act = async (work: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try { await work(); } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      if (e instanceof ApiError && e.status === 412) reload();
      if (e instanceof ApiError && e.status >= 400 && e.status < 500) key.current = newKey(); // refused, so nothing was posted; after a lost answer the key stays
    } finally { setBusy(false); }
  };
  const cash = () => act(async () => {
    const r = await post(`/contracts/${id}/cash`, { currency: current?.currency, tendered: tendered || amount, intended_amount: amount, schedule_version: current?.schedule_version, ledger_seq: deposit ? null : current?.ledger_seq, purpose: deposit ? "DEPOSIT" : "INSTALLMENT", advance }, { "Idempotency-Key": key.current });
    key.current = newKey();
    setResult(r);
    reload();
  });
  const khqr = () => act(async () => setIntent(await post(`/contracts/${id}/khqr`, { amount, purpose: deposit ? "DEPOSIT" : "INSTALLMENT", advance })));
  const print = (receipt: string) => act(() => openFile(`/receipts/${receipt}/print`, "POST"));
  const change = Number(tendered || 0) - Number(amount || 0);
  const cur = current?.currency ?? "USD";
  const next = (current?.dues as Row[] | undefined)?.filter((d) => d.status !== "PAID").slice(0, 4) ?? [];

  return (
    <div className="space-y-5">
      <PageHeader title="Cash desk" subtitle="Find the agreement, check the amount and print the receipt" action={drawers && (drawers.length
        ? <span className="text-sm text-muted-foreground khmer-safe">{drawers.map((d) => `${d.terminal_code} · ${d.currency}`).join("  |  ")}</span>
        : <Link href="/fin/list" className="text-sm font-medium text-primary underline khmer-safe">{tr("No drawer is open. Open one for cash")}</Link>)} />
      {!id && (
        <Card className="p-4">
          <div className="relative"><Search className="pointer-events-none absolute left-3 top-1/2 size-5 -translate-y-1/2 text-muted-foreground" />
            <Input autoFocus className="h-12 pl-10 text-base" placeholder="Agreement number, name, phone or serial number..." value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <div className="mt-3 divide-y divide-border">
            {(found ?? []).map((x) => (
              <button key={x.id} type="button" onClick={() => choose(x.id)} className="flex min-h-14 w-full cursor-pointer flex-wrap items-center justify-between gap-3 rounded-lg px-3 py-2 text-left hover:bg-accent focus-visible:bg-accent">
                <span className="flex flex-wrap items-center gap-3"><Code>{x.contract_no}</Code><Name row={x} field="customer_name" /></span><span className="flex items-center gap-3 text-sm"><Name row={x} field="product_name" /><Status value={x.days_past_due > 0 ? "OVERDUE" : x.status} /></span>
              </button>))}
            {found?.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground khmer-safe">{tr("No open agreement found")}</p>}
          </div>
        </Card>
      )}
      {loadError && <Notice tone="danger">{loadError}</Notice>}
      {current && (
        <div className="grid gap-5 lg:grid-cols-[1fr_24rem]">
          <Card className="p-5">
            <div className="flex flex-wrap items-start justify-between gap-3"><div><Code>{current.contract_no}</Code><Name row={current} field="customer_name" /><p className="text-sm text-muted-foreground khmer-safe">{current.product_name_en} · {current.serial}</p></div>
              <div className="flex items-center gap-2"><Status value={current.days_past_due > 0 ? "OVERDUE" : current.status} /><Button variant="outline" size="sm" onClick={() => choose("")}>{tr("Another agreement")}</Button></div></div>
            {deposit ? <p className="mt-5 text-sm khmer-safe">{current.deposit_case?.status === "HELD" ? tr("The deposit is paid.") : tr("This payment is the deposit agreed in the contract.")} <b><Money value={current.deposit} currency={cur} /></b></p> : (
              <div className="mt-4"><Table rows={next} columns={[{ label: "No.", render: (d) => d.ordinal }, { label: "Due date", render: (d) => <Day value={d.effective_date} /> }, { label: "Payment", right: true, render: (d) => <Money value={d.amount} currency={cur} /> }, { label: "Paid", right: true, render: (d) => <Money value={d.paid} currency={cur} /> }, { label: "Left", right: true, render: (d) => <Money value={d.remaining} currency={cur} className="font-semibold" /> }, { label: "Status", render: (d) => <Status value={d.status} /> }]} />
                {current.position && <p className="mt-3 text-sm text-muted-foreground khmer-safe">{tr("Still to pay")}: <b className="text-foreground"><Money value={current.position.scheduled_remaining} currency={cur} /></b> · {tr("Installments left")}: <b className="text-foreground">{current.position.rows_remaining}</b></p>}</div>)}
          </Card>

          <Card className="space-y-4 p-5">
            {result ? (
              <div className="space-y-3">
                <Notice tone="success"><b>{tr("Payment posted")}</b></Notice>
                <p className="text-3xl font-semibold"><Money value={result.amount} currency={cur} /></p>
                {Number(result.change) > 0 && <p className="text-lg khmer-safe">{tr("Change to give back")}: <b><Money value={result.change} currency={cur} /></b></p>}
                {result.scheduled_remaining !== undefined && <p className="text-sm khmer-safe">{tr("Still to pay")}: <Money value={result.scheduled_remaining} currency={cur} /></p>}
                {Number(result.credit_created) > 0 && <Notice>{tr("Unused credit")}: <Money value={result.credit_created} currency={cur} /></Notice>}
                <p className="text-sm text-muted-foreground"><Code>{result.receipt_no}</Code></p>
                {can("payments", "export") && <Button size="lg" className="w-full" onClick={() => print(result.receipt_id)}>{tr("Print receipt")}</Button>}
                <Button size="lg" variant="outline" className="w-full" onClick={() => choose("")}>{tr("Next customer")}</Button>
              </div>
            ) : intent ? (
              <div className="space-y-3 text-center">
                {intent.sandbox && <Notice tone="warning">{tr("Test bank. No real money moves.")}</Notice>}
                <p className="text-2xl font-semibold"><Money value={intent.amount} currency={intent.currency} /></p>
                {["ACTIVE", "UNKNOWN"].includes(intent.status) && intent.status === "ACTIVE" && <div className="mx-auto w-56 rounded-xl bg-white p-2 [&_svg]:h-auto [&_svg]:w-full" role="img" aria-label={tr("KHQR code")} dangerouslySetInnerHTML={{ __html: intent.qr_svg }} />}
                <p className="text-sm khmer-safe">{intent.payee} · {intent.bank}</p>
                <div className="flex items-center justify-center gap-2"><Status value={intent.status} />{intent.status === "ACTIVE" && <Countdown until={intent.expires_at} onEnd={() => poll(true)} />}</div>
                {intent.status === "UNKNOWN" && <Notice tone="warning">{tr("The result is not known yet. Ask the bank before you take the money another way.")}</Notice>}
                {intent.status === "PAID" ? <>{intent.receipt_id && can("payments", "export") && <Button size="lg" className="w-full" onClick={() => print(intent.receipt_id)}>{tr("Print receipt")}</Button>}<Button size="lg" variant="outline" className="w-full" onClick={() => choose("")}>{tr("Next customer")}</Button></>
                  : <><Button size="lg" className="w-full" disabled={busy} onClick={() => act(() => poll(false))}>{tr("Ask the bank")}</Button>
                    {intent.sandbox && intent.status === "ACTIVE" && <Button size="lg" variant="outline" className="w-full" disabled={busy} onClick={() => act(async () => { await post("/khqr-sandbox/pay", { reference: intent.reference }); await poll(true); })}>{tr("Pay as test customer")}</Button>}
                    {intent.status !== "UNKNOWN" && <Button size="lg" variant="ghost" className="w-full" onClick={() => setIntent(null)}>{tr("Back")}</Button>}</>}
              </div>
            ) : deposit && current.deposit_case?.status === "HELD" ? <Notice tone="success">{tr("The deposit is paid.")}</Notice> : !["ACTIVE", "SIGNED"].includes(current.status) ? <Notice>{ts(current.status)}</Notice> : (
              <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (method === "CASH") cash(); else khqr(); }}>
                <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label={tr("Method")}>
                  {(["CASH", "KHQR"] as const).map((m) => <button key={m} type="button" role="radio" aria-checked={method === m} onClick={() => setMethod(m)} className={cn("min-h-12 cursor-pointer rounded-lg border text-sm font-semibold khmer-safe", method === m ? "border-primary bg-accent" : "border-border")}>{ts(m)}</button>)}
                </div>
                <label className="block text-xs font-medium text-muted-foreground khmer-safe">{tr("Amount to pay")} ({cur})<Input className="mt-1 h-12 text-xl font-semibold" inputMode="decimal" readOnly={deposit} value={amount} onChange={(e) => setAmount(digits(e.target.value))} /></label>
                {method === "CASH" && <label className="block text-xs font-medium text-muted-foreground khmer-safe">{tr("Received from the customer")}<Input className="mt-1 h-12 text-xl font-semibold" inputMode="decimal" value={tendered} onChange={(e) => setTendered(digits(e.target.value))} /></label>}
                {method === "CASH" && change > 0 && <p className="text-base khmer-safe">{tr("Change to give back")}: <b className="tabular-nums"><Money value={change.toFixed(cur === "USD" ? 2 : 0)} currency={cur} /></b></p>}
                {!deposit && <label className="flex min-h-11 items-center gap-2 text-sm khmer-safe"><input type="checkbox" className="size-5" checked={advance} onChange={(e) => setAdvance(e.target.checked)} />{tr("The customer pays later installments in advance")}</label>}
                {plan && <div className="rounded-lg bg-muted/60 p-3 text-sm khmer-safe"><p className="mb-1 font-medium">{tr("This payment covers")}</p>{(plan.parts as Row[]).map((p, i) => <p key={i} className="flex justify-between"><span>{tr("Installment")} {p.row} · {ts(p.kind)}</span><Money value={p.amount} currency={cur} /></p>)}
                  {Number(plan.credit) > 0 && <p className="flex justify-between text-warning"><span>{tr("Kept as credit")}</span><Money value={plan.credit} currency={cur} /></p>}</div>}
                {method === "CASH" && drawers && !drawer && <Notice tone="warning">{tr("Open your {currency} drawer first", { currency: cur })} <Link className="font-medium underline" href="/fin/list">{tr("Drawers")}</Link></Notice>}
                <Button type="submit" size="lg" className="w-full" disabled={busy || !Number(amount) || (method === "CASH" && (change < 0 || !drawer))}>{busy ? tr("Please wait...") : method === "CASH" ? tr("Post cash payment") : tr("Show KHQR")}</Button>
              </form>
            )}
            {error && <Notice tone="danger">{error}</Notice>}
          </Card>
        </div>
      )}
    </div>
  );
}

function Countdown({ until, onEnd }: { until: string; onEnd: () => void }) {
  const [left, setLeft] = useState(() => Math.max(0, Math.round((new Date(until).getTime() - Date.now()) / 1000)));
  const end = useRef(onEnd);
  end.current = onEnd;
  useEffect(() => {
    const t = setInterval(() => setLeft(() => { const s = Math.max(0, Math.round((new Date(until).getTime() - Date.now()) / 1000)); if (s === 0) { clearInterval(t); end.current(); } return s; }), 1000);
    return () => clearInterval(t);
  }, [until]);
  return <span className="font-mono text-sm tabular-nums" aria-live="off">{Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</span>;
}

export default function DeskPage() {
  return <Suspense fallback={null}><Desk /></Suspense>;
}
