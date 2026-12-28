"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Code, Day, LinkCode, Money, Name, Notice, type Row, Status, Table, Tabs, useLoad } from "@/components/kit";
import { Button, Card, Input, Modal, PageHeader, Select } from "@/components/ui";
import { apiFetch, downloadFile } from "@/lib/api";
import { post } from "@/lib/ims";

export default function SettlementsPage() {
  const { tr, can } = useAuth();
  const [tab, setTab] = useState("quotes");
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");

  const [quoteModal, setQuoteModal] = useState(false);
  const [qForm, setQForm] = useState({ contract_id: "", rebate_amount: "0", valid_days: "3" });

  const [settleRow, setSettleRow] = useState<Row | null>(null);
  const [sForm, setSForm] = useState({ method: "CASH", amount: "" });

  const [relModal, setRelModal] = useState<Row | null>(null);
  const [rForm, setRForm] = useState({ document_type: "TITLE_DEED", document_ref: "" });

  const [ackRow, setAckRow] = useState<Row | null>(null);
  const [aForm, setAForm] = useState({ recipient_name: "", recipient_id_ref: "", acknowledgment_ref: "" });

  const { data: quotes } = useLoad(() => apiFetch<Row[]>("/payoff-quotes"), [turn]);
  const { data: closures } = useLoad(() => apiFetch<Row[]>("/closures"), [turn]);
  const { data: clearances } = useLoad(() => apiFetch<Row[]>("/clearances"), [turn]);
  const { data: releases } = useLoad(() => apiFetch<Row[]>("/releases"), [turn]);

  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setErr(""); setNote("");
    try { await fn(); setNote(tr(msg)); setTurn((n) => n + 1); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Early payoff & closure"
        subtitle="Payoff quotes bound to ledger watermark, verified closure, clearance certificates and document release"
        action={can("settlements", "create") && <Button onClick={() => setQuoteModal(true)}>{tr("New payoff quote")}</Button>}
      />
      {note && <Notice tone="success">{note}</Notice>}
      {err && <Notice tone="danger">{err}</Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "quotes", label: "Payoff quotes" },
        { id: "closures", label: "Closures" },
        { id: "clearances", label: "Clearance certificates" },
        { id: "releases", label: "Document releases" },
      ]} />

      {tab === "quotes" && (
        <Card className="p-4">
          <Table dense rows={quotes ?? []} columns={[
            { label: "Quote", render: (q) => <Code>{q.quote_no}</Code> },
            { label: "Agreement", render: (q) => <LinkCode href={`/ctr/detail/${q.contract_id}`}>{q.contract_no}</LinkCode> },
            { label: "As of", render: (q) => <Day value={q.as_of} /> },
            { label: "Principal", right: true, render: (q) => <Money value={q.outstanding_principal} currency={q.currency} /> },
            { label: "Rebate", right: true, render: (q) => <Money value={q.rebate_amount} currency={q.currency} /> },
            { label: "Total payable", right: true, render: (q) => <Money value={q.total_payable} currency={q.currency} className="font-semibold" /> },
            { label: "Status", render: (q) => <Status value={q.status} /> },
            { label: "Actions", render: (q) => q.is_valid && can("settlements", "process") ? (
              <Button size="sm" onClick={() => { setSettleRow(q); setSForm({ method: "CASH", amount: q.total_payable }); }}>{tr("Settle")}</Button>
            ) : null },
          ]} />
        </Card>
      )}

      {tab === "closures" && (
        <Card className="p-4">
          <Table dense rows={closures ?? []} columns={[
            { label: "Closure", render: (x) => <Code>{x.closure_no}</Code> },
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> },
            { label: "Customer", render: (x) => <Name row={x} field="customer_name" /> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => (
              <div className="flex gap-2">
                {x.status === "PENDING_REVIEW" && can("settlements", "approve") && (
                  <Button size="sm" onClick={() => run(() => post(`/closures/${x.id}/confirm`), "Agreement closed")}>{tr("Confirm closure")}</Button>
                )}
                {x.status === "CLOSED" && can("settlements", "process") && (
                  <>
                    <Button size="sm" variant="outline" onClick={() => run(() => post(`/clearances?closure_id=${x.id}`, {}), "Clearance certificate issued")}>{tr("Issue clearance")}</Button>
                    <Button size="sm" variant="outline" onClick={() => setRelModal(x)}>{tr("Release document")}</Button>
                  </>
                )}
              </div>
            ) },
          ]} />
        </Card>
      )}

      {tab === "clearances" && (
        <Card className="p-4">
          <Table dense rows={clearances ?? []} columns={[
            { label: "Certificate", render: (x) => <Code>{x.certificate_no}</Code> },
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.agreement_no}</LinkCode> },
            { label: "Paid date", render: (x) => <Day value={x.paid_date} /> },
            { label: "Verified balance", right: true, render: (x) => <Money value={x.verified_balance} currency={x.currency} /> },
            { label: "PDF", render: (x) => (
              <Button size="sm" variant="outline" onClick={() => downloadFile(`/clearances/${x.id}/pdf`, `${x.certificate_no}.pdf`)}>{tr("Download PDF")}</Button>
            ) },
          ]} />
        </Card>
      )}

      {tab === "releases" && (
        <Card className="p-4">
          <Table dense rows={releases ?? []} columns={[
            { label: "Release", render: (x) => <Code>{x.release_no}</Code> },
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> },
            { label: "Document type", render: (x) => <Status value={x.document_type} /> },
            { label: "Recipient", render: (x) => x.recipient_name || "-" },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => x.status === "PENDING" && can("settlements", "process") ? (
              <Button size="sm" onClick={() => setAckRow(x)}>{tr("Record acknowledgment")}</Button>
            ) : null },
          ]} />
        </Card>
      )}

      <Modal open={quoteModal} onClose={() => setQuoteModal(false)} title="New payoff quote">
        <div className="space-y-3">
          <Input placeholder="Contract ID (UUID)" value={qForm.contract_id} onChange={(e) => setQForm({ ...qForm, contract_id: e.target.value })} />
          <Input placeholder="Rebate amount" value={qForm.rebate_amount} onChange={(e) => setQForm({ ...qForm, rebate_amount: e.target.value })} />
          <Input type="number" placeholder="Valid days" value={qForm.valid_days} onChange={(e) => setQForm({ ...qForm, valid_days: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/payoff-quotes", { contract_id: qForm.contract_id, rebate_amount: qForm.rebate_amount, valid_days: Number(qForm.valid_days) }); setQuoteModal(false); }, "Payoff quote created")}>{tr("Create quote")}</Button>
        </div>
      </Modal>

      <Modal open={!!settleRow} onClose={() => setSettleRow(null)} title="Settle early payoff">
        <div className="space-y-3">
          <Select value={sForm.method} onChange={(e) => setSForm({ ...sForm, method: e.target.value })}>
            <option value="CASH">Cash</option><option value="KHQR">KHQR</option><option value="MANUAL">Manual</option>
          </Select>
          <Input placeholder="Exact payoff amount" value={sForm.amount} onChange={(e) => setSForm({ ...sForm, amount: e.target.value })} />
          <Button onClick={() => run(async () => { await post(`/payoff-quotes/${settleRow?.id}/settle`, sForm); setSettleRow(null); }, "Early payoff settled")}>{tr("Confirm settlement")}</Button>
        </div>
      </Modal>

      <Modal open={!!relModal} onClose={() => setRelModal(null)} title="Create document release">
        <div className="space-y-3">
          <Select value={rForm.document_type} onChange={(e) => setRForm({ ...rForm, document_type: e.target.value })}>
            <option value="TITLE_DEED">Title deed</option><option value="WARRANTY">Warranty</option><option value="REGISTRATION_CARD">Registration card</option><option value="OTHER">Other</option>
          </Select>
          <Input placeholder="Document reference" value={rForm.document_ref} onChange={(e) => setRForm({ ...rForm, document_ref: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/releases", { closure_id: relModal?.id, ...rForm }); setRelModal(null); }, "Document release created")}>{tr("Save")}</Button>
        </div>
      </Modal>

      <Modal open={!!ackRow} onClose={() => setAckRow(null)} title="Record recipient acknowledgment">
        <div className="space-y-3">
          <Input placeholder="Recipient full name" value={aForm.recipient_name} onChange={(e) => setAForm({ ...aForm, recipient_name: e.target.value })} />
          <Input placeholder="Recipient ID reference" value={aForm.recipient_id_ref} onChange={(e) => setAForm({ ...aForm, recipient_id_ref: e.target.value })} />
          <Input placeholder="Signed receipt reference" value={aForm.acknowledgment_ref} onChange={(e) => setAForm({ ...aForm, acknowledgment_ref: e.target.value })} />
          <Button onClick={() => run(async () => { await post(`/releases/${ackRow?.id}/acknowledge`, aForm); setAckRow(null); }, "Document release acknowledged")}>{tr("Confirm release")}</Button>
        </div>
      </Modal>
    </div>
  );
}
