"use client";
import React, { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, DataList, Day, LinkCode, Money, Name, Notice, REASON, Status, useDialog, useStatusFilter } from "@/components/kit";
import { Button, PageHeader } from "@/components/ui";
import { openFile } from "@/lib/api";
import { findContracts, newKey, post } from "@/lib/ims";

function Payments() {
  const { tr, ts, can } = useAuth();
  const params = useSearchParams();
  const [turn, setTurn] = useState(0);
  const [problem, setProblem] = useState("");
  const { open, node } = useDialog();
  const done = () => setTurn((n) => n + 1);
  const states = useStatusFilter("All statuses", ["POSTED", "REVERSED"]);
  const methods = useStatusFilter("All methods", ["CASH", "KHQR", "MANUAL"], "method");
  const manual = () => {
    const key = newKey();
    open({ title: "Paper receipt", text: "For money that was taken on paper while the system was down. The cash must already be in the safe.", button: "Post", done,
      fields: [{ name: "contract_id", label: "Agreement", type: "pick", find: findContracts }, { name: "paper_no", label: "Paper number" }, { name: "amount", label: "Amount", type: "money" }, { name: "received_at", label: "Received at", type: "datetime" }, { name: "received_by", label: "Received by" }],
      submit: (v) => post("/manual-receipts", { ...v, received_at: new Date(v.received_at).toISOString() }, { "Idempotency-Key": key }) });
  };
  return (
    <div className="space-y-5">
      <PageHeader title="Payments & receipts" subtitle="Every confirmed payment with its numbered receipt" action={can("payments", "process") && <Button onClick={manual}>{tr("Paper receipt")}</Button>} />
      {problem && <Notice tone="danger">{problem}</Notice>}
      <DataList path="/payments" turn={turn} search="Search receipt, agreement, customer or bank reference..." filters={[methods, states]} initial={{ q: params.get("q") ?? "" }} columns={[
        { label: "Date", render: (p) => <Day value={p.business_date} /> }, { label: "Receipt", render: (p) => <><Code>{p.receipt_no}</Code><span className="block"><LinkCode href={`/ctr/detail/${p.contract_id}`}>{p.contract_no}</LinkCode></span></> }, { label: "Customer", render: (p) => <Name row={p} field="customer_name" /> },
        { label: "For", render: (p) => <span className="whitespace-nowrap khmer-safe">{ts(p.purpose)}<span className="block text-xs text-muted-foreground">{ts(p.method)}</span></span> }, { label: "Amount", right: true, render: (p) => <Money value={p.amount} currency={p.currency} /> }, { label: "Status", render: (p) => <Status value={p.status} /> },
        { label: "", render: (p) => <Acts>
          {can("payments", "export") && p.receipt_id && <Act label={p.print_count ? "Print copy" : "Print"} onClick={() => openFile(`/receipts/${p.receipt_id}/print`, "POST").then(() => { setProblem(""); done(); }).catch((e: Error) => setProblem(e.message))} />}
          {can("adjustments", "create") && p.status === "POSTED" && <Act label="Reverse" onClick={() => open({ title: "Ask for reversal", danger: true, button: "Send for approval", text: "Another person decides. The payment and its receipt stay in the history.", fields: [REASON], submit: (v) => post("/reversals", { ...v, payment_id: p.id }), done })} />}</Acts> },
      ]} />
      {node}
    </div>
  );
}

export default function PaymentsPage() {
  return <Suspense fallback={null}><Payments /></Suspense>;
}
