"use client";
import React, { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, DataList, Day, type Dialog, type Field, Money, Name, Notice, REASON, type Row, Status, Tabs, useDialog, useLoad } from "@/components/kit";
import { Badge, Button, Card, PageHeader } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { CURRENCIES, patch, post, put, todayPlus } from "@/lib/ims";

const BRANCH: Field[] = [
  { name: "name_en", label: "Name (English)" }, { name: "name_km", label: "Name (Khmer)" }, { name: "address", label: "Address (English)", wide: true }, { name: "address_km", label: "Address (Khmer)", wide: true, optional: true },
  { name: "phone", label: "Phone" }, { name: "opening_hours", label: "Opening hours", optional: true },
];

export default function OrganisationPage() {
  const { tr, can, lang, user } = useAuth();
  const [tab, setTab] = useState("branches");
  const [turn, setTurn] = useState(0);
  const [note, setNote] = useState("");
  const { open, node } = useDialog();
  const done = () => setTurn((n) => n + 1);
  const ask = (d: Dialog) => open({ done, ...d });
  const { data: branches } = useLoad(() => apiFetch<Row[]>("/branches"), [turn]);
  const branchOptions = (branches ?? []).map((b) => ({ value: b.id, label: `${b.code}  ${lang === "km" ? b.name_km : b.name_en}` }));
  const reason = (title: string, path: string, danger = false) => ask({ title, danger, button: "Confirm", fields: [REASON], submit: (v) => post(path, v) });

  const pair = (t: Row) => ask({
    title: "Pair this device", text: "This browser becomes the cash desk. Another device of this desk, and another desk of this device, lose their pairing.", button: "Pair",
    fields: [{ name: "device_label", label: "Name of this device" }],
    submit: async (v) => {
      const answer = await post(`/terminals/${t.id}/pair`, { ...v, device_ref: localStorage.getItem("app.device") || null });
      localStorage.setItem("app.device", answer.device_ref);
    },
    done: () => { setNote(tr("This device is paired with {desk}", { desk: t.code })); done(); },
  });

  const offboard = async (m: Row, all: Row[]) => ask({
    title: "End employment", danger: true, button: "End access", text: "All branches, sessions and the account end now. Open reviews go to the person you choose.",
    fields: [REASON, ...(m.open_cases ? [{ name: "reassign_to", label: "New reviewer", type: "select" as const, options: all.filter((x) => x.id !== m.id && x.is_active && ["CREDIT_REVIEWER", "FINANCE_MANAGER", "OWNER"].includes(x.role_code)).map((x) => ({ value: x.id, label: x.name_en })) }] : [])],
    submit: (v) => post(`/members/${m.id}/offboard`, v),
  });

  return (
    <div className="space-y-5">
      <PageHeader title="Organisation" subtitle="Branches, receiving accounts, cash desks, staff access and approval limits"
        action={can("org", "create") && (
          <>
            {tab === "branches" && <Button onClick={() => ask({ title: "New branch", fields: [{ name: "code", label: "Branch code", hint: "Two to eight capital letters or digits. It becomes part of every number." }, ...BRANCH], submit: (v) => post("/branches", v) })}>{tr("New branch")}</Button>}
            {tab === "accounts" && <Button onClick={() => ask({
              title: "Change receiving account", text: "New KHQR requests of the branch stop until another person has approved the account.", button: "Send for review",
              fields: [{ name: "branch_id", label: "Branch", type: "select", options: branchOptions }, { name: "currency", label: "Currency", type: "select", options: CURRENCIES }, { name: "bank_name", label: "Bank" }, { name: "account_name", label: "Account name" },
                { name: "account_no", label: "Account number" }, { name: "khqr_id", label: "KHQR ID", hint: "For example name@bank" }],
              submit: (v) => post("/receiving-accounts", v),
            })}>{tr("Change receiving account")}</Button>}
            {tab === "desks" && <Button onClick={() => ask({ title: "New cash desk", fields: [{ name: "branch_id", label: "Branch", type: "select", options: branchOptions }, { name: "code", label: "Desk code" }, { name: "name", label: "Name", wide: true }], submit: (v) => post("/terminals", v) })}>{tr("New cash desk")}</Button>}
          </>
        )} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "branches", label: "Branches" }, { id: "accounts", label: "Receiving accounts" }, { id: "desks", label: "Cash desks" }, { id: "staff", label: "Staff access" }, { id: "limits", label: "Approval limits" }, { id: "policy", label: "Policy" }]} />
      {note && <Notice tone="success">{note}</Notice>}

      {tab === "branches" && <DataList path="/branches" turn={turn} columns={[
        { label: "Code", render: (b) => <Code>{b.code}</Code> }, { label: "Name", render: (b) => <Name row={b} /> }, { label: "Address", render: (b) => <span className="khmer-safe">{(lang === "km" && b.address_km) || b.address}</span> },
        { label: "Phone", render: (b) => <span className="whitespace-nowrap">{b.phone}</span> }, { label: "Sales", render: (b) => <><Status value={b.status} />{b.suspension_reason && <span className="mt-1 block text-xs text-muted-foreground">{b.suspension_reason}</span>}</> },
        { label: "", render: (b) => (
          <Acts>
            {can("org", "update") && <Act label="Edit" onClick={() => ask({ title: "Edit branch", fields: BRANCH, initial: b, submit: (v) => patch(`/branches/${b.id}`, { ...v, row_version: b.row_version }) })} />}
            {can("org", "process") && (b.status === "ACTIVE" ? <Act label="Suspend sales" onClick={() => reason("Suspend sales", `/branches/${b.id}/suspend`, true)} /> : <Act label="Resume sales" tone="primary" onClick={() => reason("Resume sales", `/branches/${b.id}/activate`)} />)}
          </Acts>) },
      ]} />}

      {tab === "accounts" && <DataList path="/receiving-accounts" turn={turn} columns={[
        { label: "Branch", render: (a) => <Code>{a.branch_code}</Code> }, { label: "Currency", render: (a) => a.currency }, { label: "Version", right: true, render: (a) => a.version }, { label: "Bank", render: (a) => a.bank_name },
        { label: "Account", render: (a) => <span className="whitespace-nowrap">{a.account_name}<span className="block font-mono text-xs text-muted-foreground">{a.account_no} · {a.khqr_id}</span></span> }, { label: "Status", render: (a) => <Status value={a.status} /> },
        { label: "", render: (a) => a.status === "PENDING" && a.created_by !== user?.id && (
          <Acts>{can("org", "approve") && <Act label="Approve" tone="primary" onClick={() => reason("Approve account", `/receiving-accounts/${a.id}/approve`)} />}{can("org", "reject") && <Act label="Reject" onClick={() => reason("Reject account", `/receiving-accounts/${a.id}/reject`, true)} />}</Acts>) },
      ]} />}

      {tab === "desks" && <DataList path="/terminals" turn={turn} columns={[
        { label: "Branch", render: (t) => <Code>{t.branch_code}</Code> }, { label: "Desk", render: (t) => <><Code>{t.code}</Code> {t.name}</> },
        { label: "Paired device", render: (t) => t.device_label ? <span>{t.device_label} {t.this_device && <Badge tone="emerald">This device</Badge>}</span> : <span className="text-muted-foreground">{tr("None")}</span> },
        { label: "", render: (t) => can("org", "process") && !t.this_device && <Acts><Act label="Pair this device" onClick={() => pair(t)} /></Acts> },
      ]} />}

      {tab === "staff" && <Staff turn={turn} render={(m, all) => (
        <Acts>
          {can("org", "update") && m.is_active && m.id !== user?.id && <Act label="Give branch" onClick={() => ask({
            title: "Give branch", text: "Leave the branch empty for all branches. The last day itself is no longer included.",
            fields: [{ name: "branch_id", label: "Branch", type: "select", options: branchOptions, optional: true }, { name: "starts_on", label: "First day", type: "date" }, { name: "ends_on", label: "Last day", type: "date", optional: true }],
            initial: { starts_on: todayPlus(0) }, submit: (v) => post("/grants", { ...v, user_id: m.id }) })} />}
          {can("org", "update") && m.is_active && m.id !== user?.id && <Act label="End employment" onClick={() => offboard(m, all)} />}
        </Acts>)} revoke={can("org", "update") ? (g) => reason("Take branch away", `/grants/${g.id}/revoke`, true) : undefined} />}

      {tab === "limits" && <DataList path="/approval-limits" turn={turn} columns={[
        { label: "Role", render: (l) => tr(l.role_name) }, { label: "Currency", render: (l) => l.currency }, { label: "Largest financed amount", right: true, render: (l) => <Money value={l.max_amount} currency={l.currency} /> },
        { label: "", render: (l) => can("org", "approve") && l.role_code !== user?.role_code && <Acts><Act label="Change" onClick={() => ask({ title: "Change limit", fields: [{ name: "max_amount", label: "Largest financed amount", type: "money" }], initial: l,
          submit: (v) => put("/approval-limits", { ...v, role_code: l.role_code, currency: l.currency }) })} /></Acts> },
      ]} />}

      {tab === "policy" && <Policy turn={turn} edit={can("org", "approve") ? (p) => ask({
        title: "Change policy", fields: [
          { name: "charge_plans_enabled", label: "Allow plans with a term charge", type: "check" }, { name: "template_approved", label: "The agreement template is approved for live use", type: "check" },
          { name: "review_reference", label: "Reference of the legal and finance review", wide: true, optional: true, hint: "Needed for the two switches above" },
          { name: "hold_minutes", label: "Unit reservation in minutes", type: "number" }, { name: "approval_valid_hours", label: "Approval valid for hours", type: "number" }, REASON],
        initial: p, submit: (v) => put("/policy", { ...v, hold_minutes: Number(v.hold_minutes), approval_valid_hours: Number(v.approval_valid_hours), review_reference: v.review_reference ?? "" }) }) : undefined} />}
      {node}
    </div>
  );
}

