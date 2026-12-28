"use client";
import React, { use, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Day, type Dialog, Facts, LinkCode, Moment, Money, Notice, REASON, type Row, Status, Table, useDialog, useLoad } from "@/components/kit";
import { Button, PageHeader, Section } from "@/components/ui";
import { apiFetch, openFile } from "@/lib/api";
import { useCustomerFields } from "@/lib/customer-fields";
import { patch, post } from "@/lib/ims";

const KINDS = ["NATIONAL_ID", "PASSPORT", "FAMILY_BOOK", "INCOME", "ADDRESS", "OTHER"];

export default function CustomerPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { tr, ts, can } = useAuth();
  const { data: c, error, reload } = useLoad(() => apiFetch<Row>(`/customers/${id}`), [id]);
  const { data: history, reload: reloadHistory } = useLoad(() => apiFetch<Row>(`/customers/${id}/history`), [id]);
  const [problem, setProblem] = useState("");
  const [shown, setShown] = useState("");
  const { open, node } = useDialog();
  const fields = useCustomerFields();
  const ask = (d: Dialog) => open({ done: () => { reload(); reloadHistory(); }, ...d });
  if (!c) return error ? <Notice tone="danger">{error}</Notice> : <p className="text-sm text-muted-foreground">{tr("Loading...")}</p>;
  const show = (path: string) => openFile(path).then(() => setProblem("")).catch((e: Error) => setProblem(e.message));

  return (
    <div className="space-y-5">
      <PageHeader title={c.name_en} subtitle={`${c.customer_no}${c.name_km ? ` · ${c.name_km}` : ""}`} action={
        <>
          <Status value={c.status} />
          {can("customers", "update") && c.status !== "DUPLICATE" && <Button variant="outline" onClick={() => ask({
            title: "Edit customer", text: "Changing the name, birth date or identity needs a new check and stops pending approvals. Signed agreements stay as they are.",
            fields: fields.map((f) => (f.name === "id_number" ? { ...f, hint: "Leave empty to keep it" } : f)), initial: { ...c, id_number: "" },
            submit: (v) => { if (!v.id_number) delete v.id_number; return patch(`/customers/${id}`, { ...v, row_version: c.row_version }); } })}>{tr("Edit")}</Button>}
          {can("customers", "approve") && c.status === "UNVERIFIED" && <Button disabled={c.tasks.length > 0} onClick={() => ask({ title: "Confirm identity", text: "You compared the document with the details on this page.", button: "Confirm identity", submit: () => post(`/customers/${id}/verify`) })}>{tr("Confirm identity")}</Button>}
        </>} />
      {problem && <Notice tone="danger">{problem}</Notice>}
      {c.tasks.length > 0 && <Notice tone="warning"><b>{tr("Still missing")}:</b> {(c.tasks as Row[]).map((t) => tr(t.message)).join(" · ")}</Notice>}

      <Section title="Details">
        <Facts columns={4} items={[
          { label: "Date of birth", value: <Day value={c.date_of_birth} /> }, { label: "Identity document", value: c.id_type ? ts(c.id_type) : "-" },
          { label: "Identity number", value: <span className="flex flex-wrap items-center gap-2"><span className="font-mono">{shown || c.id_number || "-"}</span>
            {can("customers", "process") && c.id_number && !shown && <button type="button" className="cursor-pointer text-xs font-medium text-primary underline" onClick={() => open({
              title: "Show the full number", text: "Your name, the time and the purpose are recorded.", button: "Show", fields: [{ ...REASON, label: "Purpose" }], submit: (v) => post(`/customers/${id}/reveal`, v),
              done: (r) => { setShown((r as Row).id_number); setTimeout(() => setShown(""), 30_000); } })}>{tr("Show")}</button>}</span> },
          { label: "Checked", value: <Moment value={c.verified_at} /> }, { label: "Address", value: c.address }, { label: "Emergency contact", value: c.emergency_name ? `${c.emergency_name} · ${c.emergency_phone ?? ""}` : "-" },
        ]} />
      </Section>

      <div className="grid gap-5 xl:grid-cols-2">
        <Section title="Phone numbers" flush actions={can("customers", "update") && <Act label="Add number" onClick={() => ask({ title: "Add number", text: "The new number must be checked before it gets any message.", fields: [{ name: "value", label: "Phone" }, { name: "make_primary", label: "Use as main number", type: "check" }], initial: { make_primary: true }, submit: (v) => post(`/customers/${id}/contacts`, v) })} />}>
          <Table rows={c.contacts} columns={[
            { label: "Number", render: (k) => <span className="whitespace-nowrap font-medium">{k.value}{k.is_primary && <span className="ml-2 text-xs text-muted-foreground">{tr("Main number")}</span>}</span> },
            { label: "Status", render: (k) => <Status value={k.verified_at ? "VERIFIED" : "UNVERIFIED"} /> }, { label: "Agreed to messages", render: (k) => (k.consent ? tr("Yes") : tr("No")) },
            { label: "", render: (k) => can("customers", "update") && <Acts><Act label="Check" onClick={() => ask({
              title: "Check number", fields: [{ name: "method", label: "How it was checked", type: "select", options: ["CALL_BACK", "IN_PERSON", "CODE"].map((v) => ({ value: v, label: ts(v) })) }, { name: "purpose", label: "Purpose of messages" }, { name: "consent", label: "The customer agrees to messages", type: "check" }],
              initial: { purpose: k.purpose ?? tr("Payment reminders"), consent: k.consent }, submit: (v) => post(`/contacts/${k.id}/confirm`, v) })} /></Acts> },
          ]} />
        </Section>
        <Section title="Documents" flush actions={can("customers", "update") && <Act label="Add document" onClick={() => ask({
          title: "Add document", text: "JPEG, PNG or PDF up to 10 MB. Another person checks it.", fields: [{ name: "kind", label: "Type", type: "select", options: KINDS.map((v) => ({ value: v, label: ts(v) })) }, { name: "source_date", label: "Date on the document", type: "date", optional: true }, { name: "file", label: "File", type: "file", wide: true }],
          submit: (v) => { const f = new FormData(); f.set("kind", v.kind); f.set("file", v.file); if (v.source_date) f.set("source_date", v.source_date); return apiFetch(`/customers/${id}/documents`, { method: "POST", body: f }); } })} />}>
          <Table rows={c.documents} columns={[
            { label: "Type", render: (d) => <span className="whitespace-nowrap khmer-safe">{ts(d.kind)}</span> }, { label: "Added", render: (d) => <Moment value={d.created_at} /> }, { label: "Status", render: (d) => <><Status value={d.status} />{d.status === "REJECTED" && <span className="mt-1 block text-xs text-muted-foreground">{d.review_note}</span>}</> },
            { label: "", render: (d) => <Acts>
              {can("customers", "process") && <Act label="Open" onClick={() => show(`/documents/${d.id}/file`)} />}
              {can("customers", "approve") && d.status === "QUARANTINED" && <><Act label="Accept" tone="primary" onClick={() => ask({ title: "Accept document", button: "Accept", fields: [REASON], submit: (v) => post(`/documents/${d.id}/review?accept=true`, v) })} />
                <Act label="Reject" onClick={() => ask({ title: "Reject document", button: "Reject", danger: true, fields: [REASON], submit: (v) => post(`/documents/${d.id}/review?accept=false`, v) })} /></>}
            </Acts> },
          ]} />
        </Section>
      </div>

      <Section title="Agreements" flush>
        <Table loading={!history} rows={history?.contracts ?? []} columns={[
          { label: "Agreement", render: (k) => (can("contracts") ? <LinkCode href={`/ctr/detail/${k.id}`}>{k.contract_no}</LinkCode> : k.contract_no) }, { label: "Status", render: (k) => <Status value={k.days_past_due > 0 ? "OVERDUE" : k.status} /> },
          { label: "Financed amount", right: true, render: (k) => <Money value={k.principal} currency={k.currency} /> }, { label: "Still to pay", right: true, render: (k) => <Money value={k.total_outstanding} currency={k.currency} /> },
        ]} />
      </Section>
      {(history?.payments ?? []).length > 0 && <Section title="Payments" flush>
        <Table rows={history?.payments} columns={[
          { label: "Date", render: (p) => <Day value={p.business_date} /> }, { label: "Payment", render: (p) => <span className="font-mono text-xs">{p.reference}</span> }, { label: "Method", render: (p) => ts(p.method) }, { label: "Status", render: (p) => <Status value={p.status} /> },
          { label: "Amount", right: true, render: (p) => <Money value={p.amount} currency={p.currency} /> },
        ]} />
      </Section>}
      {(history?.revisions ?? []).length > 0 && <Section title="Earlier versions" flush>
        <Table rows={history?.revisions} rowKey={(r) => r.version} columns={[{ label: "Version", render: (r) => r.version }, { label: "Changed", render: (r) => (r.changed_fields as string[]).map((f) => tr(FIELD_NAMES[f] ?? f)).join(", ") }, { label: "Time", render: (r) => <Moment value={r.created_at} /> }]} />
      </Section>}
      {node}
    </div>
  );
}

const FIELD_NAMES: Record<string, string> = { name_en: "Name in Latin letters", name_km: "Name in Khmer", date_of_birth: "Date of birth", id_type: "Identity document", id_number: "Identity number", address: "Address", emergency_name: "Emergency contact", emergency_phone: "Emergency phone" };
