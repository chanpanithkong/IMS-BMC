"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { DataList, Day, LinkCode, Money, Name, Notice, type Row, useLoad } from "@/components/kit";
import { Badge, Button, Card, cn, PageHeader } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { CURRENCIES, post } from "@/lib/ims";

const BUCKETS = ["CURRENT", "1-30", "31-60", "61-90", "90+"];

export default function ArrearsPage() {
  const { tr, can } = useAuth();
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const { data: summary } = useLoad(() => apiFetch<Row[]>("/arrears/summary"), [turn]);
  const name = (b: string) => (b === "CURRENT" ? tr("On time") : tr("{days} days", { days: b }));
  const currencies = [...new Set((summary ?? []).map((s) => s.currency as string))];
  return (
    <div className="space-y-5">
      <PageHeader title="Overdue agreements" subtitle="Days are counted from the oldest unpaid due date. No late charge is added" action={can("arrears", "process") && <Button variant="outline" onClick={() => post("/arrears/recompute").then((r) => { setNote(tr("{count} agreements checked", { count: r.contracts })); setTurn((n) => n + 1); }).catch((e: Error) => setNote(e.message))}>{tr("Check again")}</Button>} />
      {note && <Notice>{note}</Notice>}
      {currencies.map((c) => (
        <div key={c} className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {BUCKETS.map((b) => { const s = summary?.find((x) => x.currency === c && x.bucket === b); const late = b !== "CURRENT"; return (
            <Card key={b} className={cn("p-4", late && s && "border-danger/30")}><p className="text-xs text-muted-foreground khmer-safe">{name(b)} · {c}</p><p className="mt-1 text-xl font-semibold tabular-nums">{s?.contracts ?? 0}</p>
              <p className="text-xs text-muted-foreground khmer-safe">{late ? <>{tr("Overdue")} <Money value={s?.overdue_amount ?? "0"} currency={c} /></> : <>{tr("Principal")} <Money value={s?.principal_outstanding ?? "0"} currency={c} /></>}</p></Card>); })}
        </div>
      ))}
      <DataList path="/arrears" turn={turn} search="Search agreement or customer..." filters={[{ key: "bucket", label: "All periods", options: BUCKETS.slice(1).map((b) => ({ value: b, label: name(b) })) }, { key: "currency", label: "All currencies", options: CURRENCIES }]} columns={[
        { label: "Agreement", render: (a) => <LinkCode href={`/ctr/detail/${a.contract_id}`}>{a.contract_no}</LinkCode> }, { label: "Customer", render: (a) => <Name row={a} field="customer_name" /> }, { label: "Oldest due date", render: (a) => <Day value={a.oldest_due_date} /> },
        { label: "Days late", right: true, render: (a) => <span className="whitespace-nowrap"><b className="tabular-nums">{a.days_past_due}</b> {a.in_grace && <Badge>Grace</Badge>}</span> }, { label: "Overdue amount", right: true, render: (a) => <Money value={a.overdue_amount} currency={a.currency} className="font-medium text-danger" /> },
        { label: "Principal left", right: true, render: (a) => <Money value={a.principal_outstanding} currency={a.currency} /> }, { label: "Still to pay", right: true, render: (a) => <Money value={a.total_outstanding} currency={a.currency} /> },
      ]} />
    </div>
  );
}
