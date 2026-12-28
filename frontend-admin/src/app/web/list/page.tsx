"use client";
import React, { useState } from "react";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { Code, Moment, Name, Notice, type Row, Status, Table, Tabs, useLoad } from "@/components/kit";
import { Badge, Button, Card, Input, Modal, PageHeader } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { post } from "@/lib/ims";

export default function PortalAdminPage() {
  const { tr, can } = useAuth();
  const [tab, setTab] = useState("links");
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");

  const [challengeModal, setChallengeModal] = useState(false);
  const [cForm, setCForm] = useState({ customer_id: "", phone: "" });
  const [issuedCode, setIssuedCode] = useState("");

  const [resolveRow, setResolveRow] = useState<Row | null>(null);
  const [rNote, setRNote] = useState("");

  const { data: links } = useLoad(() => apiFetch<Row[]>("/portal-links"), [turn]);
  const { data: requests } = useLoad(() => apiFetch<Row[]>("/requests"), [turn]);

  const run = async (fn: () => Promise<unknown>, msg: string) => {
    setErr(""); setNote("");
    try { await fn(); setNote(tr(msg)); setTurn((n) => n + 1); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Customer portal & Telegram"
        subtitle="Manage verified customer portal enrollments, Telegram bindings and support inquiries"
        action={
          <div className="flex gap-2">
            <Link href="/portal"><Button variant="outline">{tr("Open customer portal")}</Button></Link>
            {can("portal", "create") && <Button onClick={() => { setIssuedCode(""); setChallengeModal(true); }}>{tr("Issue enrollment code")}</Button>}
          </div>
        }
      />
      {note && <Notice tone="success">{note}</Notice>}
      {err && <Notice tone="danger">{err}</Notice>}
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "links", label: "Portal accounts" },
        { id: "requests", label: "Support requests" },
      ]} />

      {tab === "links" && (
        <Card className="p-4">
          <Table dense rows={links ?? []} columns={[
            { label: "Customer", render: (x) => <Name row={x} field="customer_name" /> },
            { label: "Language", render: (x) => x.language?.toUpperCase() },
            { label: "Reminders", render: (x) => <Badge tone={x.allow_reminders ? "emerald" : "slate"}>{x.allow_reminders ? tr("Enabled") : tr("Off")}</Badge> },
            { label: "Telegram", render: (x) => <Badge tone={x.telegram_linked ? "blue" : "slate"}>{x.telegram_linked ? tr("Linked") : tr("Not linked")}</Badge> },
            { label: "Linked at", render: (x) => <Moment value={x.linked_at} /> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
          ]} />
        </Card>
      )}

      {tab === "requests" && (
        <Card className="p-4">
          <Table dense rows={requests ?? []} columns={[
            { label: "Ticket", render: (x) => <Code>{x.ticket_no}</Code> },
            { label: "Customer", render: (x) => <Name row={x} field="customer_name" /> },
            { label: "Type", render: (x) => <Status value={x.request_type} /> },
            { label: "Message", render: (x) => <span className="text-xs khmer-safe">{x.message}</span> },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => x.status !== "RESOLVED" && can("portal", "update") ? (
              <Button size="sm" onClick={() => { setResolveRow(x); setRNote(""); }}>{tr("Resolve")}</Button>
            ) : null },
          ]} />
        </Card>
      )}

      <Modal open={challengeModal} onClose={() => setChallengeModal(false)} title="Issue enrollment challenge">
        <div className="space-y-3">
          <Input placeholder="Verified customer ID (UUID)" value={cForm.customer_id} onChange={(e) => setCForm({ ...cForm, customer_id: e.target.value })} />
          <Input placeholder="Customer phone number" value={cForm.phone} onChange={(e) => setCForm({ ...cForm, phone: e.target.value })} />
          {issuedCode && <Notice tone="info">{tr("Single-use code")}: <Code>{issuedCode}</Code></Notice>}
          <Button onClick={() => run(async () => { const r = await post("/portal-links/challenge", cForm); setIssuedCode(r.challenge_code); }, "Enrollment challenge issued")}>{tr("Generate code")}</Button>
        </div>
      </Modal>

      <Modal open={!!resolveRow} onClose={() => setResolveRow(null)} title="Resolve support ticket">
        <div className="space-y-3">
          <Input placeholder="Resolution note" value={rNote} onChange={(e) => setRNote(e.target.value)} />
          <Button onClick={() => run(async () => { await post(`/requests/${resolveRow?.id}/resolve`, { reason: rNote }); setResolveRow(null); }, "Support ticket resolved")}>{tr("Mark resolved")}</Button>
        </div>
      </Modal>
    </div>
  );
}
