"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Code, Day, Moment, Money, Notice, type Row, Status, Table, Tabs, useLoad } from "@/components/kit";
import { Badge, Button, Card, Input, Modal, PageHeader, Select } from "@/components/ui";
import { apiFetch, downloadFile } from "@/lib/api";
import { CURRENCIES, post, todayPlus } from "@/lib/ims";

export default function IntegrationsPage() {
  const { tr, can } = useAuth();
  const [tab, setTab] = useState("approvals");
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");

  const [appModal, setAppModal] = useState(false);
  const [aForm, setAForm] = useState({ partner_name: "", connector_type: "ACCOUNTING", legal_basis: "", expires_on: todayPlus(365), pii_included: false });

  const [connModal, setConnModal] = useState(false);
  const [cForm, setCForm] = useState({ code: "", name: "", vendor: "QUICKBOOKS", export_format: "IIF", data_sharing_approval_id: "" });

  const [syncRow, setSyncRow] = useState<Row | null>(null);
  const [sForm, setSForm] = useState({ period_start: `${todayPlus(0).slice(0, 8)}01`, period_end: todayPlus(0), currency: "USD" });

  const [provModal, setProvModal] = useState(false);
  const [pForm, setPForm] = useState({ code: "", name: "", adapter_type: "ABA_PAYWAY", data_sharing_approval_id: "" });

  const { data: approvals } = useLoad(() => apiFetch<Row[]>("/data-sharing-approvals"), [turn]);
  const { data: connectors } = useLoad(() => apiFetch<Row[]>("/accounting-connectors"), [turn]);
  const { data: batches } = useLoad(() => apiFetch<Row[]>("/accounting-sync-batches"), [turn]);
  const { data: providers } = useLoad(() => apiFetch<Row[]>("/payment-providers"), [turn]);

  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setErr(""); setNote("");
    try { await fn(); setNote(tr(msg)); setTurn((n) => n + 1); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="External integrations"
        subtitle="Data-sharing approval governance, external accounting connectors and pluggable payment providers"
        action={can("integrations", "create") && (
          <div className="flex gap-2">
            <Button onClick={() => setAppModal(true)}>{tr("New data-sharing approval")}</Button>
            <Button variant="outline" onClick={() => setConnModal(true)}>{tr("New connector")}</Button>
            <Button variant="outline" onClick={() => setProvModal(true)}>{tr("New provider")}</Button>
          </div>
        )}
      />
      {note && <Notice tone="success">{note}</Notice>}
      {err && <Notice tone="danger">{err}</Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "approvals", label: "Data-sharing approvals" },
        { id: "connectors", label: "Accounting connectors" },
        { id: "batches", label: "Sync batches" },
        { id: "providers", label: "Payment providers" },
      ]} />

      {tab === "approvals" && (
        <Card className="p-4">
          <Table dense rows={approvals ?? []} columns={[
            { label: "Approval", render: (x) => <Code>{x.approval_no}</Code> },
            { label: "Partner", render: (x) => x.partner_name },
            { label: "Type", render: (x) => <Status value={x.connector_type} /> },
            { label: "PII", render: (x) => <Badge tone={x.pii_included ? "amber" : "emerald"}>{x.pii_included ? tr("Includes PII") : tr("Zero PII")}</Badge> },
            { label: "Expires on", render: (x) => <Day value={x.expires_on} /> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => (
              <div className="flex gap-2">
                {x.status === "PROPOSED" && can("integrations", "approve") && (
                  <Button size="sm" onClick={() => run(() => post(`/data-sharing-approvals/${x.id}/decide?accept=true`, { reason: "Approved governance review" }), "Data-sharing approval granted")}>{tr("Approve")}</Button>
                )}
                {x.status === "APPROVED" && can("integrations", "approve") && (
                  <Button size="sm" variant="outline" onClick={() => run(() => post(`/data-sharing-approvals/${x.id}/revoke`, { reason: "Revoked by governance" }), "Approval revoked and linked connectors suspended")}>{tr("Revoke")}</Button>
                )}
              </div>
            ) },
          ]} />
        </Card>
      )}

      {tab === "connectors" && (
        <Card className="p-4">
          <Table dense rows={connectors ?? []} columns={[
            { label: "Code", render: (x) => <Code>{x.code}</Code> },
            { label: "Name", render: (x) => x.name },
            { label: "Vendor", render: (x) => x.vendor },
            { label: "Format", render: (x) => x.export_format },
            { label: "Last synced", render: (x) => <Moment value={x.last_synced_at} /> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => (
              <div className="flex gap-2">
                {x.status !== "ACTIVE" && can("integrations", "approve") && (
                  <Button size="sm" onClick={() => run(() => post(`/accounting-connectors/${x.id}/activate`), "Connector activated")}>{tr("Activate")}</Button>
                )}
                {x.status === "ACTIVE" && can("integrations", "process") && (
                  <Button size="sm" variant="outline" onClick={() => setSyncRow(x)}>{tr("Sync journals")}</Button>
                )}
              </div>
            ) },
          ]} />
        </Card>
      )}

      {tab === "batches" && (
        <Card className="p-4">
          <Table dense rows={batches ?? []} columns={[
            { label: "Batch", render: (x) => <Code>{x.batch_no}</Code> },
            { label: "Connector", render: (x) => <Code>{x.connector_code}</Code> },
            { label: "Period", render: (x) => `${x.period_start} → ${x.period_end}` },
            { label: "Journals", right: true, render: (x) => x.journal_count },
            { label: "Debit", right: true, render: (x) => <Money value={x.total_debit} currency={x.currency} /> },
            { label: "Credit", right: true, render: (x) => <Money value={x.total_credit} currency={x.currency} /> },
            { label: "Export", render: (x) => can("integrations", "export") ? (
              <Button size="sm" variant="outline" onClick={() => downloadFile(`/accounting-sync-batches/${x.id}/export`, `${x.batch_no}.${x.export_format.toLowerCase()}`)}>{tr("Download")}</Button>
            ) : null },
          ]} />
        </Card>
      )}

      {tab === "providers" && (
        <Card className="p-4">
          <Table dense rows={providers ?? []} columns={[
            { label: "Code", render: (x) => <Code>{x.code}</Code> },
            { label: "Name", render: (x) => x.name },
            { label: "Adapter", render: (x) => x.adapter_type },
            { label: "Currencies", render: (x) => (x.currencies ?? []).join(", ") },
            { label: "Last test", render: (x) => x.last_test_result || "-" },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => (
              <div className="flex gap-2">
                {x.status !== "ACTIVE" && can("integrations", "approve") && (
                  <Button size="sm" onClick={() => run(() => post(`/payment-providers/${x.id}/activate`), "Provider activated")}>{tr("Activate")}</Button>
                )}
                {can("integrations", "process") && (
                  <Button size="sm" variant="outline" onClick={() => run(() => post(`/payment-providers/${x.id}/test`), "Provider self-test passed")}>{tr("Test")}</Button>
                )}
              </div>
            ) },
          ]} />
        </Card>
      )}

      <Modal open={appModal} onClose={() => setAppModal(false)} title="Propose data-sharing approval">
        <div className="space-y-3">
          <Input placeholder="Partner name" value={aForm.partner_name} onChange={(e) => setAForm({ ...aForm, partner_name: e.target.value })} />
          <Select value={aForm.connector_type} onChange={(e) => setAForm({ ...aForm, connector_type: e.target.value })}>
            <option value="ACCOUNTING">Accounting</option><option value="PAYMENT_PROVIDER">Payment provider</option>
          </Select>
          <Input placeholder="Legal basis & scope reference" value={aForm.legal_basis} onChange={(e) => setAForm({ ...aForm, legal_basis: e.target.value })} />
          <Input type="date" value={aForm.expires_on} onChange={(e) => setAForm({ ...aForm, expires_on: e.target.value })} />
          <Button onClick={() => run(async () => {
            await post("/data-sharing-approvals", { ...aForm, data_scope: ["AGGREGATE_JOURNALS", "PAYMENT_REFS"] });
            setAppModal(false);
          }, "Data-sharing approval proposed")}>{tr("Submit proposal")}</Button>
        </div>
      </Modal>

      <Modal open={connModal} onClose={() => setConnModal(false)} title="New accounting connector">
        <div className="space-y-3">
          <Input placeholder="Connector code (e.g. QB-MAIN)" value={cForm.code} onChange={(e) => setCForm({ ...cForm, code: e.target.value })} />
          <Input placeholder="Connector name" value={cForm.name} onChange={(e) => setCForm({ ...cForm, name: e.target.value })} />
          <Select value={cForm.vendor} onChange={(e) => setCForm({ ...cForm, vendor: e.target.value })}>
            <option value="QUICKBOOKS">QuickBooks</option><option value="XERO">Xero</option><option value="SAP_B1">SAP B1</option>
            <option value="GENERIC_CSV">Generic CSV</option><option value="GENERIC_JSON">Generic JSON</option>
          </Select>
          <Select value={cForm.export_format} onChange={(e) => setCForm({ ...cForm, export_format: e.target.value })}>
            <option value="IIF">IIF</option><option value="CSV">CSV</option><option value="JSON">JSON</option>
          </Select>
          <Input placeholder="Data-sharing approval ID (UUID)" value={cForm.data_sharing_approval_id} onChange={(e) => setCForm({ ...cForm, data_sharing_approval_id: e.target.value })} />
          <Button onClick={() => run(async () => {
            await post("/accounting-connectors", { ...cForm, data_sharing_approval_id: cForm.data_sharing_approval_id || null });
            setConnModal(false);
          }, "Accounting connector created")}>{tr("Save")}</Button>
        </div>
      </Modal>

      <Modal open={!!syncRow} onClose={() => setSyncRow(null)} title="Sync GL journals">
        <div className="space-y-3">
          <Input type="date" value={sForm.period_start} onChange={(e) => setSForm({ ...sForm, period_start: e.target.value })} />
          <Input type="date" value={sForm.period_end} onChange={(e) => setSForm({ ...sForm, period_end: e.target.value })} />
          <Select value={sForm.currency} onChange={(e) => setSForm({ ...sForm, currency: e.target.value })}>
            {CURRENCIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </Select>
          <Button onClick={() => run(async () => { await post(`/accounting-connectors/${syncRow?.id}/sync`, sForm); setSyncRow(null); }, "Journal batch exported")}>{tr("Run sync")}</Button>
        </div>
      </Modal>

      <Modal open={provModal} onClose={() => setProvModal(false)} title="Register payment provider">
        <div className="space-y-3">
          <Input placeholder="Provider code (e.g. ABA-LIVE)" value={pForm.code} onChange={(e) => setPForm({ ...pForm, code: e.target.value })} />
          <Input placeholder="Provider name" value={pForm.name} onChange={(e) => setPForm({ ...pForm, name: e.target.value })} />
          <Select value={pForm.adapter_type} onChange={(e) => setPForm({ ...pForm, adapter_type: e.target.value })}>
            <option value="BAKONG_KHQR">Bakong KHQR</option><option value="ABA_PAYWAY">ABA PayWay</option>
            <option value="WING_MONEY">Wing Money</option><option value="ACLEDA_XCHANGE">ACLEDA Xchange</option><option value="SANDBOX">Sandbox</option>
          </Select>
          <Input placeholder="Data-sharing approval ID (UUID)" value={pForm.data_sharing_approval_id} onChange={(e) => setPForm({ ...pForm, data_sharing_approval_id: e.target.value })} />
          <Button onClick={() => run(async () => {
            await post("/payment-providers", { ...pForm, data_sharing_approval_id: pForm.data_sharing_approval_id || null });
            setProvModal(false);
          }, "Payment provider registered")}>{tr("Save")}</Button>
        </div>
      </Modal>
    </div>
  );
}
