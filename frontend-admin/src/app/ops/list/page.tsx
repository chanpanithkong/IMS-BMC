"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Code, type Column, Day, Moment, Money, Notice, type Row, Status, Table, Tabs, useLoad } from "@/components/kit";
import { Badge, Button, Card, Input, PageHeader, PaginationBar, Select, statusTone } from "@/components/ui";
import { apiFetch, downloadFile } from "@/lib/api";
import { CURRENCIES, post, todayPlus } from "@/lib/ims";

const AMOUNT = new Set(["Principal", "Term charge", "Deposit", "Total", "Overdue amount", "Principal outstanding", "Principal at risk", "Active principal", "Received", "Reversed", "Net", "Unused credit", "Refunded", "Difference", "Amount", "Gross", "Fees", "Refunds", "Expected", "Deposited", "Float", "Net receipts", "To the safe", "Other movements", "Counted", "Outstanding", "Promised", "Collected", "Disputed"]);
const COUNT = new Set(["Submitted", "Pending", "Decided", "Approved", "Withdrawn", "Agreements", "Installments", "Payments", "Percent", "Oldest days", "Age in days"]);
const WORD = new Set(["Status", "Method", "Type", "Reason", "Action", "Disposition"]);

export default function ReportsPage() {
  const { tr, ts, can } = useAuth();
  const [tab, setTab] = useState("reports");
  const [turn, setTurn] = useState(0);
  const [code, setCode] = useState("");
  const [start, setStart] = useState(() => `${todayPlus(0).slice(0, 8)}01`);
  const [end, setEnd] = useState(todayPlus(0));
  const [currency, setCurrency] = useState("");
  const [page, setPage] = useState(1);
  const [problem, setProblem] = useState("");
  const [note, setNote] = useState("");
  const { data: list } = useLoad(() => apiFetch<Row[]>("/reports"), []);
  const chosen = code || list?.[0]?.code || "";
  const { data: found, error } = useLoad<Row | null>(() => (tab === "reports" && chosen ? apiFetch<Row>(`/reports/${chosen}?start=${start}&end=${end}${currency ? `&currency=${currency}` : ""}`) : Promise.resolve(null)), [tab, chosen, start, end, currency]);
  const { data: recoveries } = useLoad(() => (tab === "recovery" && can("settings", "view") ? apiFetch<Row[]>("/recovery-cases") : Promise.resolve([])), [tab, turn]);
  const { data: holds } = useLoad(() => (tab === "retention" && can("settings", "view") ? apiFetch<Row[]>("/preservation-holds") : Promise.resolve([])), [tab, turn]);

  const r = found?.code === chosen ? found : null;
  const at = r ? (r.headers as string[]).indexOf("Currency") : -1;
  const columns: Column[] = ((r?.headers ?? []) as string[]).map((h, i) => ({
    label: h, right: AMOUNT.has(h) || COUNT.has(h) || (h === "Days past due" && r?.code === "portfolio"),
    render: (row) => { const v = row.cells[i]; return v === null || v === "" ? "-" : AMOUNT.has(h) ? <Money value={String(v)} currency={row.cells[at]} /> : /^\d{4}-\d\d-\d\d$/.test(String(v)) ? <Day value={v} /> : h === "Status" ? <Badge tone={statusTone(v)}>{ts(v)}</Badge> : WORD.has(h) && /^[A-Z_]+$/.test(v) ? ts(v) : v === "unavailable" ? tr("Not available") : /^[A-Z0-9]+(-[A-Z0-9]+)+$/.test(String(v)) ? <span className="whitespace-nowrap font-mono">{v}</span> : <span className="khmer-safe">{String(v)}</span>; },
  }));
  const rows = ((r?.rows ?? []) as unknown[][]).map((cells, id) => ({ id, cells }));
  const file = async (format: string) => {
    try { const job = await post("/report-jobs", { report: chosen, format, start, end, currency: currency || null }); await downloadFile(`/report-jobs/${job.id}/download`, job.file_name); setProblem(""); } catch (e) { setProblem(e instanceof Error ? e.message : String(e)); }
  };
  const box = (label: string, child: React.ReactNode, wide = "") => <label className={`text-xs font-medium text-muted-foreground khmer-safe ${wide}`}>{tr(label)}{child}</label>;
  return (
    <div className="space-y-5">
      <PageHeader title="Reports & operations" subtitle="Dollars and riel are never added together" action={tab === "reports" && can("reports", "export") && r && <><Button variant="outline" onClick={() => file("csv")}>CSV</Button><Button variant="outline" onClick={() => file("xlsx")}>Excel</Button></>} />
      {note && <Notice tone="success">{note}</Notice>}
      {(error || problem) && <Notice tone="danger">{error || problem}</Notice>}
      {can("settings", "view") && (
        <Tabs value={tab} onChange={setTab} tabs={[
          { id: "reports", label: "Reports" },
          { id: "recovery", label: "Recovery cases" },
          { id: "retention", label: "Retention & holds" },
        ]} />
      )}
      {tab === "reports" && (
        <>
          <Card className="flex flex-wrap items-end gap-3 p-4">
            {box("Report", <Select value={chosen} onChange={(e) => { setCode(e.target.value); setPage(1); }}>{list?.map((x) => <option key={x.code} value={x.code}>{tr(x.name)}</option>)}</Select>, "w-64")}
            {box("From", <Input type="date" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} />)}{box("To", <Input type="date" value={end} onChange={(e) => e.target.value && setEnd(e.target.value)} />)}
            {box("Currency", <Select value={currency} onChange={(e) => setCurrency(e.target.value)}><option value="">{tr("All, listed separately")}</option>{CURRENCIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</Select>, "w-52")}
          </Card>
          <Card className="p-4">
            {r && <p className="mb-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground khmer-safe"><span>{tr("Data as of")}: <Moment value={r.cutoff} /> ({r.timezone})</span><span>{tr("Dates count by")}: {tr(r.date_basis)}</span><span>{tr("Branches")}: {r.branches === "All" ? tr("All branches") : r.branches}</span></p>}
            <Table dense loading={!r && !error} columns={columns.length ? columns : [{ label: "Report", render: () => null }]} rows={rows.slice((page - 1) * 25, page * 25)} />
            {rows.length > 25 && <PaginationBar page={page} totalPages={Math.ceil(rows.length / 25)} totalItems={rows.length} pageSize={25} onPageChange={setPage} />}
          </Card>
        </>
      )}
      {tab === "recovery" && (
        <Card className="space-y-3 p-4">
          {can("settings", "update") && <Button size="sm" onClick={() => post("/recovery-cases", { summary: "Post-restoration reconciliation check" }).then(() => { setNote(tr("Recovery case opened")); setTurn((n) => n + 1); }).catch((e: Error) => setProblem(e.message))}>{tr("Open recovery case")}</Button>}
          <Table dense rows={recoveries ?? []} columns={[
            { label: "Incident", render: (x) => <Code>{x.incident_no}</Code> },
            { label: "Summary", render: (x) => x.summary },
            { label: "Write lock", render: (x) => <Badge tone={x.write_lock ? "rose" : "emerald"}>{x.write_lock ? tr("Locked") : tr("Open")}</Badge> },
            { label: "Missing transfers", right: true, render: (x) => x.missing_transfers?.length ?? 0 },
            { label: "Status", render: (x) => <Status value={x.status} /> },
            { label: "Actions", render: (x) => x.status === "OPEN" && can("settings", "update") ? (
              <Button size="sm" onClick={() => post(`/recovery-cases/${x.id}/reconcile`, { reason: "Provider transfers verified" }).then(() => { setNote(tr("Recovery reconciled")); setTurn((n) => n + 1); }).catch((e: Error) => setProblem(e.message))}>{tr("Reconcile")}</Button>
            ) : null },
          ]} />
        </Card>
      )}
      {tab === "retention" && (
        <Card className="space-y-3 p-4">
          {can("settings", "update") && <Button size="sm" variant="outline" onClick={() => post("/retention/check-exit", {}).then(() => setNote(tr("Archival exit check passed"))).catch((e: Error) => setProblem(e.message))}>{tr("Check archival readiness")}</Button>}
          <Table dense rows={holds ?? []} columns={[
            { label: "Hold", render: (x) => <Code>{x.hold_no}</Code> },
            { label: "Record class", render: (x) => x.record_class },
            { label: "Reason", render: (x) => x.reason },
            { label: "Status", render: (x) => <Badge tone={x.is_active ? "amber" : "slate"}>{x.is_active ? tr("Active hold") : tr("Released")}</Badge> },
          ]} />
        </Card>
      )}
    </div>
  );
}
