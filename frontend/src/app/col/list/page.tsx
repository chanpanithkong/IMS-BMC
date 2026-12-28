"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Code, Day, LinkCode, Money, Name, Notice, type Row, Status, Table, Tabs, useLoad } from "@/components/kit";
import { Button, Card, Input, Modal, PageHeader, Select } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { post, todayPlus } from "@/lib/ims";

export default function CollectionsPage() {
  const { tr, can } = useAuth();
  const [tab, setTab] = useState("cases");
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");

  const [caseModal, setCaseModal] = useState(false);
  const [caseForm, setCaseForm] = useState({ contract_id: "", priority: "NORMAL", next_action_note: "" });

  const [promiseRow, setPromiseRow] = useState<Row | null>(null);
  const [pForm, setPForm] = useState({ promised_amount: "", promised_on: todayPlus(3), note: "" });

  const [disputeModal, setDisputeModal] = useState(false);
  const [dForm, setDForm] = useState({ contract_id: "", disputed_amount: "", reason: "" });

  const [hardshipModal, setHardshipModal] = useState(false);
  const [hForm, setHForm] = useState({ contract_id: "", reason: "", requested_accommodation: "" });

  const { data: cases } = useLoad(() => apiFetch<Row[]>("/cases"), [turn]);
  const { data: promises } = useLoad(() => apiFetch<Row[]>("/promises"), [turn]);
  const { data: disputes } = useLoad(() => apiFetch<Row[]>("/disputes"), [turn]);
  const { data: hardships } = useLoad(() => apiFetch<Row[]>("/hardship-requests"), [turn]);
  const { data: messages } = useLoad(() => apiFetch<Row[]>("/messages"), [turn]);

  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setErr(""); setNote("");
    try { await fn(); setNote(tr(msg)); setTurn((n) => n + 1); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Collections & outreach"
        subtitle="Branch-scoped work queue, payment promises, disputes, hardship requests and privacy-safe reminders"
        action={can("collections", "create") && (
          <div className="flex gap-2">
            <Button onClick={() => setCaseModal(true)}>{tr("Open case")}</Button>
            <Button variant="outline" onClick={() => setDisputeModal(true)}>{tr("Log dispute")}</Button>
            <Button variant="outline" onClick={() => setHardshipModal(true)}>{tr("Hardship request")}</Button>
          </div>
        )}
      />
      {note && <Notice tone="success">{note}</Notice>}
      {err && <Notice tone="danger">{err}</Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "cases", label: "Work queue" },
        { id: "promises", label: "Promises" },
        { id: "disputes", label: "Disputes" },
        { id: "hardships", label: "Hardship requests" },
        { id: "messages", label: "Reminders" },
      ]} />

      {tab === "cases" && (
        <Card className="p-4">
          <Table dense rows={cases ?? []} columns={[
            { label: "Case", render: (x) => <Code>{x.case_no}</Code> },
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> },
            { label: "Customer", render: (x) => <Name row={x} field="customer_name" /> },
            { label: "Priority", render: (x) => <Status value={x.priority} /> },
            { label: "Next action", render: (x) => <Day value={x.next_action_date} /> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => x.status !== "CLOSED" ? (
              <div className="flex gap-2">
                {can("collections", "create") && <Button size="sm" variant="outline" onClick={() => setPromiseRow(x)}>{tr("Promise")}</Button>}
                {can("collections", "process") && <Button size="sm" variant="outline" onClick={() => run(() => post(`/cases/${x.id}/close`, { reason: "Resolved" }), "Case closed")}>{tr("Close")}</Button>}
              </div>
            ) : null },
          ]} />
        </Card>
      )}

      {tab === "promises" && (
        <Card className="p-4">
          <Table dense rows={promises ?? []} columns={[
            { label: "Promise", render: (x) => <Code>{x.promise_no}</Code> },
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> },
            { label: "Promised date", render: (x) => <Day value={x.promised_on} /> },
            { label: "Promised amount", right: true, render: (x) => <Money value={x.promised_amount} currency={x.currency} /> },
            { label: "Collected", right: true, render: (x) => <Money value={x.actual_collected} currency={x.currency} /> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => x.status === "OPEN" && can("collections", "process") ? (
              <div className="flex gap-2">
                <Button size="sm" onClick={() => run(() => post(`/promises/${x.id}/complete`, { outcome: "KEPT" }), "Promise marked kept")}>{tr("Kept")}</Button>
                <Button size="sm" variant="outline" onClick={() => run(() => post(`/promises/${x.id}/complete`, { outcome: "BROKEN" }), "Promise marked broken")}>{tr("Broken")}</Button>
              </div>
            ) : null },
          ]} />
        </Card>
      )}

      {tab === "disputes" && (
        <Card className="p-4">
          <Table dense rows={disputes ?? []} columns={[
            { label: "Dispute", render: (x) => <Code>{x.dispute_no}</Code> },
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> },
            { label: "Disputed amount", right: true, render: (x) => <Money value={x.disputed_amount} currency={x.currency} /> },
            { label: "Reason", render: (x) => x.reason },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => x.status === "OPEN" && can("collections", "approve") ? (
              <div className="flex gap-2">
                <Button size="sm" onClick={() => run(() => post(`/disputes/${x.id}/resolve`, { resolution: "RESOLVED_UPHELD", reason: "Upheld after review" }), "Dispute upheld")}>{tr("Uphold")}</Button>
                <Button size="sm" variant="outline" onClick={() => run(() => post(`/disputes/${x.id}/resolve`, { resolution: "RESOLVED_REJECTED", reason: "Rejected after review" }), "Dispute rejected")}>{tr("Reject")}</Button>
              </div>
            ) : null },
          ]} />
        </Card>
      )}

      {tab === "hardships" && (
        <Card className="p-4">
          <Table dense rows={hardships ?? []} columns={[
            { label: "Request", render: (x) => <Code>{x.request_no}</Code> },
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> },
            { label: "Accommodation", render: (x) => x.requested_accommodation },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => x.status === "SUBMITTED" && can("collections", "approve") ? (
              <div className="flex gap-2">
                <Button size="sm" onClick={() => run(() => post(`/hardship-requests/${x.id}/decide?accept=true`, { reason: "Approved for reschedule" }), "Hardship approved")}>{tr("Approve")}</Button>
                <Button size="sm" variant="outline" onClick={() => run(() => post(`/hardship-requests/${x.id}/decide?accept=false`, { reason: "Declined" }), "Hardship declined")}>{tr("Decline")}</Button>
              </div>
            ) : null },
          ]} />
        </Card>
      )}

      {tab === "messages" && (
        <Card className="space-y-3 p-4">
          {can("collections", "process") && (
            <div className="flex gap-2">
              <Button size="sm" onClick={() => run(() => post("/messages/schedule", { channel: "SMS" }), "Reminders scheduled")}>{tr("Schedule daily reminders")}</Button>
              <Button size="sm" variant="outline" onClick={() => run(() => post("/messages/dispatch", {}), "Queued reminders dispatched")}>{tr("Dispatch queued")}</Button>
            </div>
          )}
          <Table dense rows={messages ?? []} columns={[
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> },
            { label: "Stage", render: (x) => <Status value={x.cadence_stage} /> },
            { label: "Channel", render: (x) => x.channel },
            { label: "Date", render: (x) => <Day value={x.local_date} /> },
            { label: "Private notice", render: (x) => <span className="text-xs text-muted-foreground khmer-safe">{x.body_public}</span> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
          ]} />
        </Card>
      )}

      <Modal open={caseModal} onClose={() => setCaseModal(false)} title="Open collection case">
        <div className="space-y-3">
          <Input placeholder="Contract ID (UUID)" value={caseForm.contract_id} onChange={(e) => setCaseForm({ ...caseForm, contract_id: e.target.value })} />
          <Select value={caseForm.priority} onChange={(e) => setCaseForm({ ...caseForm, priority: e.target.value })}>
            <option value="LOW">Low</option><option value="NORMAL">Normal</option><option value="HIGH">High</option><option value="URGENT">Urgent</option>
          </Select>
          <Input placeholder="Next action note" value={caseForm.next_action_note} onChange={(e) => setCaseForm({ ...caseForm, next_action_note: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/cases", caseForm); setCaseModal(false); }, "Collection case opened")}>{tr("Open case")}</Button>
        </div>
      </Modal>

      <Modal open={!!promiseRow} onClose={() => setPromiseRow(null)} title="Record payment promise">
        <div className="space-y-3">
          <Input placeholder="Promised amount" value={pForm.promised_amount} onChange={(e) => setPForm({ ...pForm, promised_amount: e.target.value })} />
          <Input type="date" value={pForm.promised_on} onChange={(e) => setPForm({ ...pForm, promised_on: e.target.value })} />
          <Input placeholder="Note" value={pForm.note} onChange={(e) => setPForm({ ...pForm, note: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/promises", { case_id: promiseRow?.id, ...pForm }); setPromiseRow(null); }, "Promise recorded")}>{tr("Save promise")}</Button>
        </div>
      </Modal>

      <Modal open={disputeModal} onClose={() => setDisputeModal(false)} title="Log financial dispute">
        <div className="space-y-3">
          <Input placeholder="Contract ID (UUID)" value={dForm.contract_id} onChange={(e) => setDForm({ ...dForm, contract_id: e.target.value })} />
          <Input placeholder="Disputed amount" value={dForm.disputed_amount} onChange={(e) => setDForm({ ...dForm, disputed_amount: e.target.value })} />
          <Input placeholder="Reason" value={dForm.reason} onChange={(e) => setDForm({ ...dForm, reason: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/disputes", dForm); setDisputeModal(false); }, "Dispute opened and reminders suppressed")}>{tr("Open dispute")}</Button>
        </div>
      </Modal>

      <Modal open={hardshipModal} onClose={() => setHardshipModal(false)} title="Log hardship request">
        <div className="space-y-3">
          <Input placeholder="Contract ID (UUID)" value={hForm.contract_id} onChange={(e) => setHForm({ ...hForm, contract_id: e.target.value })} />
          <Input placeholder="Reason" value={hForm.reason} onChange={(e) => setHForm({ ...hForm, reason: e.target.value })} />
          <Input placeholder="Requested accommodation" value={hForm.requested_accommodation} onChange={(e) => setHForm({ ...hForm, requested_accommodation: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/hardship-requests", hForm); setHardshipModal(false); }, "Hardship request submitted")}>{tr("Submit request")}</Button>
        </div>
      </Modal>
    </div>
  );
}
