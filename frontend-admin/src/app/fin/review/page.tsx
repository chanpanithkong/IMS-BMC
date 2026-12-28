"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, DataList, Day, type Dialog, Moment, Money, Notice, REASON, type Row, Status, Table, Tabs, useDialog, useLoad } from "@/components/kit";
import { Button, Card, Input, Modal, PageHeader, Section, Select } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { CURRENCIES, post, todayPlus } from "@/lib/ims";

const FREE_ACCOUNTS = ["1020", "1030", "1090", "2200", "4000", "4900", "6100", "6200"];

export default function FinancePage() {
  const { tr, can } = useAuth();
  const [tab, setTab] = useState("bank");
  const [turn, setTurn] = useState(0);
  const [report, setReport] = useState<Row | null>(null);
  const { open, node } = useDialog();
  const ask = (d: Dialog) => open({ done: () => setTurn((n) => n + 1), ...d });
  const { data: waiting } = useLoad(() => apiFetch<Row[]>("/bank-batches/open"), [turn]);
  const accounts = (waiting ?? []).map((a) => ({ value: a.receiving_account_id, label: `${a.branch_code}  ${a.bank_name} ${a.account_no} ${a.currency}` }));

  return (
    <div className="space-y-5">
      <PageHeader title="Finance control" subtitle="Bank deposits, signed days, journal and portfolio check" action={
        tab === "bank" && can("finance", "create") ? <Button onClick={() => ask({
          title: "Enter bank statement", text: "The system adds up the confirmed transfers of these days and compares them with the deposit.", button: "Compare",
          fields: [{ name: "receiving_account_id", label: "Account", type: "select", options: accounts, wide: true }, { name: "batch_no", label: "Statement number" }, { name: "value_date", label: "Date of the deposit", type: "date" }, { name: "settled_from", label: "Transfers from", type: "date" }, { name: "settled_to", label: "Transfers until", type: "date" },
            { name: "fees", label: "Bank fees", type: "money" }, { name: "refunds", label: "Refunds taken off by the bank", type: "money" }, { name: "deposited", label: "Amount deposited", type: "money" }],
          initial: { value_date: todayPlus(0), settled_from: todayPlus(-1), settled_to: todayPlus(-1), fees: "0", refunds: "0" }, submit: (v) => post("/bank-batches", v) })}>{tr("Enter bank statement")}</Button>
        : tab === "journal" && can("finance", "process") ? <Button onClick={() => ask({
          title: "Correction entry", text: "For differences that finance settles by hand. Customer balances and drawers cannot be changed here.", button: "Post", fields: [{ name: "currency", label: "Currency", type: "select", options: CURRENCIES }, { name: "amount", label: "Amount", type: "money" },
            { name: "debit", label: "Debit account", type: "select", options: FREE_ACCOUNTS.map((a) => ({ value: a, label: `${a} ${tr(ACCOUNT[a])}` })) }, { name: "credit", label: "Credit account", type: "select", options: FREE_ACCOUNTS.map((a) => ({ value: a, label: `${a} ${tr(ACCOUNT[a])}` })) }, { name: "memo", label: "Text", wide: true }],
          initial: { credit: "1090" }, submit: (v) => post("/ledger-entries", { currency: v.currency, memo: v.memo, lines: [{ account: v.debit, debit: v.amount }, { account: v.credit, credit: v.amount }] }) })}>{tr("Correction entry")}</Button> : undefined} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "bank", label: "Bank deposits" }, { id: "days", label: "Close the day" }, { id: "journal", label: "Journal" }, { id: "tie", label: "Portfolio check" }]} />

      {tab === "bank" && <>
        <Section title="Transfers without a bank statement" flush><Table loading={!waiting} rows={waiting ?? []} rowKey={(a) => a.receiving_account_id} columns={[{ label: "Branch", render: (a) => a.branch_code }, { label: "Bank", render: (a) => a.bank_name }, { label: "Account", render: (a) => <span className="font-mono text-xs">{a.account_no}</span> }, { label: "Transfers", right: true, render: (a) => a.count }, { label: "Amount", right: true, render: (a) => <Money value={a.gross} currency={a.currency} /> }]} /></Section>
        <DataList path="/bank-batches" turn={turn} columns={[
          { label: "Date", render: (b) => <Day value={b.value_date} /> }, { label: "Statement", render: (b) => <><Code>{b.batch_no}</Code><span className="block text-xs text-muted-foreground">{b.bank_name} {b.account_no}</span></> }, { label: "Transfers", right: true, render: (b) => <Money value={b.gross} currency={b.currency} /> }, { label: "Fees", right: true, render: (b) => <Money value={b.fees} currency={b.currency} /> },
          { label: "Expected", right: true, render: (b) => <Money value={b.expected} currency={b.currency} /> }, { label: "Deposited", right: true, render: (b) => <Money value={b.deposited} currency={b.currency} /> }, { label: "Difference", right: true, render: (b) => <Money value={b.variance} currency={b.currency} className={Number(b.variance) ? "font-semibold text-danger" : ""} /> }, { label: "Status", render: (b) => <Status value={b.status} /> },
          { label: "", render: (b) => b.status === "VARIANCE" && can("finance", "approve") && <Acts><Act label="Accept difference" onClick={() => ask({ title: "Accept difference", button: "Accept difference", text: "The difference stays on the clearing account until it is solved.", fields: [REASON], submit: (v) => post(`/bank-batches/${b.id}/reconcile`, v) })} /></Acts> },
        ]} />
      </>}

      {tab === "days" && <>
        <CloseDay onReport={setReport} onClosed={() => setTurn((n) => n + 1)} />
        <DataList path="/period-closes" turn={turn} columns={[{ label: "Date", render: (p) => <Day value={p.business_date} /> }, { label: "Branch", render: (p) => p.branch_code }, { label: "Signed", render: (p) => <Moment value={p.created_at} /> }, { label: "Code", render: (p) => <span className="font-mono text-xs">{p.digest.slice(0, 16)}</span> }, { label: "Note", render: (p) => p.note ?? "-" },
          { label: "", render: (p) => <Acts><Act label="Open report" onClick={() => setReport(p.report)} /></Acts> }]} />
      </>}

      {tab === "journal" && <DataList path="/ledger-entries" turn={turn} columns={[
        { label: "Date", render: (j) => <Day value={j.business_date} /> }, { label: "Entry", render: (j) => <><Code>{j.journal_no}</Code><span className="block text-xs text-muted-foreground">{j.memo}</span></> },
        { label: "Account", render: (j) => <span className="block space-y-0.5">{(j.entries as Row[]).map((e, i) => <span key={i} className="block whitespace-nowrap khmer-safe">{e.account} {tr(e.account_name)}</span>)}</span> },
        { label: "Debit", right: true, render: (j) => <span className="block space-y-0.5">{(j.entries as Row[]).map((e, i) => <span key={i} className="block">{Number(e.debit) ? <Money value={e.debit} currency={j.currency} /> : "\u00a0"}</span>)}</span> },
        { label: "Credit", right: true, render: (j) => <span className="block space-y-0.5">{(j.entries as Row[]).map((e, i) => <span key={i} className="block">{Number(e.credit) ? <Money value={e.credit} currency={j.currency} /> : "\u00a0"}</span>)}</span> },
      ]} />}
      {tab === "tie" && <TieOut />}
      {report && <DayReport report={report} onClose={() => setReport(null)} />}
      {node}
    </div>
  );
}

