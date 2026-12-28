"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Activity, AlarmClock, Banknote, ClipboardList, Users } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { type Period, type PeriodReport, PerformanceCard, PeriodSwitch } from "@/components/performance-card";
import { money } from "@/components/kit";
import { apiFetch, formatUSD } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { NAV_GROUPS } from "@/lib/nav";
import { Card, PageHeader, StatCard } from "@/components/ui";

interface Kpi {
  key: string;
  label: string;
  value: number | string;
  format: "number" | "money";
  currency?: string;
  count?: number;
  href: string;
}

interface Summary {
  kpis: Kpi[];
  performance: PeriodReport | null;
  recent_activity: { action: string; entity_type: string; entity_id: string; created_at: string }[];
}

const RECORDS: Record<string, string> = {
  Customer: "Customer", CustomerContact: "Phone number", CustomerDocument: "Document", Quote: "Quote", Application: "Application", Contract: "Agreement", Delivery: "Delivery", Deposit: "Deposit", Payment: "Payment", Receipt: "Receipt", Intent: "KHQR request",
  GatewayEvent: "Bank transfer", Reversal: "Reversal", Refund: "Refund", Credit: "Credit", Shift: "Cash drawer", CashMove: "Cash movement", BankBatch: "Bank deposit", PeriodClose: "Signed day", Journal: "Journal", Product: "Product", Asset: "Unit", AssetHold: "Reservation",
  PriceVersion: "Price", Plan: "Plan", PlanVersion: "Plan version", Branch: "Branch", Terminal: "Cash desk", BranchGrant: "Staff access", ReceivingAccount: "Receiving account", ApprovalLimit: "Approval limit", SystemSetting: "Settings", User: "User", RolePermissions: "Permissions",
  ReportJob: "Report", CalendarDay: "Holiday", DuplicateFlag: "Duplicate", SandboxTransfer: "Test transfer", Access: "Access",
};

export default function DashboardPage() {
  const { can, lang, t, tr, ts } = useAuth();
  const router = useRouter();
  const allowed = can("dashboard");
  const [data, setData] = useState<Summary | null>(null);
  const [period, setPeriod] = useState<Period>("30d");
  const [err, setErr] = useState("");

  // Everybody arrives here after signing in; a role without the dashboard goes on to its first own page.
  useEffect(() => {
    if (allowed) return;
    const first = NAV_GROUPS.flatMap((g) => g.items).find((i) => can(i.module) && can(i.module, i.action));
    router.replace(first?.href ?? "/account");
  }, [allowed, can, router]);

  useEffect(() => {
    if (!allowed) return;
    let current = true; // a slow answer for an earlier period must not replace a newer one
    apiFetch<Summary>(`/dashboard/summary?period=${period}`)
      .then((d) => {
        if (!current) return;
        setData(d);
        setErr("");
      })
      .catch((e) => current && setErr(e.message));
    return () => {
      current = false;
    };
  }, [allowed, period]);

  if (!allowed) return null;

  return (
    <div className="space-y-5">
      <PageHeader title={t.nav.dashboard} subtitle={tr("Key figures of your branches")} action={<PeriodSwitch value={period} onChange={setPeriod} />} />
      {err && <Card className="p-4 text-sm text-rose-600">{err}</Card>}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {(data?.kpis ?? []).map((k) => (
          <Link key={k.key} href={k.href} className="rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <StatCard label={k.label} value={k.format === "money" ? money(String(k.value), k.currency ?? "USD") : Number(k.value).toLocaleString("en-US")} subvalue={k.count !== undefined ? tr("{count} agreements", { count: k.count }) : undefined}
              icon={k.key.startsWith("overdue") ? <AlarmClock className="size-4" /> : k.format === "money" ? <Banknote className="size-4" /> : k.key === "users" ? <Users className="size-4" /> : <ClipboardList className="size-4" />} accent={k.key.startsWith("overdue") && Number(k.value) > 0 ? "danger" : "emerald"} />
          </Link>
        ))}
      </div>
      {data?.performance && <div className="grid gap-5 xl:grid-cols-2">
        <PerformanceCard title="Payments received (USD)" report={{ ...data.performance }} measures={[{ key: "usd", label: "Received" }]} format={formatUSD} />
        <PerformanceCard title="Payments received (KHR)" report={{ ...data.performance, change_pct: null }} measures={[{ key: "khr", label: "Received" }]} format={(v) => `KHR\u00a0${Math.round(v).toLocaleString("en-US")}`} />
      </div>}
      <Card className="p-4">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold">
          <Activity className="size-4 text-primary" /> {tr("My recent work")}
        </h2>
        <ul className="divide-y divide-border text-sm">
          {(data?.recent_activity ?? []).map((a, i) => (
            <li key={i} className="flex items-center justify-between gap-3 py-2">
              <span>
                <b className="font-medium khmer-safe">{ts(a.action)}</b> · <span className="khmer-safe">{tr(RECORDS[a.entity_type] ?? a.entity_type)}</span>
              </span>
              <span className="text-xs text-muted-foreground tabular-nums whitespace-nowrap">{formatDateTime(a.created_at, lang)}</span>
            </li>
          ))}
          {data && data.recent_activity.length === 0 && <li className="py-6 text-center text-muted-foreground">{t.common.empty}</li>}
        </ul>
      </Card>
    </div>
  );
}
