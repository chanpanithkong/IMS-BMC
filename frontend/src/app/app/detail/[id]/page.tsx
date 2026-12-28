"use client";
import React, { use } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { Act, Day, type Dialog, Facts, LinkCode, Moment, Money, Name, Notice, type Row, Status, Table, useDialog, useLoad } from "@/components/kit";
import { Button, PageHeader, Section } from "@/components/ui";
import { apiFetch, apiFetchPage } from "@/lib/api";
import { findCustomers, patch, post } from "@/lib/ims";

export default function ApplicationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { tr, ts, can } = useAuth();
  const router = useRouter();
  const { data: a, error, reload } = useLoad(() => apiFetch<Row>(`/applications/${id}`), [id]);
  const { open, node } = useDialog();
  const ask = (d: Dialog) => open({ done: reload, ...d });
  if (!a) return error ? <Notice tone="danger">{error}</Notice> : <p className="text-sm text-muted-foreground">{tr("Loading...")}</p>;
  const c = a.currency;
  const editable = ["DRAFT", "CHANGES_REQUESTED"].includes(a.status) && can("applications", "update");
  const M = (v: string | null) => <Money value={v} currency={c} />;
  const decide = (outcome: string, title: string, danger = false) => ask({
    title, danger, button: title, text: a.status === "REJECTED" ? "This is an appeal. The first decision stays in the history." : undefined,
    fields: [{ name: "reason", label: "Internal reason", type: "area", hint: "The customer never sees this" }, { name: "customer_note", label: "Note for the customer", type: "area", optional: outcome !== "CHANGES_REQUESTED" }],
    submit: (v) => post(`/applications/${id}/decide`, { ...v, outcome, row_version: a.row_version }) });

  return (
    <div className="space-y-5">
      <PageHeader title={a.application_no} subtitle={`${a.customer_name_en}${a.customer_name_km ? ` / ${a.customer_name_km}` : ""}`} action={
        <>
          <Status value={a.status} />
          {editable && <Button disabled={a.missing.length > 0} onClick={() => ask({ title: "Submit application", text: "A reviewer decides next. The unit stays reserved for a short time.", button: "Submit", submit: () => post(`/applications/${id}/submit`) })}>{tr("Submit")}</Button>}
          {["SUBMITTED", "REJECTED"].includes(a.status) && can("applications", "approve") && <>
            {a.status === "SUBMITTED" && <Button variant="outline" onClick={() => decide("CHANGES_REQUESTED", "Ask for changes")}>{tr("Ask for changes")}</Button>}
            <Button variant="outline" onClick={() => decide("REJECTED", a.status === "REJECTED" ? "Turn down appeal" : "Reject", true)}>{tr(a.status === "REJECTED" ? "Turn down appeal" : "Reject")}</Button>
            <Button onClick={() => decide("APPROVED", "Approve")}>{tr("Approve")}</Button></>}
          {a.status === "APPROVED" && can("contracts", "create") && <Button onClick={() => ask({ title: "Issue agreement", text: "The agreement gets its final number, and the unit is reserved for it.", button: "Issue agreement", submit: () => post("/contracts", { application_id: id }), done: (k) => router.push(`/ctr/detail/${(k as Row).id}`) })}>{tr("Issue agreement")}</Button>}
          {["DRAFT", "CHANGES_REQUESTED", "SUBMITTED", "APPROVED"].includes(a.status) && can("applications", "cancel") && <Button variant="outline" onClick={() => ask({ title: "Withdraw application", danger: true, button: "Withdraw", text: "The unit becomes available again.", submit: () => post(`/applications/${id}/withdraw`) })}>{tr("Withdraw")}</Button>}
        </>} />
      {a.invalid_reason && <Notice tone="warning">{tr(a.invalid_reason)}</Notice>}
      {a.missing.length > 0 && <Notice tone="warning"><b>{tr("Still missing")}:</b><ul className="mt-1 list-disc pl-5">{(a.missing as Row[]).map((t) => <li key={t.code}>{t.code.startsWith("DOCUMENT_") ? `${tr("Accepted document missing")}: ${ts(t.code.slice(9))}` : tr(t.message)}</li>)}</ul></Notice>}
      {a.status === "SUBMITTED" && a.review_tasks.length > 0 && <Notice>{tr("Not filled in; ask or decide without it")}: {(a.review_tasks as Row[]).map((t) => tr(t.message)).join(", ")}</Notice>}
      {a.approval_expires_at && a.status === "APPROVED" && <Notice tone="success">{tr("Approved. Valid until")} <Moment value={a.approval_expires_at} /></Notice>}

      <div className="grid gap-5 xl:grid-cols-2">
        <Section title="Can the customer afford it?" actions={editable && <Act label="Fill in" onClick={() => ask({
          title: "Income and commitments", fields: [{ name: "income", label: "Income per period", type: "money", optional: true }, { name: "income_date", label: "Date of the source", type: "date", optional: true }, { name: "income_source", label: "Source of the income", optional: true, wide: true },
            { name: "commitments", label: "Other commitments", type: "money", optional: true }, { name: "commitments_date", label: "Date of the commitments", type: "date", optional: true }],
          initial: a.worksheet, submit: (v) => patch(`/applications/${id}`, { ...v, row_version: a.row_version }) })} />}>
          <Facts columns={2} items={[{ label: "Declared income", value: <>{M(a.worksheet.income)}<span className="block text-xs font-normal text-muted-foreground">{a.worksheet.income_source} <Day value={a.worksheet.income_date} /></span></> },
            { label: "Existing commitments", value: <>{M(a.worksheet.commitments)}<span className="block text-xs font-normal text-muted-foreground"><Day value={a.worksheet.commitments_date} /></span></> }, { label: "This installment", value: M(a.worksheet.installment) }, { label: "Left before other expenses", value: M(a.worksheet.left_before_other_expenses) }]} />
        </Section>
        <Section title="Total exposure">
          <Facts columns={2} items={[{ label: "Open principal now", value: M(a.exposure.open_principal) }, { label: "Approved, not delivered yet", value: M(a.exposure.pending) }, { label: "This request", value: M(a.exposure.proposed) }, { label: "Together", value: M(a.exposure.total) },
            ...(can("applications", "approve") ? [{ label: "Your limit", value: M(a.my_limit) }] : [])]} />
        </Section>
      </div>

      <Section title="Quote" actions={a.status !== "CONTRACTED" && can("applications", "update") && <Act label="Use another quote" onClick={() => ask({
        title: "Use another quote", text: "An approval that was already given ends, because it belongs to the old quote.", fields: [{ name: "quote_id", label: "Open quote of this customer", type: "pick", find: async (q) => (await apiFetchPage<Row>(`/quotes?status=OPEN&page_size=20&q=${encodeURIComponent(q || a.customer_no)}`)).data.filter((x) => x.customer_id === a.customer_id && x.asset_id).map((x) => ({ value: x.id, label: `${x.quote_no}  ${x.product_name_en}  ${x.total_payable} ${x.currency}` })) }],
        submit: (v) => patch(`/applications/${id}`, { ...v, row_version: a.row_version }) })} />}>
        <Facts columns={4} items={[{ label: "Quote", value: <LinkCode href={`/pln/quotes?q=${a.quote.quote_no}`}>{a.quote.quote_no}</LinkCode> }, { label: "Product", value: <Name row={a.quote} field="product_name" /> }, { label: "Serial number", value: a.quote.serial }, { label: "Net price", value: M(a.quote.net_price) }, { label: "Deposit", value: M(a.quote.deposit) }, { label: "Financed amount", value: M(a.quote.principal) },
          { label: "Term charge", value: M(a.quote.charge_total) }, { label: "Total payable", value: M(a.quote.total_payable) }, { label: "Installments", value: `${a.quote.term_count} · ${ts(a.quote.frequency)}` }, { label: "First due date", value: <Day value={a.quote.first_due_date} /> }, { label: "Valid until", value: <Moment value={a.quote.expires_at} /> }, { label: "Customer", value: <LinkCode href={`/cus/detail/${a.customer_id}`}>{a.customer_no}</LinkCode> }]} />
      </Section>

      <Section title="Guarantors" flush actions={editable && <Act label="Add guarantor" onClick={() => ask({ title: "Add guarantor", fields: [{ name: "person_id", label: "Verified person", type: "pick", find: (q) => findCustomers(q, "&status=VERIFIED") }, { name: "scope", label: "What the guarantor agrees to", type: "area" }], submit: (v) => post("/guarantors", { ...v, application_id: id }) })} />}>
        <Table rows={a.guarantors} columns={[{ label: "Name", render: (g) => <Name row={g} /> }, { label: "Number", render: (g) => g.customer_no }, { label: "Scope", render: (g) => g.scope }]} />
      </Section>
      <Section title="Decisions" flush>
        <Table rows={a.decisions} columns={[{ label: "Time", render: (d) => <Moment value={d.created_at} /> }, { label: "Decision", render: (d) => <span className="whitespace-nowrap"><Status value={d.outcome} />{d.appeal_of_id && <span className="ml-1.5 text-xs text-muted-foreground">{tr("Appeal")}</span>}</span> }, { label: "Financed amount", right: true, render: (d) => M(d.principal) },
          { label: "Internal reason", render: (d) => d.reason }, { label: "Note for the customer", render: (d) => d.customer_note ?? "-" }]} />
      </Section>
      {node}
    </div>
  );
}
