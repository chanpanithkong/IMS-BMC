"use client";
import React, { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, DataList, type Dialog, LinkCode, Moment, Money, Name, REASON, Status, Tabs, useDialog, useStatusFilter } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { post } from "@/lib/ims";

function Adjustments() {
  const { ts, can } = useAuth();
  const params = useSearchParams();
  const [tab, setTab] = useState(params.get("tab") ?? "credits");
  const [turn, setTurn] = useState(0);
  const { open, node } = useDialog();
  const ask = (d: Dialog) => open({ done: () => setTurn((n) => n + 1), ...d });
  const refundStates = useStatusFilter("All statuses", ["REQUESTED", "APPROVED", "PAID", "REJECTED"]);
  const reversalStates = useStatusFilter("All statuses", ["REQUESTED", "APPROVED", "REJECTED"]);
  const decide = (kind: string, id: string) => <Acts>
    <Act label="Approve" tone="primary" onClick={() => ask({ title: "Approve", button: "Approve", fields: [REASON], submit: (v) => post(`/${kind}/${id}/decide?accept=true`, v) })} />
    <Act label="Reject" onClick={() => ask({ title: "Reject", button: "Reject", danger: true, fields: [REASON], submit: (v) => post(`/${kind}/${id}/decide?accept=false`, v) })} /></Acts>;
  return (
    <div className="space-y-5">
      <PageHeader title="Credits & refunds" subtitle="Money above the payable amount, refunds and corrected payments" />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "credits", label: "Credits" }, { id: "refunds", label: "Refunds" }, { id: "reversals", label: "Reversals" }]} />
      {tab === "credits" && <DataList path="/credits" turn={turn} columns={[
        { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> }, { label: "Customer", render: (x) => <Name row={x} field="customer_name" /> }, { label: "Credit", right: true, render: (x) => <Money value={x.amount} currency={x.currency} /> }, { label: "Left", right: true, render: (x) => <Money value={x.remaining} currency={x.currency} /> },
        { label: "Reserved", right: true, render: (x) => <Money value={x.reserved} currency={x.currency} /> }, { label: "Since", render: (x) => <Moment value={x.created_at} /> },
        { label: "", render: (x) => Number(x.free) > 0 && <Acts>
          {can("adjustments", "process") && x.contract_status === "ACTIVE" && <Act label="Use" onClick={() => ask({ title: "Use credit for installments", button: "Use", fields: [{ name: "amount", label: "Amount", type: "money" }, { name: "advance", label: "The customer pays later installments in advance", type: "check" }], initial: { amount: x.free }, submit: (v) => post(`/credits/${x.id}/apply`, v) })} />}
          {can("adjustments", "create") && <Act label="Refund" onClick={() => ask({ title: "Ask for refund", button: "Send for approval", fields: [{ name: "amount", label: "Amount", type: "money" }, REASON], initial: { amount: x.free }, submit: (v) => post(`/credits/${x.id}/refund`, v) })} />}</Acts> },
      ]} />}
      {tab === "refunds" && <DataList path="/refunds" turn={turn} filters={[refundStates]} columns={[
        { label: "Refund", render: (r) => <Code>{r.refund_no}</Code> }, { label: "Agreement", render: (r) => <LinkCode href={`/ctr/detail/${r.contract_id}`}>{r.contract_no}</LinkCode> }, { label: "Customer", render: (r) => <Name row={r} field="customer_name" /> }, { label: "From", render: (r) => ts(r.source) }, { label: "Amount", right: true, render: (r) => <Money value={r.amount} currency={r.currency} /> },
        { label: "Reason", render: (r) => r.reason }, { label: "Status", render: (r) => <><Status value={r.status} />{r.paid_method && <span className="mt-1 block text-xs text-muted-foreground khmer-safe">{ts(r.paid_method)} {r.paid_reference}</span>}</> },
        { label: "", render: (r) => r.status === "REQUESTED" && can("adjustments", "approve") ? decide("refunds", r.id) : r.status === "APPROVED" && can("adjustments", "create") && <Acts><Act label="Pay" tone="primary" onClick={() => ask({
          title: "Pay refund", button: "Money is paid", text: "Cash leaves your open drawer. A bank refund is recorded after the bank confirmed it.",
          fields: [{ name: "method", label: "Method", type: "select", options: (can("adjustments", "process") ? ["BANK"] : ["CASH"]).map((v) => ({ value: v, label: ts(v) })) }, { name: "reference", label: "Bank reference", when: (v) => v.method === "BANK" }], submit: (v) => post(`/refunds/${r.id}/pay`, v) })} /></Acts> },
      ]} />}
      {tab === "reversals" && <DataList path="/reversals" turn={turn} filters={[reversalStates]} columns={[
        { label: "Payment", render: (r) => <Code>{r.reference}</Code> }, { label: "Agreement", render: (r) => <LinkCode href={`/ctr/detail/${r.contract_id}`}>{r.contract_no}</LinkCode> }, { label: "Method", render: (r) => ts(r.method) }, { label: "Amount", right: true, render: (r) => <Money value={r.amount} currency={r.currency} /> }, { label: "Reason", render: (r) => r.reason },
        { label: "Asked", render: (r) => <Moment value={r.created_at} /> }, { label: "Status", render: (r) => <Status value={r.status} /> }, { label: "", render: (r) => r.status === "REQUESTED" && can("adjustments", "approve") && decide("reversals", r.id) },
      ]} />}
      {node}
    </div>
  );
}

export default function AdjustmentsPage() {
  return <Suspense fallback={null}><Adjustments /></Suspense>;
}
