"use client";
import React, { useCallback, useEffect, useState } from "react";
import { usePortal } from "@/components/portal-shell";
import { setWebTokens, webDownload, webFetch } from "@/lib/api";
import { formatMoney } from "@/lib/i18n";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Row = Record<string, any>;

export default function CustomerSelfServicePortal() {
  const { tr, signedIn } = usePortal();
  const [tab, setTab] = useState("dashboard");
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");

  const [actForm, setActForm] = useState({ phone: "", challenge_code: "", password: "", language: "en" });
  const [dash, setDash] = useState<Row | null>(null);
  const [selectedContract, setSelectedContract] = useState("");
  const [sched, setSched] = useState<Row | null>(null);
  const [prefs, setPrefs] = useState<Row | null>(null);
  const [tickets, setTickets] = useState<Row[]>([]);
  const [khqr, setKhqr] = useState<Row | null>(null);
  const [supForm, setSupForm] = useState({ request_type: "PAYMENT_INQUIRY", message: "" });

  const loadAll = useCallback(async () => {
    if (!signedIn) return;
    try {
      const [d, p, t] = await Promise.all([
        webFetch<Row>("/portal/dashboard"),
        webFetch<Row>("/portal/preferences"),
        webFetch<Row[]>("/portal/requests"),
      ]);
      setDash(d); setPrefs(p); setTickets(t);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }, [signedIn]);

  useEffect(() => { loadAll(); }, [loadAll]);

  useEffect(() => {
    if (signedIn && selectedContract) {
      webFetch<Row>(`/portal/contracts/${selectedContract}/schedule`).then(setSched).catch((e) => setErr(e.message));
    }
  }, [signedIn, selectedContract]);

  const run = async (fn: () => Promise<unknown>, okMsg: string) => {
    setErr(""); setNote("");
    try { await fn(); setNote(okMsg); await loadAll(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  if (!signedIn) {
    return (
      <div className="mx-auto max-w-md space-y-4 py-6">
        <h1 className="text-xl font-bold khmer-safe">{tr("Customer Portal Activation")}</h1>
        <p className="text-sm text-muted-foreground khmer-safe">{tr("Activate your self-service portal using the single-use enrollment code from your branch.")}</p>
        {err && <div className="rounded-lg border border-danger/30 bg-danger-soft p-3 text-sm text-danger">{err}</div>}
        <div className="space-y-3 rounded-xl border border-border bg-card p-5">
          <input className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" placeholder={tr("Registered phone number")} value={actForm.phone} onChange={(e) => setActForm({ ...actForm, phone: e.target.value })} />
          <input className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" placeholder={tr("Single-use enrollment code")} value={actForm.challenge_code} onChange={(e) => setActForm({ ...actForm, challenge_code: e.target.value })} />
          <input type="password" className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" placeholder={tr("Create strong password")} value={actForm.password} onChange={(e) => setActForm({ ...actForm, password: e.target.value })} />
          <button type="button" onClick={() => run(async () => {
            const res = await webFetch<Row>("/portal/activate", { method: "POST", body: JSON.stringify(actForm) });
            setWebTokens(res.access_token, res.refresh_token);
            window.location.reload();
          }, "Activated")} className="w-full rounded-lg bg-primary py-2 text-sm font-medium text-primary-foreground khmer-safe">
            {tr("Activate Portal")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {note && <div className="rounded-lg border border-success/30 bg-success-soft p-3 text-sm text-success">{note}</div>}
      {err && <div className="rounded-lg border border-danger/30 bg-danger-soft p-3 text-sm text-danger">{err}</div>}

      <div className="flex gap-2 border-b border-border">
        {[["dashboard", "Overview"], ["schedule", "Schedule"], ["preferences", "Preferences & Telegram"], ["support", "Support"]].map(([id, label]) => (
          <button key={id} type="button" onClick={() => setTab(id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium khmer-safe ${tab === id ? "border-primary text-foreground" : "border-transparent text-muted-foreground"}`}>
            {tr(label)}
          </button>
        ))}
      </div>

      {tab === "dashboard" && (
        <div className="space-y-4">
          <p className="text-xs text-muted-foreground khmer-safe">{tr("Amount due today is separate from a full early payoff quote.")}</p>
          {(dash?.contracts ?? []).map((c: Row) => (
            <div key={c.contract_id} className="space-y-3 rounded-xl border border-border bg-card p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-sm font-semibold">{c.contract_no} · {c.status}</span>
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={() => { setSelectedContract(c.contract_id); setTab("schedule"); }} className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:bg-accent khmer-safe">{tr("View schedule")}</button>
                  <button type="button" onClick={() => run(async () => {
                    const dl = await webFetch<Row>("/portal/downloads", { method: "POST", body: JSON.stringify({ doc_type: "CONTRACT", doc_id: c.contract_id }) });
                    await webDownload(`/portal/downloads/${dl.token}`, `${c.contract_no}.pdf`);
                  }, "Downloaded")} className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:bg-accent khmer-safe">{tr("Download contract")}</button>
                  {c.status === "ACTIVE" && (
                    <button type="button" onClick={() => run(async () => {
                      const r = await webFetch<Row>(`/portal/contracts/${c.contract_id}/pay`, { method: "POST", body: JSON.stringify({}) });
                      setKhqr(r);
                    }, "KHQR intent created")} className="rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground khmer-safe">{tr("Pay by KHQR")}</button>
                  )}
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <div><p className="text-xs text-muted-foreground khmer-safe">{tr("Next payment due")}</p><p className="text-lg font-semibold tabular-nums">{formatMoney(c.next_payment_due, c.currency)}</p></div>
                <div><p className="text-xs text-muted-foreground khmer-safe">{tr("Outstanding principal")}</p><p className="text-lg font-semibold tabular-nums">{formatMoney(c.outstanding_principal, c.currency)}</p></div>
                <div><p className="text-xs text-muted-foreground khmer-safe">{tr("Contractual balance")}</p><p className="text-lg font-semibold tabular-nums">{formatMoney(c.contractual_balance, c.currency)}</p></div>
                <div><p className="text-xs text-muted-foreground khmer-safe">{tr("Unapplied credit")}</p><p className="text-lg font-semibold tabular-nums">{formatMoney(c.unapplied_credit, c.currency)}</p></div>
              </div>
            </div>
          ))}
          {khqr && (
            <div className="rounded-xl border border-info/30 bg-info-soft p-4 text-sm text-info">
              KHQR: <span className="font-mono font-semibold">{khqr.reference}</span> · {formatMoney(khqr.amount, khqr.currency)}
            </div>
          )}
        </div>
      )}

      {tab === "schedule" && (
        <div className="overflow-x-auto rounded-xl border border-border bg-card p-4">
          {!selectedContract ? <p className="text-sm text-muted-foreground khmer-safe">{tr("Select an agreement from Overview to inspect its schedule.")}</p> : (
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs text-muted-foreground">
                  <th className="py-2">#</th><th className="py-2">{tr("Due date")}</th><th className="py-2">{tr("Effective date")}</th>
                  <th className="py-2 text-right">{tr("Amount")}</th><th className="py-2 text-right">{tr("Paid")}</th>
                  <th className="py-2 text-right">{tr("Remaining")}</th><th className="py-2">{tr("Status")}</th>
                </tr>
              </thead>
              <tbody>
                {(sched?.rows ?? []).map((r: Row) => (
                  <tr key={r.ordinal} className="border-b border-border/50">
                    <td className="py-2 tabular-nums">{r.ordinal}</td>
                    <td className="py-2 tabular-nums">{r.due_date}</td>
                    <td className="py-2 tabular-nums">{r.effective_date}</td>
                    <td className="py-2 text-right tabular-nums">{formatMoney(r.amount, sched?.currency)}</td>
                    <td className="py-2 text-right tabular-nums">{formatMoney(r.paid, sched?.currency)}</td>
                    <td className="py-2 text-right tabular-nums">{formatMoney(r.remaining, sched?.currency)}</td>
                    <td className="py-2">{r.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "preferences" && prefs && (
        <div className="max-w-lg space-y-4 rounded-xl border border-border bg-card p-5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium khmer-safe">{tr("Payment reminders")}</span>
            <button type="button" onClick={() => run(() => webFetch("/portal/preferences", { method: "PATCH", body: JSON.stringify({ allow_reminders: !prefs.allow_reminders }) }), "Updated")} className="rounded-lg border border-border px-3 py-1.5 text-xs khmer-safe">
              {prefs.allow_reminders ? tr("Enabled") : tr("Disabled")}
            </button>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium khmer-safe">{tr("Telegram notifications")}</span>
            {prefs.telegram_linked ? (
              <button type="button" onClick={() => run(() => webFetch("/portal/telegram/unlink", { method: "POST", body: "{}" }), "Unlinked")} className="rounded-lg border border-border px-3 py-1.5 text-xs khmer-safe">{tr("Unlink Telegram")}</button>
            ) : <span className="text-xs text-muted-foreground khmer-safe">{tr("Not linked")}</span>}
          </div>
        </div>
      )}

      {tab === "support" && (
        <div className="space-y-4">
          <div className="max-w-lg space-y-3 rounded-xl border border-border bg-card p-5">
            <select className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" value={supForm.request_type} onChange={(e) => setSupForm({ ...supForm, request_type: e.target.value })}>
              <option value="PAYMENT_INQUIRY">{tr("Payment inquiry")}</option>
              <option value="CORRECTION">{tr("Correction request")}</option>
              <option value="PAYOFF_REQUEST">{tr("Early payoff request")}</option>
              <option value="OTHER">{tr("Other")}</option>
            </select>
            <input className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" placeholder={tr("Describe your request")} value={supForm.message} onChange={(e) => setSupForm({ ...supForm, message: e.target.value })} />
            <button type="button" onClick={() => run(async () => {
              await webFetch("/portal/requests", { method: "POST", body: JSON.stringify(supForm) });
              setSupForm({ ...supForm, message: "" });
            }, "Submitted")} className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground khmer-safe">{tr("Submit Request")}</button>
          </div>
          <div className="overflow-x-auto rounded-xl border border-border bg-card p-4">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs text-muted-foreground">
                  <th className="py-2">{tr("Ticket")}</th><th className="py-2">{tr("Type")}</th><th className="py-2">{tr("Message")}</th><th className="py-2">{tr("Status")}</th>
                </tr>
              </thead>
              <tbody>
                {tickets.map((t) => (
                  <tr key={t.id} className="border-b border-border/50">
                    <td className="py-2 font-mono text-xs">{t.ticket_no}</td>
                    <td className="py-2">{t.request_type}</td>
                    <td className="py-2">{t.message}</td>
                    <td className="py-2">{t.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