const ACCOUNT: Record<string, string> = { "1010": "Cash in drawers", "1020": "Safe", "1030": "Bank", "1040": "KHQR clearing", "1090": "Correction clearing", "1200": "Principal receivable", "1210": "Charge receivable", "2100": "Customer deposits", "2110": "Customer credits", "2200": "Unearned term charge", "4000": "Sales of goods", "4900": "Retained deposits", "6100": "Provider fees", "6200": "Cash over and short" };

function CloseDay({ onReport, onClosed }: { onReport: (r: Row) => void; onClosed: () => void }) {
  const { tr, can, branches, activeBranchId, lang } = useAuth();
  const [branch, setBranch] = useState(activeBranchId);
  const [day, setDay] = useState(todayPlus(0));
  const [note, setNote] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const chosen = branch || branches[0]?.id;
  const run = (work: Promise<unknown>, text?: string) => work.then(() => setMessage(text ? { ok: true, text } : null)).catch((e: Error) => setMessage({ ok: false, text: e.message }));
  return (
    <Card className="space-y-3 p-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="w-56 text-xs font-medium text-muted-foreground khmer-safe">{tr("Branch")}<Select value={chosen ?? ""} onChange={(e) => setBranch(e.target.value)}>{branches.map((b) => <option key={b.id} value={b.id}>{`${b.code}  ${(lang === "km" && b.name_km) || b.name_en}`}</option>)}</Select></label>
        <label className="text-xs font-medium text-muted-foreground khmer-safe">{tr("Date")}<Input type="date" value={day} onChange={(e) => setDay(e.target.value)} /></label>
        <label className="min-w-52 flex-1 text-xs font-medium text-muted-foreground khmer-safe">{tr("Note about open items")}<Input value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <Button variant="outline" onClick={() => run(apiFetch<Row>(`/period-closes/preview?branch_id=${chosen}&business_date=${day}`).then(onReport))}>{tr("Preview")}</Button>
        {can("finance", "approve") && <Button onClick={() => run(post("/period-closes", { branch_id: chosen, business_date: day, note: note || null }).then(onClosed), tr("The day is signed. Nothing more is posted on it."))}>{tr("Sign and close the day")}</Button>}
      </div>
      {message && <Notice tone={message.ok ? "success" : "danger"}>{message.text}</Notice>}
    </Card>
  );
}