function Staff({ turn, render, revoke }: { turn: number; render: (m: Row, all: Row[]) => React.ReactNode; revoke?: (g: Row) => void }) {
  const { tr } = useAuth();
  const { data } = useLoad(() => apiFetch<Row[]>("/members"), [turn]);
  return <DataList path="/members" turn={turn} columns={[
    { label: "Name", render: (m) => <Name row={m} /> }, { label: "Role", render: (m) => <span className="khmer-safe">{tr(m.role_name_en)}</span> },
    { label: "Account", render: (m) => <span className="flex flex-wrap gap-1"><Status value={m.is_active ? "ACTIVE" : "INACTIVE"} />{!m.mfa_enabled && <Badge>One-step sign-in</Badge>}{!m.identity_known && <Badge>No ID on file</Badge>}</span> },
    { label: "Branches", render: (m) => <span className="flex flex-wrap gap-1.5">{(m.grants as Row[]).filter((g) => ["ACTIVE", "PLANNED"].includes(g.status)).map((g) => (
      <span key={g.id} className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-border bg-secondary px-2 py-0.5 text-xs">
        {g.branch_code === "ALL" ? tr("All branches") : g.branch_code} {(g.status === "PLANNED" || g.ends_on) && <span className="text-muted-foreground"><Day value={g.starts_on} />{g.ends_on && <> – <Day value={g.ends_on} /></>}</span>}
        {revoke && <button type="button" aria-label={tr("Take branch away")} className="cursor-pointer px-1 text-muted-foreground hover:text-danger" onClick={() => revoke(g)}>×</button>}
      </span>))}</span> },
    { label: "", render: (m) => render(m, data ?? []) },
  ]} />;
}

