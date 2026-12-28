"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, DataList, LinkCode, Moment, Money, REASON, Status, useDialog, useStatusFilter } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { findContracts, post } from "@/lib/ims";

export default function TransfersPage() {
  const { ts, can } = useAuth();
  const [turn, setTurn] = useState(0);
  const { open, node } = useDialog();
  const done = () => setTurn((n) => n + 1);
  const states = useStatusFilter("All statuses", ["REVIEW", "POSTED", "DUPLICATE", "RESOLVED"]);
  return (
    <div className="space-y-5">
      <PageHeader title="Bank transfers" subtitle="What the bank confirmed. A transfer that does not fit waits here and never changes a balance by itself" />
      <DataList path="/gateway-events" turn={turn} filters={[states]} initial={{ status: "REVIEW" }} columns={[
        { label: "Settled at", render: (e) => <Moment value={e.settled_at} /> }, { label: "Transfer", render: (e) => <><Code>{e.provider_tx}</Code><span className="block font-mono text-xs text-muted-foreground">{e.reference}</span></> }, { label: "Agreement", render: (e) => (e.contract_no ? <LinkCode href={`/ctr/detail/${e.contract_id}`}>{e.contract_no}</LinkCode> : "-") },
        { label: "Paid to", render: (e) => <span className="font-mono text-xs">{e.payee}</span> }, { label: "Amount", right: true, render: (e) => <Money value={e.amount} currency={e.currency} /> }, { label: "Status", render: (e) => <><Status value={e.status} />{(e.resolution || e.review_reason) && <span className="mt-1 block text-xs text-muted-foreground khmer-safe">{ts(e.resolution ?? e.review_reason)}</span>}</> },
        { label: "", render: (e) => e.status === "REVIEW" && can("payments", "process") && <Acts>
          <Act label="Post" tone="primary" onClick={() => open({ title: "Post transfer", text: "The money is real and belongs to an agreement. More than the payable amount becomes credit.", button: "Post", fields: [...(e.contract_id ? [] : [{ name: "contract_id", label: "Agreement", type: "pick" as const, find: findContracts }]), REASON], submit: (v) => post(`/gateway-events/${e.id}/reconcile`, { ...v, resolution: "POST" }), done })} />
          <Act label="Returned" onClick={() => open({ title: "Money was returned", text: "The bank sent the money back to the payer. Enter the bank's reference in the reason.", button: "Confirm", fields: [REASON], submit: (v) => post(`/gateway-events/${e.id}/reconcile`, { ...v, resolution: "RETURNED" }), done })} /></Acts> },
      ]} />
      {node}
    </div>
  );
}
