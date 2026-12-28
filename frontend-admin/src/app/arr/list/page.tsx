"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Code, DataList, Day, LinkCode, Money, Name, Notice, type Row, Status, Table, Tabs, useLoad } from "@/components/kit";
import { Badge, Button, Card, cn, Input, Modal, PageHeader, Select } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { CURRENCIES, post } from "@/lib/ims";

const BUCKETS = ["CURRENT", "1-30", "31-60", "61-90", "90+"];

export default function ArrearsPage() {
  const { tr, can } = useAuth();
  const [tab, setTab] = useState("overdue");
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [ruleModal, setRuleModal] = useState(false);
  const [rForm, setRForm] = useState({ code: "", currency: "USD", rule_type: "FIXED", amount_or_rate: "5", cap_amount: "20", grace_days: "3" });

  const { data: summary } = useLoad(() => apiFetch<Row[]>("/arrears/summary"), [turn]);
  const { data: rules } = useLoad(() => (tab === "rules" ? apiFetch<Row[]>("/charge-rules") : Promise.resolve([])), [tab, turn]);
  const { data: assessments } = useLoad(() => (tab === "assessments" ? apiFetch<Row[]>("/assessments") : Promise.resolve([])), [tab, turn]);
  const { data: waivers } = useLoad(() => (tab === "waivers" ? apiFetch<Row[]>("/waivers") : Promise.resolve([])), [tab, turn]);

  const name = (b: string) => (b === "CURRENT" ? tr("On time") : tr("{days} days", { days: b }));
  const currencies = [...new Set((summary ?? []).map((s) => s.currency as string))];

  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setErr(""); setNote("");
    try { await fn(); setNote(tr(msg)); setTurn((n) => n + 1); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Overdue agreements"
        subtitle="Days are counted from the oldest unpaid due date. Late charges require an approved rule and respect dispute pauses"
        action={
          <div className="flex gap-2">
            {can("arrears", "process") && <Button variant="outline" onClick={() => post("/arrears/recompute").then((r) => { setNote(tr("{count} agreements checked", { count: r.contracts })); setTurn((n) => n + 1); }).catch((e: Error) => setErr(e.message))}>{tr("Check again")}</Button>}
            {can("arrears", "process") && <Button variant="outline" onClick={() => run(() => post("/assessments/run", {}), "Late charge assessment job finished")}>{tr("Run assessments")}</Button>}
            {can("arrears", "create") && <Button onClick={() => setRuleModal(true)}>{tr("New charge rule")}</Button>}
          </div>
        }
      />
      {note && <Notice tone="success">{note}</Notice>}
      {err && <Notice tone="danger">{err}</Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "overdue", label: "Overdue agreements" },
        { id: "rules", label: "Charge rules" },
        { id: "assessments", label: "Late assessments" },
        { id: "waivers", label: "Fee waivers" },
      ]} />

      {tab === "overdue" && (
        <>
          {currencies.map((c) => (
            <div key={c} className="grid grid-cols-2 gap-3 md:grid-cols-5">
              {BUCKETS.map((b) => { const s = summary?.find((x) => x.currency === c && x.bucket === b); const late = b !== "CURRENT"; return (
                <Card key={b} className={cn("p-4", late && s && "border-danger/30")}><p className="text-xs text-muted-foreground khmer-safe">{name(b)} · {c}</p><p className="mt-1 text-xl font-semibold tabular-nums">{s?.contracts ?? 0}</p>
                  <p className="text-xs text-muted-foreground khmer-safe">{late ? <>{tr("Overdue")} <Money value={s?.overdue_amount ?? "0"} currency={c} /></> : <>{tr("Principal")} <Money value={s?.principal_outstanding ?? "0"} currency={c} /></>}</p></Card>); })}
            </div>
          ))}
          <DataList path="/arrears" turn={turn} search="Search agreement or customer..." filters={[{ key: "bucket", label: "All periods", options: BUCKETS.slice(1).map((b) => ({ value: b, label: name(b) })) }, { key: "currency", label: "All currencies", options: CURRENCIES }]} columns={[
            { label: "Agreement", render: (a) => <LinkCode href={`/ctr/detail/${a.contract_id}`}>{a.contract_no}</LinkCode> }, { label: "Customer", render: (a) => <Name row={a} field="customer_name" /> }, { label: "Oldest due date", render: (a) => <Day value={a.oldest_due_date} /> },
            { label: "Days late", right: true, render: (a) => <span className="whitespace-nowrap"><b className="tabular-nums">{a.days_past_due}</b> {a.in_grace && <Badge>Grace</Badge>}</span> }, { label: "Overdue amount", right: true, render: (a) => <Money value={a.overdue_amount} currency={a.currency} className="font-medium text-danger" /> },
            { label: "Principal left", right: true, render: (a) => <Money value={a.principal_outstanding} currency={a.currency} /> }, { label: "Still to pay", right: true, render: (a) => <Money value={a.total_outstanding} currency={a.currency} /> },
          ]} />
        </>
      )}

      {tab === "rules" && (
        <Card className="p-4">
          <Table dense rows={rules ?? []} columns={[
            { label: "Code", render: (r) => <Code>{r.code}</Code> },
            { label: "Currency", render: (r) => r.currency },
            { label: "Type", render: (r) => r.rule_type },
            { label: "Rate / amount", right: true, render: (r) => r.amount_or_rate },
            { label: "Cap", right: true, render: (r) => <Money value={r.cap_amount} currency={r.currency} /> },
            { label: "Grace days", right: true, render: (r) => r.grace_days },
            { label: "Status", render: (r) => <Status value={r.status} /> },
            { label: "Actions", render: (r) => r.status === "DRAFT" && can("arrears", "approve") ? (
              <Button size="sm" onClick={() => run(() => post(`/charge-rules/${r.id}/approve`, { reason: "Approved policy" }), "Charge rule approved")}>{tr("Approve")}</Button>
            ) : null },
          ]} />
        </Card>
      )}

      {tab === "assessments" && (
        <Card className="p-4">
          <Table dense rows={assessments ?? []} columns={[
            { label: "Assessment", render: (a) => <Code>{a.assessment_no}</Code> },
            { label: "Agreement", render: (a) => <LinkCode href={`/ctr/detail/${a.contract_id}`}>{a.contract_no}</LinkCode> },
            { label: "Period", render: (a) => a.period_key },
            { label: "Amount", right: true, render: (a) => <Money value={a.amount} currency={a.currency} /> },
            { label: "Waived", right: true, render: (a) => <Money value={a.waived_amount} currency={a.currency} /> },
            { label: "Open", right: true, render: (a) => <Money value={a.open_amount} currency={a.currency} /> },
            { label: "Status", render: (a) => <Status value={a.status} /> },
          ]} />
        </Card>
      )}

      {tab === "waivers" && (
        <Card className="p-4">
          <Table dense rows={waivers ?? []} columns={[
            { label: "Waiver", render: (w) => <Code>{w.waiver_no}</Code> },
            { label: "Agreement", render: (w) => <LinkCode href={`/ctr/detail/${w.contract_id}`}>{w.contract_no}</LinkCode> },
            { label: "Amount", right: true, render: (w) => <Money value={w.amount} currency={w.currency} /> },
            { label: "Reason", render: (w) => w.reason },
            { label: "Status", render: (w) => <Status value={w.status} /> },
            { label: "Actions", render: (w) => w.status === "REQUESTED" && can("arrears", "approve") ? (
              <Button size="sm" onClick={() => run(() => post(`/waivers/${w.id}/decide?accept=true`, { reason: "Approved waiver" }), "Waiver approved")}>{tr("Approve")}</Button>
            ) : null },
          ]} />
        </Card>
      )}

      <Modal open={ruleModal} onClose={() => setRuleModal(false)} title="New late charge rule">
        <div className="space-y-3">
          <Input placeholder="Rule code (e.g. LATE-USD-01)" value={rForm.code} onChange={(e) => setRForm({ ...rForm, code: e.target.value })} />
          <Select value={rForm.currency} onChange={(e) => setRForm({ ...rForm, currency: e.target.value })}>{CURRENCIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</Select>
          <Select value={rForm.rule_type} onChange={(e) => setRForm({ ...rForm, rule_type: e.target.value })}><option value="FIXED">Fixed amount</option><option value="PERCENT">Percentage</option></Select>
          <Input placeholder="Amount or rate" value={rForm.amount_or_rate} onChange={(e) => setRForm({ ...rForm, amount_or_rate: e.target.value })} />
          <Input placeholder="Cap amount" value={rForm.cap_amount} onChange={(e) => setRForm({ ...rForm, cap_amount: e.target.value })} />
          <Input type="number" placeholder="Grace days" value={rForm.grace_days} onChange={(e) => setRForm({ ...rForm, grace_days: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/charge-rules", { ...rForm, grace_days: Number(rForm.grace_days) }); setRuleModal(false); }, "Charge rule created")}>{tr("Create rule")}</Button>
        </div>
      </Modal>
    </div>
  );
}
