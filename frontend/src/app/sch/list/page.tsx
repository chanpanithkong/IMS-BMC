"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, DataList, Day, LinkCode, Money, Name, Status, Tabs, useDialog } from "@/components/kit";
import { Button, Card, Input, PageHeader } from "@/components/ui";
import { post, todayPlus } from "@/lib/ims";

export default function SchedulePage() {
  const { tr, can } = useAuth();
  const [tab, setTab] = useState("dues");
  const [turn, setTurn] = useState(0);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const { open, node } = useDialog();
  const done = () => setTurn((n) => n + 1);
  const range = new URLSearchParams({ ...(start && { start }), ...(end && { end }) }).toString();
  const quick = (from: string, to: string) => { setStart(from); setEnd(to); };
  return (
    <div className="space-y-5">
      <PageHeader title="Due calendar" subtitle="Open installments by due date, and the holidays that move them"
        action={tab === "days" && can("schedules", "create") && <Button onClick={() => open({ title: "New holiday", text: "It counts for quotes made after it is published. Signed agreements keep their dates.", fields: [{ name: "local_date", label: "Date", type: "date" }, { name: "name_en", label: "Name (English)" }, { name: "name_km", label: "Name (Khmer)", optional: true }], submit: (v) => post("/calendar-days", v), done })}>{tr("New holiday")}</Button>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "dues", label: "Installments" }, { id: "days", label: "Holidays" }]} />
      {tab === "dues" && <>
        <Card className="flex flex-wrap items-end gap-3 p-4">
          <label className="text-xs font-medium text-muted-foreground khmer-safe">{tr("From")}<Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label>
          <label className="text-xs font-medium text-muted-foreground khmer-safe">{tr("Before")}<Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
          <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => quick("", todayPlus(0))}>{tr("Overdue")}</Button><Button variant="outline" onClick={() => quick(todayPlus(0), todayPlus(1))}>{tr("Today")}</Button><Button variant="outline" onClick={() => quick(todayPlus(0), todayPlus(7))}>{tr("Next 7 days")}</Button><Button variant="outline" onClick={() => quick("", "")}>{tr("All")}</Button></div>
        </Card>
        <DataList path={`/dues${range ? `?${range}` : ""}`} columns={[
          { label: "Due date", render: (d) => <><Day value={d.effective_date} />{d.effective_date !== d.due_date && <span className="block text-xs text-muted-foreground khmer-safe">{tr("Moved from")} <Day value={d.due_date} /></span>}</> }, { label: "Agreement", render: (d) => <LinkCode href={`/ctr/detail/${d.contract_id}`}>{d.contract_no}</LinkCode> },
          { label: "Customer", render: (d) => <Name row={d} field="customer_name" /> }, { label: "No.", right: true, render: (d) => d.ordinal }, { label: "Payment", right: true, render: (d) => <Money value={d.amount} currency={d.currency} /> }, { label: "Paid", right: true, render: (d) => <Money value={d.paid} currency={d.currency} /> },
          { label: "Left", right: true, render: (d) => <Money value={d.remaining} currency={d.currency} className="font-medium" /> }, { label: "Status", render: (d) => <Status value={d.status} /> }]} />
      </>}
      {tab === "days" && <DataList path="/calendar-days" turn={turn} columns={[{ label: "Date", render: (d) => <Day value={d.local_date} /> }, { label: "Name", render: (d) => <Name row={d} /> }, { label: "Status", render: (d) => <Status value={d.status} /> },
        { label: "", render: (d) => d.status === "DRAFT" && can("schedules", "approve") && <Acts><Act label="Publish" tone="primary" onClick={() => open({ title: "Publish holiday", button: "Publish", submit: () => post(`/calendar-days/${d.id}/publish`), done })} /></Acts> }]} />}
      {node}
    </div>
  );
}
