"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, DataList, LinkCode, Moment, Name, Notice, REASON, type Row, useDialog } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { openFile } from "@/lib/api";
import { post } from "@/lib/ims";

export default function CustomerReviewPage() {
  const { tr, ts } = useAuth();
  const [turn, setTurn] = useState(0);
  const [problem, setProblem] = useState("");
  const { open, node } = useDialog();
  const ask = (title: string, button: string, path: string, danger = false) => open({ title, button, danger, fields: [REASON], submit: (v) => post(path, v), done: () => setTurn((n) => n + 1) });
  return (
    <div className="space-y-5">
      <PageHeader title="Identity review" subtitle="New documents and possible duplicates that wait for a decision" />
      {problem && <Notice tone="danger">{problem}</Notice>}
      <h2 className="text-sm font-semibold khmer-safe">{tr("Documents to check")}</h2>
      <DataList path="/customers/documents/quarantine" turn={turn} columns={[
        { label: "Customer", render: (d) => <LinkCode href={`/cus/detail/${d.customer_id}`}>{d.customer_no}</LinkCode> }, { label: "Name", render: (d) => <Name row={d} /> }, { label: "Type", render: (d) => ts(d.kind) }, { label: "Added", render: (d) => <Moment value={d.created_at} /> },
        { label: "", render: (d) => <Acts><Act label="Open" onClick={() => openFile(`/documents/${d.id}/file`).then(() => setProblem("")).catch((e: Error) => setProblem(e.message))} />
          <Act label="Accept" tone="primary" onClick={() => ask("Accept document", "Accept", `/documents/${d.id}/review?accept=true`)} /><Act label="Reject" onClick={() => ask("Reject document", "Reject", `/documents/${d.id}/review?accept=false`, true)} /></Acts> },
      ]} />
      <h2 className="text-sm font-semibold khmer-safe">{tr("Same identity number")}</h2>
      <DataList path="/customers/duplicates" turn={turn} columns={[
        ...[0, 1].map((i) => ({ label: i ? "Second profile" : "First profile", render: (f: Row) => { const c = f.customers[i]; return c.other_branch ? <span>{c.customer_no} <span className="text-xs text-muted-foreground">{tr("Another branch")}</span></span> : <><LinkCode href={`/cus/detail/${c.id}`}>{c.customer_no}</LinkCode><Name row={c} /></>; } })),
        { label: "Found", render: (f) => <Moment value={f.created_at} /> },
        { label: "", render: (f) => <Acts><Act label="Different people" onClick={() => ask("Different people", "Confirm", `/customers/duplicates/${f.id}/resolve`)} /><Act label="Same person" tone="danger" onClick={() => ask("Same person: close the newer profile", "Close profile", `/customers/duplicates/${f.id}/resolve?same_person=true`, true)} /></Acts> },
      ]} />
      {node}
    </div>
  );
}
