"use client";
import React from "react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Day, type Dialog, Notice, REASON, type Row, Status, Table, useDialog, useLoad } from "@/components/kit";
import { Badge, Button, PageHeader, Section } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { CURRENCIES, post, todayPlus } from "@/lib/ims";

const UNIT: Record<string, string> = { ZERO: "NONE", FLAT: "TOTAL_TERM", REDUCING: "PER_PERIOD" };
const DOCS = ["NATIONAL_ID", "FAMILY_BOOK", "INCOME", "ADDRESS"];

export default function PlansPage() {
  const { tr, ts, can, lang } = useAuth();
  const { data: plans, error, reload } = useLoad(() => apiFetch<Row[]>("/plans"), []);
  const text = tr("Each version is reviewed by another person before it can be sold. A new version never changes a signed agreement.");
  const { open, node } = useDialog();
  const ask = (d: Dialog) => open({ done: reload, ...d });
  const options = (values: string[]) => values.map((v) => ({ value: v, label: ts(v) }));
  const percent = (rate: string) => `${Number((Number(rate) * 100).toFixed(8))}%`;

  const draft = (p: Row) => {
    const last = p.versions[0];
    ask({
      title: "New plan version", text, button: "Save draft",
      fields: [
        { name: "method", label: "Calculation", type: "select", options: options(["ZERO", "FLAT", "REDUCING"]) },
        { name: "rate_total", label: "Charge for the whole term in percent", type: "number", when: (v) => v.method === "FLAT", hint: "Counts once for the full term, not for each month" },
        { name: "rate_period", label: "Charge for one period in percent", type: "number", when: (v) => v.method === "REDUCING", hint: "Counts on the balance at the start of each period" },
        { name: "frequency", label: "Payments", type: "select", options: options(["MONTHLY", "WEEKLY"]) }, { name: "tenors", label: "Numbers of installments", hint: "For example 3, 6, 12" }, { name: "min_deposit_pct", label: "Smallest deposit in percent", type: "number" },
        { name: "grace_days", label: "Days of grace", type: "number" }, { name: "quote_valid_hours", label: "Quote valid for hours", type: "number" }, { name: "allocation_order", label: "Payments go first to", type: "select", options: options(["PRINCIPAL_FIRST", "CHARGE_FIRST"]) },
        { name: "holiday_policy", label: "Due date on a holiday", type: "select", options: options(["NEXT_BUSINESS_DAY", "NONE"]) }, { name: "effective_from", label: "Sold from", type: "date" }, { name: "effective_to", label: "Sold until", type: "date", optional: true },
        ...DOCS.map((d) => ({ name: `doc_${d}`, label: ts(d), type: "check" as const })), { name: "requires_guarantor", label: "A guarantor is required", type: "check" },
      ],
      initial: { tenors: "3, 6, 12", min_deposit_pct: "20", grace_days: "3", quote_valid_hours: "72", ...(last ? { ...last, tenors: last.tenors.join(", "), rate_total: percent(last.rate).slice(0, -1), rate_period: percent(last.rate).slice(0, -1) } : {}),
        effective_from: todayPlus(0), effective_to: "", ...Object.fromEntries(DOCS.map((d) => [`doc_${d}`, last ? last.required_documents.includes(d) : d === "NATIONAL_ID"])) },
      submit: (v) => post("/plan-versions", {
        plan_id: p.id, method: v.method, rate_unit: UNIT[v.method], rate: v.method === "ZERO" ? "0" : (Number(v.method === "FLAT" ? v.rate_total : v.rate_period) / 100).toFixed(10), frequency: v.frequency,
        tenors: String(v.tenors).split(/[,\s]+/).filter(Boolean).map(Number), min_deposit_pct: String(v.min_deposit_pct), grace_days: Number(v.grace_days), quote_valid_hours: Number(v.quote_valid_hours), allocation_order: v.allocation_order,
        holiday_policy: v.holiday_policy, effective_from: v.effective_from, effective_to: v.effective_to, requires_guarantor: v.requires_guarantor, required_documents: DOCS.filter((d) => v[`doc_${d}`]) }),
    });
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Installment plans" subtitle={text} action={can("plans", "create") && <Button onClick={() => ask({ title: "New plan", fields: [{ name: "code", label: "Code" }, { name: "currency", label: "Currency", type: "select", options: CURRENCIES }, { name: "name_en", label: "Name (English)" }, { name: "name_km", label: "Name (Khmer)", optional: true }], submit: (v) => post("/plans", v) })}>{tr("New plan")}</Button>} />
      {error && <Notice tone="danger">{error}</Notice>}
      {(plans ?? []).map((p) => (
        <Section key={p.id} flush title={(lang === "km" && p.name_km) || p.name_en} description={`${p.code} · ${p.currency}`} actions={can("plans", "create") && <Act label="New version" onClick={() => draft(p)} />}>
          <Table rows={p.versions} columns={[
            { label: "Version", render: (v) => <span className="whitespace-nowrap">{v.version} {v.sellable && <Badge tone="emerald">Sold now</Badge>}</span> }, { label: "Calculation", render: (v) => <span className="khmer-safe">{ts(v.method)}{v.method !== "ZERO" && <span className="block text-xs text-muted-foreground">{percent(v.rate)} {ts(v.rate_unit)}</span>}</span> },
            { label: "Installments", render: (v) => <span className="khmer-safe">{v.tenors.join(", ")}<span className="block text-xs text-muted-foreground">{ts(v.frequency)}</span></span> }, { label: "Deposit", right: true, render: (v) => `≥ ${v.min_deposit_pct}%` },
            { label: "Documents", render: (v) => <span className="khmer-safe">{[...v.required_documents.map((d: string) => ts(d)), ...(v.requires_guarantor ? [tr("Guarantor")] : [])].join(", ") || "-"}</span> }, { label: "Sold from", render: (v) => <><Day value={v.effective_from} />{v.effective_to && <> – <Day value={v.effective_to} /></>}</> },
            { label: "Status", render: (v) => <Status value={v.status} /> },
            { label: "", render: (v) => v.status === "DRAFT" && can("plans", "approve") && <Acts><Act label="Approve" tone="primary" onClick={() => ask({ title: "Approve plan version", button: "Approve", fields: [REASON], submit: (x) => post(`/plan-versions/${v.id}/approve`, x) })} />
              <Act label="Reject" onClick={() => ask({ title: "Reject plan version", button: "Reject", danger: true, fields: [REASON], submit: (x) => post(`/plan-versions/${v.id}/approve?accept=false`, x) })} /></Acts> },
          ]} />
        </Section>
      ))}
      {node}
    </div>
  );
}