function Policy({ turn, edit }: { turn: number; edit?: (p: Row) => void }) {
  const { tr } = useAuth();
  const { data: p, error } = useLoad(() => apiFetch<Row>("/policy"), [turn]);
  if (!p) return error ? <Notice tone="danger">{error}</Notice> : null;
  const line = (label: string, value: React.ReactNode) => <div className="flex items-center justify-between gap-4 py-3 text-sm khmer-safe"><span>{tr(label)}</span><span className="text-right font-medium">{value}</span></div>;
  const flag = (on: boolean) => <Badge tone={on ? "emerald" : "slate"}>{on ? "On" : "Off"}</Badge>;
  return (
    <Card className="max-w-3xl divide-y divide-border px-5 py-2">
      {line("Allow plans with a term charge", flag(p.charge_plans_enabled))}
      {line("The agreement template is approved for live use", flag(p.template_approved))}
      {line("Reference of the legal and finance review", p.review_reference || "-")}
      {line("Unit reservation in minutes", p.hold_minutes)}
      {line("Approval valid for hours", p.approval_valid_hours)}
      {line("Late charges", <Badge>Off</Badge>)}
      {edit && <div className="py-3 text-right"><Button variant="outline" onClick={() => edit(p)}>{tr("Change policy")}</Button></div>}
    </Card>
  );
}
