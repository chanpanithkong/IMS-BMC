"use client";
import React, { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, DataList, Day, type Dialog, Facts, Moment, Money, Name, Notice, REASON, type Row, Status, Tabs, useDialog, useLoad, useStatusFilter } from "@/components/kit";
import { Button, Card, Input, Modal, PageHeader, Section } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { CURRENCIES, post } from "@/lib/ims";

const NOTES: Record<string, string[]> = { USD: ["100", "50", "20", "10", "5", "2", "1", "0.50", "0.25", "0.10", "0.05", "0.01"], KHR: ["200000", "100000", "50000", "30000", "20000", "15000", "10000", "5000", "2000", "1000", "500", "200", "100", "50"] };

function Count({ shift, onClose, onDone }: { shift: Row; onClose: () => void; onDone: (s: Row) => void }) {
  const { tr } = useAuth();
  const [n, setN] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // In the smallest unit, so 0.10 + 0.20 stays exact
  const unit = shift.currency === "USD" ? 100 : 1;
  const total = NOTES[shift.currency].reduce((sum, d) => sum + Math.round(Number(d) * unit) * Number(n[d] || 0), 0);
  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try { onDone(await post(`/shifts/${shift.id}/close`, { denominations: Object.fromEntries(Object.entries(n).filter(([, v]) => Number(v)).map(([k, v]) => [k, Number(v)])) })); } catch (x) { setError(x instanceof Error ? x.message : String(x)); setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title="Count and close drawer">
      <form onSubmit={send} className="space-y-4">
        <p className="text-sm text-muted-foreground khmer-safe">{tr("Count every note and coin. The expected amount appears only after you send the count, and the count cannot be changed.")}</p>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {NOTES[shift.currency].map((d) => <label key={d} className="flex items-center gap-2 text-sm"><span className="w-20 text-right font-medium tabular-nums"><Money value={d} currency={shift.currency} /></span><Input inputMode="numeric" aria-label={`${d} ${shift.currency}`} value={n[d] ?? ""} onChange={(e) => setN({ ...n, [d]: e.target.value.replace(/\D/g, "") })} /></label>)}
        </div>
        <p className="text-right text-lg khmer-safe">{tr("Counted")}: <b><Money value={(total / unit).toFixed(unit === 100 ? 2 : 0)} currency={shift.currency} /></b></p>
        {error && <Notice tone="danger">{error}</Notice>}
        <div className="flex justify-end gap-2"><Button type="button" variant="outline" size="lg" onClick={onClose}>{tr("Cancel")}</Button><Button type="submit" size="lg" disabled={busy}>{tr("Send count")}</Button></div>
      </form>
    </Modal>
  );
}

