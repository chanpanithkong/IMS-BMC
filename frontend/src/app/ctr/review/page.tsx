"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, DataList, LinkCode, Money, Name, REASON, Status, useDialog } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { post } from "@/lib/ims";

export default function DepositCasesPage() {
  const { tr, ts, can } = useAuth();
  const [turn, setTurn] = useState(0);
  const { open, node } = useDialog();
  const done = () => setTurn((n) => n + 1);
  return (
    <div className="space-y-5">
      <PageHeader title="Deposit cases" subtitle="Deposits of cancelled agreements that wait for a documented settlement" />
      <DataList path="/deposits?status=RESOLUTION" turn={turn} columns={[
        { label: "Agreement", render: (d) => <LinkCode href={`/ctr/detail/${d.contract_id}`}>{d.contract_no}</LinkCode> }, { label: "Customer", render: (d) => <Name row={d} field="customer_name" /> }, { label: "Deposit", right: true, render: (d) => <Money value={d.amount} currency={d.currency} /> },
        { label: "Why cancelled", render: (d) => d.cancel_reason }, { label: "Settlement", render: (d) => (d.disposition ? <>{ts(d.disposition)}<span className="block text-xs text-muted-foreground">{d.reason}</span></> : "-") }, { label: "Status", render: (d) => <Status value={d.status} /> },
        { label: "", render: (d) => <Acts>
          {["RESOLUTION", "PROPOSED"].includes(d.status) && can("adjustments", "create") && <Act label="Propose" onClick={() => open({ title: "Propose settlement", button: "Send for approval", fields: [{ name: "disposition", label: "Settlement", type: "select", options: ["REFUND", "RETAIN"].map((v) => ({ value: v, label: ts(v) })) }, REASON], submit: (v) => post(`/deposits/${d.id}/propose`, v), done })} />}
          {d.status === "PROPOSED" && can("adjustments", "approve") && <Act label="Approve" tone="primary" onClick={() => open({ title: "Approve settlement", text: "A refund is paid out afterwards under Credits & refunds.", button: "Approve", submit: () => post(`/deposits/${d.id}/approve`), done })} />}
          {d.status === "REFUND_APPROVED" && <LinkCode href="/alc/list?tab=refunds">{tr("Pay refund")}</LinkCode>}</Acts> },
      ]} />
      {node}
    </div>
  );
}
