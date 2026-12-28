"use client";
import React, { use, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Circle } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, Day, type Dialog, type Field, Facts, LinkCode, Moment, Money, Name, Notice, REASON, type Row, Status, Table, useDialog, useLoad } from "@/components/kit";
import { Button, Card, cn, PageHeader, Section } from "@/components/ui";
import { apiFetch, openFile } from "@/lib/api";
import { post } from "@/lib/ims";

const PARTY: Record<string, string> = { CUSTOMER: "Name of the customer who signed", GUARANTOR: "Name of the guarantor who signed", MERCHANT: "Name of the merchant's signatory" };

export default function AgreementPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { tr, ts, can } = useAuth();
  const { data: c, error, reload } = useLoad(() => apiFetch<Row>(`/contracts/${id}`), [id]);
  const { data: allocations, reload: reloadAllocations } = useLoad(() => apiFetch<Row[]>(`/contracts/${id}/allocations`), [id]);
  const [problem, setProblem] = useState("");
  const { open, node } = useDialog();
  const ask = (d: Dialog) => open({ done: () => { reload(); reloadAllocations(); }, ...d });
  if (!c) return error ? <Notice tone="danger">{error}</Notice> : <p className="text-sm text-muted-foreground">{tr("Loading...")}</p>;
  const M = (v: string | null) => <Money value={v} currency={c.currency} />;
  const show = (path: string, method: "GET" | "POST" = "GET") => openFile(path, method).then(() => setProblem("")).catch((e: Error) => setProblem(e.message));
  const needsDeposit = Number(c.deposit) > 0;
  const depositPaid = c.deposit_case && ["HELD", "APPLIED"].includes(c.deposit_case.status);
  const steps = [
    { label: "Issued", on: true }, { label: "Signed", on: !!c.signed_at }, ...(needsDeposit ? [{ label: "Deposit paid", on: !!depositPaid }] : []), { label: "Unit checked", on: !!c.delivery }, { label: "Delivered", on: !!c.activated_at }, { label: "Paid in full", on: c.status === "SETTLED" },
  ];

  const sign = () => ask({
    title: "Record signatures", button: "Record signatures", text: "Print the agreement, read it together and sign it on paper. The signatures belong to exactly this document.",
    fields: [...(c.terms.parties as string[][]).map(([p]): Field => ({ name: p, label: PARTY[p], wide: true })), { name: "method", label: "How it was signed", type: "select", options: ["WET_INK", "THUMBPRINT"].map((v) => ({ value: v, label: ts(v) })) }, { name: "evidence_ref", label: "Where the paper is kept" }, { name: "read", label: "All parties read the printed document with this code at the bottom of each page", type: "check" }],
    initial: { CUSTOMER: c.customer_name_en, GUARANTOR: c.terms.guarantors[0]?.name_en ?? "" }, body: () => <Code>{c.digest.slice(0, 16)}</Code>,
    submit: (v) => { if (!v.read) throw new Error(tr("Confirm that everybody read the document")); return post(`/contracts/${id}/sign`, { digest: c.digest, signatures: (c.terms.parties as string[][]).map(([p]) => ({ party: p, signer_name: v[p], method: v.method, evidence_ref: v.evidence_ref })) }); },
  });

  return (
    <div className="space-y-5">
      <PageHeader title={c.contract_no} subtitle={`${c.customer_name_en}${c.customer_name_km ? ` / ${c.customer_name_km}` : ""}`} action={
        <>
          <Status value={c.days_past_due > 0 ? "OVERDUE" : c.status} />
          <Button variant="outline" onClick={() => show(`/contracts/${id}/pdf`)}>{tr("Open document")}</Button>
          {c.status === "ISSUED" && can("contracts", "process") && <Button disabled={c.blanks.length > 0} onClick={sign}>{tr("Record signatures")}</Button>}
          {c.status === "SIGNED" && !c.delivery && can("deliveries", "create") && <Button onClick={() => ask({ title: "Check the unit", text: "Read the serial number from the unit itself, not from this page.", button: "Confirm", fields: [{ name: "serial", label: "Serial number" }, { name: "condition", label: "Condition", type: "select", options: ["NEW", "OPENED", "USED"].map((v) => ({ value: v, label: ts(v) })) }, { name: "note", label: "Note", optional: true, wide: true }], submit: (v) => post("/deliveries", { ...v, contract_id: id }) })}>{tr("Check the unit")}</Button>}
          {c.status === "SIGNED" && c.delivery && can("deliveries", "process") && <Button disabled={needsDeposit && !depositPaid} onClick={() => ask({ title: "Deliver", text: "The unit leaves the stock and the repayment calendar starts.", button: "Deliver", fields: [{ name: "recipient_name", label: "Received by" }, { name: "acknowledgement_ref", label: "Where the signed handover paper is kept" }], initial: { recipient_name: c.customer_name_en }, submit: (v) => post(`/deliveries/${c.delivery.id}/confirm`, v) })}>{tr("Deliver")}</Button>}
          {["SIGNED", "ACTIVE"].includes(c.status) && can("payments", "create") && !(c.status === "SIGNED" && depositPaid) && <Link href={`/pay/desk?contract=${id}`} className="inline-flex h-9 items-center rounded-lg border border-primary bg-primary px-3.5 text-sm font-medium text-primary-foreground shadow-sm hover:bg-primary/90">{tr("Take payment")}</Link>}
          {["ISSUED", "SIGNED"].includes(c.status) && can("contracts", "cancel") && <Button variant="outline" onClick={() => ask({ title: "Cancel agreement", danger: true, button: "Cancel agreement", text: "The unit becomes available again. A paid deposit stays open until its settlement is approved.", fields: [REASON], submit: (v) => post(`/contracts/${id}/cancel`, v) })}>{tr("Cancel agreement")}</Button>}
        </>} />
      {problem && <Notice tone="danger">{problem}</Notice>}
      {!c.digest_ok && <Notice tone="danger">{tr("The stored document no longer matches its code. Do not sign or deliver; tell the administrator.")}</Notice>}
      {c.status === "ISSUED" && c.blanks.length > 0 && <Notice tone="warning"><b>{tr("Empty fields in the document")}:</b> {(c.blanks as string[]).map((b) => tr(b)).join(", ")}</Notice>}
      {c.status === "CANCELLED" && <Notice tone="warning">{tr("Cancelled")}: {c.cancel_reason}{c.deposit_case && <> · {tr("Deposit")}: {ts(c.deposit_case.status)}</>}</Notice>}

      {c.status !== "CANCELLED" && (
        <Card className="flex flex-wrap gap-x-6 gap-y-2 p-4">
          {steps.map((s) => <span key={s.label} className={cn("inline-flex items-center gap-1.5 text-sm khmer-safe", s.on ? "font-medium text-foreground" : "text-muted-foreground")}>{s.on ? <CheckCircle2 className="size-4 text-success" /> : <Circle className="size-4" />}{tr(s.label)}</span>)}
        </Card>
      )}

      {c.position && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[["Principal left", c.position.principal_remaining], ["Still to pay", c.position.scheduled_remaining], ["Overdue amount", c.overdue_amount], ["Unused credit", c.credit]].map(([label, value]) => (
            <Card key={label} className="p-4"><p className="text-xs text-muted-foreground khmer-safe">{tr(label)}</p><p className="mt-1 text-lg font-semibold">{M(value)}</p></Card>))}
        </div>
      )}

      <Section title="Terms">
        <Facts columns={4} items={[{ label: "Customer", value: can("customers") ? <LinkCode href={`/cus/detail/${c.customer_id}`}>{c.customer_no}</LinkCode> : c.customer_no }, { label: "Product", value: <Name row={c} field="product_name" /> }, { label: "Serial number", value: <Code>{c.serial}</Code> }, { label: "Net price", value: M(c.net_price) }, { label: "Deposit", value: M(c.deposit) },
          { label: "Financed amount", value: M(c.principal) }, { label: "Term charge", value: M(c.charge_total) }, { label: "Total payable", value: M(c.terms.total_payable) }, { label: "Plan", value: `${c.terms.plan.code} v${c.terms.plan.version}` }, { label: "Payments go first to", value: ts(c.allocation_order) }, { label: "Signed", value: <Moment value={c.signed_at} /> }, { label: "Delivered", value: <Moment value={c.activated_at} /> }]} />
      </Section>

      <Section title="Repayment calendar" flush description={c.schedule_version ? undefined : "Starts with the delivery"}>
        <Table rowKey={(r) => r.ordinal} rows={c.schedule_version ? c.dues : (c.terms.rows as Row[]).map((r) => ({ ...r, amount: r.payment, paid: null, remaining: null, status: "" }))} columns={[
          { label: "No.", render: (d) => d.ordinal }, { label: "Due date", render: (d) => <><Day value={d.effective_date} />{d.effective_date !== d.due_date && <span className="block text-xs text-muted-foreground khmer-safe">{tr("Moved from")} <Day value={d.due_date} /></span>}</> },
          { label: "Principal", right: true, render: (d) => M(d.principal) }, { label: "Term charge", right: true, render: (d) => M(d.charge) }, { label: "Payment", right: true, render: (d) => M(d.amount) }, { label: "Paid", right: true, render: (d) => M(d.paid) }, { label: "Left", right: true, render: (d) => M(d.remaining) }, { label: "Status", render: (d) => (d.status ? <Status value={d.status} /> : "-") },
        ]} />
      </Section>

      <Section title="Payments" flush>
        <Table rows={c.payments} columns={[
          { label: "Date", render: (p) => <Day value={p.business_date} /> }, { label: "Receipt", render: (p) => <Code>{p.receipt_no}</Code> }, { label: "For", render: (p) => ts(p.purpose) }, { label: "Method", render: (p) => ts(p.method) }, { label: "Amount", right: true, render: (p) => M(p.amount) }, { label: "Status", render: (p) => <Status value={p.status} /> },
          { label: "", render: (p) => <Acts>{can("payments", "export") && p.receipt_id && <Act label="Print" onClick={() => show(`/receipts/${p.receipt_id}/print`, "POST")} />}
            {can("adjustments", "create") && p.status === "POSTED" && <Act label="Reverse" onClick={() => ask({ title: "Ask for reversal", danger: true, button: "Send for approval", text: "Another person decides. The payment and its receipt stay in the history.", fields: [REASON], submit: (v) => post("/reversals", { ...v, payment_id: p.id }), done: () => setProblem("") })} />}</Acts> },
        ]} />
      </Section>
      {(allocations ?? []).length > 0 && <Section title="What each payment paid" flush>
        <Table rows={allocations ?? []} columns={[{ label: "Payment", render: (a) => <Code>{a.payment}</Code> }, { label: "Installment", render: (a) => a.row }, { label: "Part", render: (a) => ts(a.kind) }, { label: "Source", render: (a) => ts(a.source) }, { label: "Amount", right: true, render: (a) => M(a.amount) }]} />
      </Section>}
      <Section title="Signatures and delivery" flush>
        <Table rows={c.signatures} rowKey={(s) => s.party} columns={[{ label: "Party", render: (s) => ts(s.party) }, { label: "Name", render: (s) => s.name }, { label: "How it was signed", render: (s) => ts(s.method) }, { label: "Where the paper is kept", render: (s) => s.evidence_ref }, { label: "Time", render: (s) => <Moment value={s.date} /> }]} />
        {c.delivery && <div className="border-t border-border p-5"><Facts columns={4} items={[{ label: "Serial number", value: <Code>{c.delivery.serial}</Code> }, { label: "Condition", value: ts(c.delivery.condition) }, { label: "Received by", value: c.delivery.recipient_name ?? "-" }, { label: "Delivered", value: <Moment value={c.delivery.confirmed_at} /> }]} /></div>}
      </Section>
      {node}
    </div>
  );
}