function DayReport({ report: r, onClose }: { report: Row; onClose: () => void }) {
  const { tr, ts } = useAuth();
  return (
    <Modal open onClose={onClose} title={`${r.branch} · ${r.business_date}`} maxWidth="max-w-3xl">
      <div className="space-y-5 text-sm">
        {Object.entries(r.currencies as Record<string, Row>).map(([c, x]) => (
          <div key={c}><h4 className="mb-2 font-semibold">{c}</h4>
            <Table rowKey={(e) => e.label} rows={[...Object.entries(x.receipts as Record<string, string>).map(([k, v]) => ({ label: k.split("_").map((w) => ts(w)).join(" · "), value: v })), { label: tr("Reversals"), value: x.reversals }, { label: tr("Refunds"), value: x.refunds }, { label: tr("Principal at the start"), value: x.principal.opening }, { label: tr("New agreements"), value: x.principal.originations }, { label: tr("Principal paid"), value: x.principal.reductions }, { label: tr("Principal at the end"), value: x.principal.closing }]}
              columns={[{ label: "Item", render: (e) => <span className="khmer-safe">{e.label}</span> }, { label: "Amount", right: true, render: (e) => <Money value={e.value} currency={c} /> }]} /></div>))}
        <div><h4 className="mb-2 font-semibold khmer-safe">{tr("Drawers")}</h4><Table rowKey={(d) => d.shift_no} rows={r.drawers} columns={[{ label: "Drawer", render: (d) => <Code>{d.shift_no}</Code> }, { label: "Expected", right: true, render: (d) => <Money value={d.expected} currency={d.currency} /> }, { label: "Counted", right: true, render: (d) => <Money value={d.counted} currency={d.currency} /> }, { label: "Difference", right: true, render: (d) => <Money value={d.variance} currency={d.currency} /> }, { label: "Status", render: (d) => <Status value={d.status} /> }]} /></div>
        <div><h4 className="mb-2 font-semibold khmer-safe">{tr("Open items")}</h4><ul className="space-y-1 khmer-safe">{Object.entries(r.unresolved as Record<string, number>).map(([k, n]) => <li key={k} className="flex justify-between"><span>{tr(OPEN[k])}</span><b className="tabular-nums">{n}</b></li>)}</ul></div>
      </div>
    </Modal>
  );
}

const OPEN: Record<string, string> = { transfers_in_review: "Transfers in review", bank_differences: "Bank differences", refunds_waiting: "Refunds waiting", reversals_waiting: "Reversals waiting" };

function TieOut() {
  const { tr } = useAuth();
  const [start, setStart] = useState(() => `${todayPlus(0).slice(0, 8)}01`);
  const [end, setEnd] = useState(todayPlus(0));
  const { data, error } = useLoad(() => apiFetch<Row[]>(`/portfolio-tie-out?start=${start}&end=${end}`), [start, end]);
  return (
    <Card className="space-y-4 p-4">
      <div className="flex flex-wrap gap-3"><label className="text-xs font-medium text-muted-foreground khmer-safe">{tr("From")}<Input type="date" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} /></label><label className="text-xs font-medium text-muted-foreground khmer-safe">{tr("To")}<Input type="date" value={end} onChange={(e) => e.target.value && setEnd(e.target.value)} /></label></div>
      {error && <Notice tone="danger">{error}</Notice>}
      <Table loading={!data} rows={data ?? []} rowKey={(r) => r.currency} columns={[{ label: "Currency", render: (r) => r.currency }, { label: "Principal at the start", right: true, render: (r) => <Money value={r.opening} currency={r.currency} /> }, { label: "New agreements", right: true, render: (r) => <Money value={r.originations} currency={r.currency} /> }, { label: "Principal paid", right: true, render: (r) => <Money value={r.reductions} currency={r.currency} /> },
        { label: "Principal at the end", right: true, render: (r) => <Money value={r.closing} currency={r.currency} className="font-semibold" /> }, { label: "Open installments", right: true, render: (r) => <Money value={r.open_dues} currency={r.currency} /> }, { label: "Difference", right: true, render: (r) => <Money value={r.difference} currency={r.currency} className={Number(r.difference) ? "font-semibold text-danger" : "text-success"} /> }]} />
    </Card>
  );
}