function Drawers() {
  const { tr, ts, can, user } = useAuth();
  const params = useSearchParams();
  const cashier = can("drawers", "create");
  const [tab, setTab] = useState(params.get("tab") ?? (cashier ? "mine" : "shifts"));
  const [turn, setTurn] = useState(0);
  const [counting, setCounting] = useState<Row | null>(null);
  const [closed, setClosed] = useState<Row | null>(null);
  const { open, node } = useDialog();
  const again = () => setTurn((n) => n + 1);
  const ask = (d: Dialog) => open({ done: again, ...d });
  const { data: mine } = useLoad(() => (cashier ? apiFetch<Row[]>("/shifts?mine=true&status=OPEN,VARIANCE") : Promise.resolve([])), [turn, cashier]);
  const { data: desks, error } = useLoad(() => (cashier ? apiFetch<Row[]>("/terminals") : Promise.resolve([])), [turn, cashier]);
  const desk = desks?.find((d) => d.this_device);
  const states = useStatusFilter("All statuses", ["OPEN", "VARIANCE", "EXPLAINED", "CLOSED"]);
  const moveStates = useStatusFilter("All statuses", ["PENDING", "CONFIRMED", "REJECTED"]);
  const explain = (s: Row) => ask({ title: "Explain the difference", button: "Send for approval", fields: [{ name: "explanation", label: "What happened", type: "area" }], submit: (v) => post(`/shifts/${s.id}/explain`, v), done: () => { setClosed(null); again(); } });

  return (
    <div className="space-y-5">
      <PageHeader title="Cash drawers" subtitle="One cashier, one drawer, one currency" action={cashier && desk && (mine?.filter((s) => s.status === "OPEN").length ?? 0) < 2 && <Button onClick={() => ask({
        title: "Open drawer", text: "Count the float first. It comes from the safe.", button: "Open drawer", fields: [{ name: "currency", label: "Currency", type: "select", options: CURRENCIES.filter((c) => !mine?.some((s) => s.status === "OPEN" && s.currency === c.value)) }, { name: "opening_float", label: "Counted float", type: "money" }],
        submit: (v) => post("/shifts", { ...v, terminal_id: desk.id }) })}>{tr("Open drawer")}</Button>} />
      <Tabs value={tab} onChange={setTab} tabs={[...(cashier ? [{ id: "mine", label: "My drawer" }] : []), { id: "shifts", label: "All drawers" }, { id: "moves", label: "Cash movements" }]} />
      {error && <Notice tone="danger">{error}</Notice>}
      {closed && <Notice tone={closed.status === "CLOSED" ? "success" : "warning"}>
        <Facts columns={4} items={[{ label: "Expected", value: <Money value={closed.expected} currency={closed.currency} /> }, { label: "Counted", value: <Money value={closed.counted} currency={closed.currency} /> }, { label: "Difference", value: <Money value={closed.variance} currency={closed.currency} /> }, { label: "Status", value: <Status value={closed.status} /> }]} />
        {closed.status === "VARIANCE" && <div className="mt-3"><Act label="Explain the difference" tone="primary" onClick={() => explain(closed)} /></div>}</Notice>}
      {tab === "mine" && <>
        {desks && !desk && <Notice tone="warning">{tr("This device is not paired with a cash desk. Ask the owner or administrator to pair it under Organisation.")}</Notice>}
        {mine?.length === 0 && desk && !closed && <Card className="p-8 text-center text-sm text-muted-foreground khmer-safe">{tr("You have no open drawer at {desk}.", { desk: desk.code })}</Card>}
        {mine?.map((s) => (
          <Section key={s.id} title={`${s.terminal_code} · ${s.currency}`} description={s.shift_no} actions={<Status value={s.status} />}>
            <Facts columns={4} items={[{ label: "Opened", value: <Moment value={s.opened_at} /> }, { label: "Float", value: <Money value={s.opening_float} currency={s.currency} /> }, { label: "Expected", value: s.status === "OPEN" ? <span className="font-normal text-muted-foreground">{tr("Shown after the count")}</span> : <Money value={s.expected} currency={s.currency} /> },
              { label: s.status === "OPEN" ? "Movements waiting" : "Difference", value: s.status === "OPEN" ? s.pending_moves : <Money value={s.variance} currency={s.currency} /> }]} />
            <div className="mt-4 flex flex-wrap gap-2">
              {s.status === "OPEN" && <><Button size="lg" variant="outline" onClick={() => ask({ title: "Move cash", text: "It counts after the receiver has confirmed it.", button: "Send", fields: [{ name: "kind", label: "Type", type: "select", options: ["DROP", "PAID_OUT", "FLOAT_IN"].map((v) => ({ value: v, label: ts(v) })) }, { name: "amount", label: "Amount", type: "money" }, { name: "evidence_ref", label: "Bag or paper number", wide: true }], submit: (v) => post("/cash-moves", { ...v, shift_id: s.id }) })}>{tr("Move cash")}</Button>
                <Button size="lg" onClick={() => setCounting(s)}>{tr("Count and close")}</Button></>}
              {s.status === "VARIANCE" && <Button size="lg" onClick={() => explain(s)}>{tr("Explain the difference")}</Button>}
            </div>
          </Section>))}
      </>}
      {tab === "shifts" && <DataList path="/shifts" turn={turn} filters={[states]} columns={[
        { label: "Drawer", render: (s) => <><Code>{s.shift_no}</Code><span className="block text-xs text-muted-foreground">{s.terminal_code}</span></> }, { label: "Date", render: (s) => <Day value={s.business_date} /> }, { label: "Cashier", render: (s) => <Name row={s} field="cashier_name" /> }, { label: "Float", right: true, render: (s) => <Money value={s.opening_float} currency={s.currency} /> },
        { label: "Expected", right: true, render: (s) => <Money value={s.expected} currency={s.currency} /> }, { label: "Counted", right: true, render: (s) => <Money value={s.counted} currency={s.currency} /> }, { label: "Difference", right: true, render: (s) => <Money value={s.variance} currency={s.currency} className={s.variance && Number(s.variance) !== 0 ? "font-semibold text-danger" : ""} /> },
        { label: "Status", render: (s) => <><Status value={s.status} />{s.explanation && <span className="mt-1 block text-xs text-muted-foreground">{s.explanation}</span>}</> },
        { label: "", render: (s) => s.status === "EXPLAINED" && can("drawers", "approve") && s.cashier_id !== user?.id && <Acts><Act label="Accept difference" tone="primary" onClick={() => ask({ title: "Accept difference", button: "Accept difference", text: s.explanation, fields: [REASON], submit: (v) => post(`/shifts/${s.id}/approve`, v) })} /></Acts> },
      ]} />}
      {tab === "moves" && <DataList path="/cash-moves" turn={turn} filters={[moveStates]} columns={[
        { label: "Time", render: (m) => <Moment value={m.created_at} /> }, { label: "Drawer", render: (m) => <Code>{m.shift_no}</Code> }, { label: "Type", render: (m) => ts(m.kind) }, { label: "Bag or paper number", render: (m) => m.evidence_ref }, { label: "Amount", right: true, render: (m) => <Money value={m.amount} currency={m.currency} /> }, { label: "Status", render: (m) => <Status value={m.status} /> },
        { label: "", render: (m) => m.status === "PENDING" && can("drawers", "approve") && <Acts><Act label="Confirm" tone="primary" onClick={() => ask({ title: "Confirm cash movement", text: "You counted this cash yourself.", button: "Confirm", fields: [REASON], submit: (v) => post(`/cash-moves/${m.id}/confirm?accept=true`, v) })} /><Act label="Reject" onClick={() => ask({ title: "Reject cash movement", danger: true, button: "Reject", fields: [REASON], submit: (v) => post(`/cash-moves/${m.id}/confirm?accept=false`, v) })} /></Acts> },
      ]} />}
      {counting && <Count shift={counting} onClose={() => setCounting(null)} onDone={(s) => { setCounting(null); setClosed(s); again(); }} />}
      {node}
    </div>
  );
}

export default function DrawersPage() {
  return <Suspense fallback={null}><Drawers /></Suspense>;
}
