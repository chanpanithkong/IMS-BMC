"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Code, Day, LinkCode, Money, Name, Notice, type Row, Status, Table, Tabs, useLoad } from "@/components/kit";
import { Button, Card, Input, Modal, PageHeader, Select } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { post, todayPlus } from "@/lib/ims";

export default function AmendmentsPage() {
  const { tr, can } = useAuth();
  const [tab, setTab] = useState("amendments");
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");

  const [amdModal, setAmdModal] = useState(false);
  const [aForm, setAForm] = useState({ contract_id: "", effective_date: todayPlus(15), new_term_count: "6", added_fee: "0", reason: "" });

  const [consentRow, setConsentRow] = useState<Row | null>(null);
  const [cForm, setCForm] = useState({ signer_name: "", method: "WET_INK", evidence_ref: "" });

  const [retModal, setRetModal] = useState(false);
  const [rForm, setRForm] = useState({ contract_id: "", condition: "GOOD", custody_location: "Branch vault", inspection_note: "" });

  const [lossModal, setLossModal] = useState(false);
  const [lForm, setLForm] = useState({ contract_id: "", write_off_amount: "", decision: "ACCOUNTING_WRITE_OFF", reason: "" });

  const { data: amendments } = useLoad(() => apiFetch<Row[]>("/amendments"), [turn]);
  const { data: returns } = useLoad(() => apiFetch<Row[]>("/returns"), [turn]);
  const { data: losses } = useLoad(() => apiFetch<Row[]>("/loss-cases"), [turn]);

  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setErr(""); setNote("");
    try { await fn(); setNote(tr(msg)); setTurn((n) => n + 1); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Rescheduling, returns & loss review"
        subtitle="Balance snapshots, consent-bound schedule replacements, returned asset custody and loss recognition"
        action={can("amendments", "create") && (
          <div className="flex gap-2">
            <Button onClick={() => setAmdModal(true)}>{tr("New reschedule")}</Button>
            <Button variant="outline" onClick={() => setRetModal(true)}>{tr("Record return")}</Button>
            <Button variant="outline" onClick={() => setLossModal(true)}>{tr("Propose write-off")}</Button>
          </div>
        )}
      />
      {note && <Notice tone="success">{note}</Notice>}
      {err && <Notice tone="danger">{err}</Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "amendments", label: "Reschedule requests" },
        { id: "returns", label: "Returned assets" },
        { id: "losses", label: "Loss review" },
      ]} />

      {tab === "amendments" && (
        <Card className="p-4">
          <Table dense rows={amendments ?? []} columns={[
            { label: "Amendment", render: (a) => <Code>{a.amendment_no}</Code> },
            { label: "Agreement", render: (a) => <LinkCode href={`/ctr/detail/${a.contract_id}`}>{a.contract_no}</LinkCode> },
            { label: "Effective date", render: (a) => <Day value={a.effective_date} /> },
            { label: "New terms", render: (a) => `${a.new_term_count} · ${a.new_frequency}` },
            { label: "Added fee", right: true, render: (a) => <Money value={a.added_fee} currency={a.currency} /> },
            { label: "Status", render: (a) => <Status value={a.status} /> },
            { label: "Actions", render: (a) => (
              <div className="flex gap-2">
                {a.status === "DRAFT" && can("amendments", "approve") && (
                  <Button size="sm" onClick={() => run(() => post(`/amendments/${a.id}/approve`, { reason: "Approved after review" }), "Amendment approved")}>{tr("Approve")}</Button>
                )}
                {a.status === "APPROVED" && can("amendments", "process") && (
                  <Button size="sm" variant="outline" onClick={() => setConsentRow(a)}>{tr("Record consent")}</Button>
                )}
                {a.status === "CONSENTED" && can("amendments", "process") && (
                  <Button size="sm" onClick={() => run(() => post(`/amendments/${a.id}/activate`, {}), "Replacement schedule activated")}>{tr("Activate")}</Button>
                )}
              </div>
            ) },
          ]} />
        </Card>
      )}

      {tab === "returns" && (
        <Card className="p-4">
          <Table dense rows={returns ?? []} columns={[
            { label: "Return", render: (r) => <Code>{r.return_no}</Code> },
            { label: "Agreement", render: (r) => <LinkCode href={`/ctr/detail/${r.contract_id}`}>{r.contract_no}</LinkCode> },
            { label: "Serial", render: (r) => <Code>{r.serial}</Code> },
            { label: "Condition", render: (r) => <Status value={r.condition} /> },
            { label: "Eligible principal", right: true, render: (r) => <Money value={r.eligible_principal} currency={r.currency} /> },
            { label: "Approved credit", right: true, render: (r) => r.approved_value ? <Money value={r.approved_value} currency={r.currency} /> : "-" },
            { label: "Status", render: (r) => <Status value={r.status} /> },
            { label: "Actions", render: (r) => (
              <div className="flex gap-2">
                {r.status === "VALUED" && can("amendments", "process") && (
                  <Button size="sm" onClick={() => run(() => post(`/returns/${r.id}/apply`), "Return credit applied")}>{tr("Apply credit")}</Button>
                )}
                {r.status === "APPLIED" && can("amendments", "process") && (
                  <Button size="sm" variant="outline" onClick={() => run(() => post(`/returns/${r.id}/release-resale`), "Asset released for resale")}>{tr("Release for resale")}</Button>
                )}
              </div>
            ) },
          ]} />
        </Card>
      )}

      {tab === "losses" && (
        <Card className="p-4">
          <Table dense rows={losses ?? []} columns={[
            { label: "Case", render: (x) => <Code>{x.case_no}</Code> },
            { label: "Agreement", render: (x) => <LinkCode href={`/ctr/detail/${x.contract_id}`}>{x.contract_no}</LinkCode> },
            { label: "Customer", render: (x) => <Name row={x} field="customer_name" /> },
            { label: "Decision", render: (x) => <Status value={x.decision} /> },
            { label: "Write-off", right: true, render: (x) => <Money value={x.write_off_amount} currency={x.currency} /> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => (
              <div className="flex gap-2">
                {x.status === "PROPOSED" && can("amendments", "approve") && (
                  <Button size="sm" onClick={() => run(() => post(`/loss-cases/${x.id}/decide`, { reason: "Approved by finance" }), "Loss case approved")}>{tr("Approve")}</Button>
                )}
                {x.status === "APPROVED" && can("amendments", "process") && (
                  <Button size="sm" variant="outline" onClick={() => run(() => post(`/loss-cases/${x.id}/record`), "Loss journal recorded")}>{tr("Record journal")}</Button>
                )}
              </div>
            ) },
          ]} />
        </Card>
      )}

      <Modal open={amdModal} onClose={() => setAmdModal(false)} title="New reschedule request">
        <div className="space-y-3">
          <Input placeholder="Contract ID (UUID)" value={aForm.contract_id} onChange={(e) => setAForm({ ...aForm, contract_id: e.target.value })} />
          <Input type="date" value={aForm.effective_date} onChange={(e) => setAForm({ ...aForm, effective_date: e.target.value })} />
          <Input type="number" placeholder="New installment count" value={aForm.new_term_count} onChange={(e) => setAForm({ ...aForm, new_term_count: e.target.value })} />
          <Input placeholder="Added fee (shown separately)" value={aForm.added_fee} onChange={(e) => setAForm({ ...aForm, added_fee: e.target.value })} />
          <Input placeholder="Reason" value={aForm.reason} onChange={(e) => setAForm({ ...aForm, reason: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/amendments", { ...aForm, new_term_count: Number(aForm.new_term_count) }); setAmdModal(false); }, "Reschedule request created")}>{tr("Submit request")}</Button>
        </div>
      </Modal>

      <Modal open={!!consentRow} onClose={() => setConsentRow(null)} title="Record customer consent">
        <div className="space-y-3">
          <Input placeholder="Signer full name" value={cForm.signer_name} onChange={(e) => setCForm({ ...cForm, signer_name: e.target.value })} />
          <Select value={cForm.method} onChange={(e) => setCForm({ ...cForm, method: e.target.value })}>
            <option value="WET_INK">Wet ink</option><option value="THUMBPRINT">Thumbprint</option><option value="DIGITAL">Digital</option>
          </Select>
          <Input placeholder="Signed evidence reference" value={cForm.evidence_ref} onChange={(e) => setCForm({ ...cForm, evidence_ref: e.target.value })} />
          <Button onClick={() => run(async () => { await post(`/amendments/${consentRow?.id}/consent`, { ...cForm, digest: consentRow?.terms_digest }); setConsentRow(null); }, "Consent recorded")}>{tr("Save consent")}</Button>
        </div>
      </Modal>

      <Modal open={retModal} onClose={() => setRetModal(false)} title="Record voluntary asset return">
        <div className="space-y-3">
          <Input placeholder="Contract ID (UUID)" value={rForm.contract_id} onChange={(e) => setRForm({ ...rForm, contract_id: e.target.value })} />
          <Select value={rForm.condition} onChange={(e) => setRForm({ ...rForm, condition: e.target.value })}>
            <option value="GOOD">Good</option><option value="FAIR">Fair</option><option value="DAMAGED">Damaged</option><option value="SALVAGE">Salvage</option>
          </Select>
          <Input placeholder="Custody location" value={rForm.custody_location} onChange={(e) => setRForm({ ...rForm, custody_location: e.target.value })} />
          <Input placeholder="Inspection note" value={rForm.inspection_note} onChange={(e) => setRForm({ ...rForm, inspection_note: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/returns", rForm); setRetModal(false); }, "Asset return recorded")}>{tr("Record return")}</Button>
        </div>
      </Modal>

      <Modal open={lossModal} onClose={() => setLossModal(false)} title="Propose loss review">
        <div className="space-y-3">
          <Input placeholder="Contract ID (UUID)" value={lForm.contract_id} onChange={(e) => setLForm({ ...lForm, contract_id: e.target.value })} />
          <Input placeholder="Write-off amount" value={lForm.write_off_amount} onChange={(e) => setLForm({ ...lForm, write_off_amount: e.target.value })} />
          <Select value={lForm.decision} onChange={(e) => setLForm({ ...lForm, decision: e.target.value })}>
            <option value="ACCOUNTING_WRITE_OFF">Accounting write-off</option><option value="CONTRACTUAL_FORGIVENESS">Contractual forgiveness</option>
          </Select>
          <Input placeholder="Reason" value={lForm.reason} onChange={(e) => setLForm({ ...lForm, reason: e.target.value })} />
          <Button onClick={() => run(async () => { await post("/loss-cases", lForm); setLossModal(false); }, "Loss case proposed")}>{tr("Submit proposal")}</Button>
        </div>
      </Modal>
    </div>
  );
}
