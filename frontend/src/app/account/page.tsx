"use client";

import React, { useState } from "react";
import { KeyRound, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { apiFetch } from "@/lib/api";
import { Notice, type Row } from "@/components/kit";
import { post } from "@/lib/ims";
import { Badge, Button, Card, Input, PageHeader, Select } from "@/components/ui";

export default function AccountPage() {
  const { user, tr, lang, setLang } = useAuth();
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [msg, setMsg] = useState("");

  const change = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      await apiFetch("/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: cur, new_password: next }) });
      setCur("");
      setNext("");
      setMsg(tr("Password changed"));
    } catch (ex: unknown) {
      setMsg(ex instanceof Error ? ex.message : "Failed");
    }
  };

  if (!user) return null;
  return (
    <div className="space-y-5">
      <PageHeader title={tr("My Account")} subtitle={`${(lang === "km" && user.full_name_km) || user.full_name_en} · ${tr(user.role_name_en)}`} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="space-y-2 p-5 text-sm">
          <div><span className="text-muted-foreground">{tr("Username")}:</span> {user.username}</div>
          <div><span className="text-muted-foreground">{tr("E-mail")}:</span> {user.email}</div>
          <div><span className="text-muted-foreground">{tr("Phone")}:</span> {user.phone}</div>
          <label className="block pt-2 text-xs font-medium text-muted-foreground">
            {tr("Interface Language")}
            <Select value={lang} onChange={(e) => setLang(e.target.value as "en" | "km")}>
              <option value="en">English</option>
              <option value="km">ខ្មែរ</option>
            </Select>
          </label>
        </Card>
        <Card className="p-5">
          <form onSubmit={change} className="space-y-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold"><KeyRound className="size-4" /> {tr("Change Password")}</h2>
            <Input type="password" placeholder="Current password" value={cur} onChange={(e) => setCur(e.target.value)} required />
            <Input type="password" placeholder="New password (8+ chars, upper, lower, digit, symbol)" value={next} onChange={(e) => setNext(e.target.value)} required />
            {msg && <p className="text-xs">{msg}</p>}
            <Button type="submit" variant="secondary">{tr("Save")}</Button>
          </form>
        </Card>
        <TwoStep />
      </div>
    </div>
  );
}

/** NFR-014: approvals, account changes and refunds need this. */
function TwoStep() {
  const { user, tr, refreshProfile } = useAuth();
  const [setup, setSetup] = useState<Row | null>(null);
  const [value, setValue] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const on = Boolean(user?.mfa_enabled);
  const run = async (work: () => Promise<string>) => {
    try {
      const text = await work();
      setValue("");
      setMessage(text ? { ok: true, text } : null);
      await refreshProfile();
    } catch (e: unknown) {
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  };
  return (
    <Card className="space-y-3 p-5 lg:col-span-2">
      <h2 className="flex items-center gap-2 text-sm font-semibold khmer-safe"><ShieldCheck className="size-4" /> {tr("Two-step sign-in")} <Badge tone={on ? "emerald" : "amber"}>{on ? "On" : "Off"}</Badge></h2>
      <p className="text-sm text-muted-foreground khmer-safe">{tr("Needed to approve applications, prices, accounts and refunds. After the password you enter a code from an authenticator app on your phone.")}</p>
      {!on && !setup && <Button onClick={() => run(async () => { setSetup(await post("/auth/mfa/setup")); return ""; })}>{tr("Switch on")}</Button>}
      {!on && setup && (
        <form className="flex flex-wrap items-center gap-5" onSubmit={(e) => { e.preventDefault(); run(async () => { await post("/auth/mfa/enable", { code: value }); setSetup(null); return tr("Two-step sign-in is on."); }); }}>
          <div className="w-44 rounded-xl bg-white p-2 [&_svg]:h-auto [&_svg]:w-full" role="img" aria-label={tr("QR code for the authenticator app")} dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
          <div className="min-w-60 flex-1 space-y-3 text-sm khmer-safe">
            <p>{tr("Scan this code with the app, or type the key by hand:")} <span className="break-all font-mono text-xs">{setup.secret}</span></p>
            <Input inputMode="numeric" autoComplete="one-time-code" placeholder="Authenticator Code (6 digits)" value={value} onChange={(e) => setValue(e.target.value)} required />
            <Button type="submit">{tr("Confirm code")}</Button>
          </div>
        </form>
      )}
      {on && (
        <form className="flex flex-wrap items-center gap-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await post("/auth/mfa/disable", { password: value }); return tr("Two-step sign-in is off."); }); }}>
          <Input className="max-w-64" type="password" autoComplete="current-password" placeholder="Current password" value={value} onChange={(e) => setValue(e.target.value)} required />
          <Button type="submit" variant="outline">{tr("Switch off")}</Button>
        </form>
      )}
      {message && <Notice tone={message.ok ? "success" : "danger"}>{message.text}</Notice>}
    </Card>
  );
}
