"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Code, Day, Money, Notice, type Row, Status, Table, Tabs, useLoad } from "@/components/kit";
import { Button, Card, Input, PageHeader, Select } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { patch, post } from "@/lib/ims";

export default function CustomerPortalPage() {
  const { tr, user } = useAuth();
  const [tab, setTab] = useState("dashboard");
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");

  const [actForm, setActForm] = useState({ phone: "", challenge_code: "", password: "", language: "en" });
  const [selectedContract, setSelectedContract] = useState("");
  const [khqrResult, setKhqrResult] = useState<Row | null>(null);
  const [supForm, setSupForm] = useState({ contract_id: "", request_type: "PAYMENT_INQUIRY", message: "" });

  const isCustomer = user?.role_code === "CUSTOMER";
  const { data: dash } = useLoad(() => (isCustomer ? apiFetch<Row>("/portal/dashboard") : Promise.resolve(null)), [isCustomer, turn]);
  const { data: sched } = useLoad(() => (isCustomer && selectedContract ? apiFetch<Row>(`/portal/contracts/${selectedContract}/schedule`) : Promise.resolve(null)), [isCustomer, selectedContract, turn]);
  const { data: prefs } = useLoad(() => (isCustomer ? apiFetch<Row>("/portal/preferences") : Promise.resolve(null)), [isCustomer, turn]);
  const { data: tickets } = useLoad(() => (isCustomer ? apiFetch<Row[]>("/portal/requests") : Promise.resolve([])), [isCustomer, turn]);

  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setErr(""); setNote("");
    try { await fn(); setNote(tr(msg)); setTurn((n) => n + 1); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  if (!isCustomer) {
    return (
      <div className="mx-auto max-w-lg space-y-5 py-6">
        <PageHeader title="Customer portal activation" subtitle="Activate your self-service portal using the single-use enrollment code from your branch" />
        {note && <Notice tone="success">{note}</Notice>}
        {err && <Notice tone="danger">{err}</Notice>}
        <Card className="space-y-3 p-5">
          <Input placeholder="Registered phone number" value={actForm.phone} onChange={(e) => setActForm({ ...actForm, phone: e.target.value })} />
          <Input placeholder="Single-use enrollment code" value={actForm.challenge_code} onChange={(e) => setActForm({ ...actForm, challenge_code: e.target.value })} />
          <Input type="password" placeholder="Create strong password" value={actForm.password} onChange={(e) => setActForm({ ...actForm, password: e.target.value })} />
          <Select value={actForm.language} onChange={(e) => setActForm({ ...actForm, language: e.target.value })}>
            <option value="en">English</option><option value="km">ខ្មែរ (Khmer)</option>
          </Select>
          <Button onClick={() => run(async () => {
            const res = await post("/portal/activate", actForm);
            if (typeof window !== "undefined" && res.access_token) {
              localStorage.setItem("ims_access_token", res.access_token);
              localStorage.setItem("ims_refresh_token", res.refresh_token);
              window.location.reload();
            }
          }, "Portal activated")}>{tr("Activate portal")}</Button>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader title="My installment portal" subtitle="View balances, repayment schedule, pay by KHQR, manage Telegram preferences and submit inquiries" />
      {note && <Notice tone="success">{note}</Notice>}
      {err && <Notice tone="danger">{err}</Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "dashboard", label: "Overview" },
        { id: "schedule", label: "Schedule" },
        { id: "preferences", label: "Preferences & Telegram" },
        { id: "support", label: "Support" },
      ]} />

      {tab === "dashboard" && (
        <div className="space-y-4">
          {(dash?.contracts ?? []).map((c: Row) => (
            <Card key={c.contract_id} className="space-y-3 p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2"><Code>{c.contract_no}</Code><Status value={c.status} /></div>
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" onClick={() => { setSelectedContract(c.contract_id); setTab("schedule"); }}>{tr("View schedule")}</Button>
                  {c.status === "ACTIVE" && (
                    <Button size="sm" onClick={() => run(async () => { const r = await post(`/portal/contracts/${c.contract_id}/pay`, {}); setKhqrResult(r); }, "KHQR payment intent created")}>{tr("Pay by KHQR")}</Button>
                  )}
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <div><p className="text-xs text-muted-foreground">{tr("Next payment due")}</p><p className="text-lg font-semibold"><Money value={c.next_payment_due} currency={c.currency} /></p></div>
                <div><p className="text-xs text-muted-foreground">{tr("Outstanding principal")}</p><p className="text-lg font-semibold"><Money value={c.outstanding_principal} currency={c.currency} /></p></div>
                <div><p className="text-xs text-muted-foreground">{tr("Contractual balance")}</p><p className="text-lg font-semibold"><Money value={c.contractual_balance} currency={c.currency} /></p></div>
                <div><p className="text-xs text-muted-foreground">{tr("Unapplied credit")}</p><p className="text-lg font-semibold"><Money value={c.unapplied_credit} currency={c.currency} /></p></div>
              </div>
            </Card>
          ))}
          {khqrResult && (
            <Notice tone="info">
              {tr("KHQR Reference")}: <Code>{khqrResult.reference}</Code> · <Money value={khqrResult.amount} currency={khqrResult.currency} />
            </Notice>
          )}
        </div>
      )}

      {tab === "schedule" && (
        <Card className="p-4">
          {!selectedContract ? <p className="text-sm text-muted-foreground">{tr("Select an agreement from Overview to inspect its schedule")}</p> : (
            <Table dense rows={sched?.rows ?? []} columns={[
              { label: "#", render: (r) => r.ordinal },
              { label: "Due date", render: (r) => <Day value={r.due_date} /> },
              { label: "Effective date", render: (r) => <Day value={r.effective_date} /> },
              { label: "Amount", right: true, render: (r) => <Money value={r.amount} currency={sched?.currency} /> },
              { label: "Paid", right: true, render: (r) => <Money value={r.paid} currency={sched?.currency} /> },
              { label: "Remaining", right: true, render: (r) => <Money value={r.remaining} currency={sched?.currency} /> },
              { label: "Status", render: (r) => <Status value={r.status} /> },
            ]} />
          )}
        </Card>
      )}

      {tab === "preferences" && prefs && (
        <Card className="max-w-lg space-y-4 p-5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">{tr("Language")}</span>
            <Select value={prefs.language} onChange={(e) => run(() => patch("/portal/preferences", { language: e.target.value }), "Language updated")}>
              <option value="en">English</option><option value="km">ខ្មែរ (Khmer)</option>
            </Select>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">{tr("Payment reminders")}</span>
            <Button size="sm" variant="outline" onClick={() => run(() => patch("/portal/preferences", { allow_reminders: !prefs.allow_reminders }), "Reminder preference updated")}>
              {prefs.allow_reminders ? tr("Enabled") : tr("Disabled")}
            </Button>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">{tr("Telegram notifications")}</span>
            {prefs.telegram_linked ? (
              <Button size="sm" variant="outline" onClick={() => run(() => post("/portal/telegram/unlink", {}), "Telegram unlinked")}>{tr("Unlink Telegram")}</Button>
            ) : <span className="text-xs text-muted-foreground">{tr("Not linked")}</span>}
          </div>
        </Card>
      )}

      {tab === "support" && (
        <div className="space-y-4">
          <Card className="max-w-lg space-y-3 p-5">
            <Select value={supForm.request_type} onChange={(e) => setSupForm({ ...supForm, request_type: e.target.value })}>
              <option value="PAYMENT_INQUIRY">Payment inquiry</option>
              <option value="CORRECTION">Correction request</option>
              <option value="PAYOFF_REQUEST">Early payoff request</option>
              <option value="OTHER">Other</option>
            </Select>
            <Input placeholder="Describe your request" value={supForm.message} onChange={(e) => setSupForm({ ...supForm, message: e.target.value })} />
            <Button onClick={() => run(async () => { await post("/portal/requests", { ...supForm, contract_id: supForm.contract_id || null }); setSupForm({ ...supForm, message: "" }); }, "Support request submitted")}>{tr("Submit request")}</Button>
          </Card>
          <Card className="p-4">
            <Table dense rows={tickets ?? []} columns={[
              { label: "Ticket", render: (x) => <Code>{x.ticket_no}</Code> },
              { label: "Type", render: (x) => <Status value={x.request_type} /> },
              { label: "Message", render: (x) => x.message },
              { label: "Status", render: (x) => <Status value={x.status} /> },
            ]} />
          </Card>
        </div>
      )}
    </div>
  );
}
