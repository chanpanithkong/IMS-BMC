"use client";
import React from "react";
import Link from "next/link";
import { Building2, Coins, Package } from "lucide-react";
import { usePortal } from "@/components/portal-shell";
import { formatMoney } from "@/lib/i18n";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Item = Record<string, any>;

export default function StorefrontPage() {
  const { tr, lang, storefront } = usePortal();
  const products: Item[] = storefront?.products ?? [];
  const plans: Item[] = storefront?.plans ?? [];
  const branches: Item[] = storefront?.branches ?? [];

  return (
    <div className="space-y-8">
      <section className="rounded-2xl border border-border bg-card p-6 md:p-8">
        <h1 className="text-2xl font-bold tracking-tight md:text-3xl khmer-safe">{tr("Transparent Installment Plans")}</h1>
        <p className="mt-2 max-w-2xl text-sm text-muted-foreground khmer-safe">
          {tr("Browse approved products, clear installment plans, and manage your active agreements online.")}
        </p>
        <div className="mt-5">
          <Link href="/portal" className="inline-flex h-10 items-center rounded-lg bg-primary px-5 text-sm font-medium text-primary-foreground hover:opacity-90 khmer-safe">
            {tr("Open My Portal")}
          </Link>
        </div>
      </section>

      <section className="space-y-4">
        <h2 className="flex items-center gap-2 text-lg font-semibold khmer-safe"><Package className="h-5 w-5 text-primary" /> {tr("Available Products")}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {products.map((p) => (
            <div key={p.id} className="rounded-xl border border-border bg-card p-4">
              <p className="font-mono text-xs text-muted-foreground">{p.sku}</p>
              <p className="mt-1 font-semibold khmer-safe">{lang === "km" && p.name_km ? p.name_km : p.name_en}</p>
              <p className="text-xs text-muted-foreground khmer-safe">{p.category} · {tr("Warranty")}: {p.warranty_months} {tr("months")}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {(p.prices ?? []).map((pr: Item) => (
                  <span key={pr.currency} className="rounded-md bg-accent px-2.5 py-1 text-xs font-semibold tabular-nums">
                    {formatMoney(pr.net_price, pr.currency)}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-4">
        <h2 className="flex items-center gap-2 text-lg font-semibold khmer-safe"><Coins className="h-5 w-5 text-primary" /> {tr("Approved Installment Plans")}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {plans.map((pl) => (
            <div key={`${pl.code}-${pl.currency}`} className="rounded-xl border border-border bg-card p-4">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold">{pl.code}</span>
                <span className="rounded bg-accent px-2 py-0.5 text-xs font-medium">{pl.currency} · {pl.method}</span>
              </div>
              <p className="mt-1 font-medium khmer-safe">{lang === "km" && pl.name_km ? pl.name_km : pl.name_en}</p>
              <p className="mt-2 text-xs text-muted-foreground khmer-safe">
                {tr("Tenors")}: {(pl.tenors ?? []).join(", ")} · {tr("Min deposit")}: {pl.min_deposit_pct}%
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-4">
        <h2 className="flex items-center gap-2 text-lg font-semibold khmer-safe"><Building2 className="h-5 w-5 text-primary" /> {tr("Our Branches")}</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {branches.map((b) => (
            <div key={b.code} className="rounded-xl border border-border bg-card p-4">
              <p className="font-semibold khmer-safe">{b.code} — {lang === "km" && b.name_km ? b.name_km : b.name_en}</p>
              <p className="mt-1 text-xs text-muted-foreground khmer-safe">{b.address}</p>
              <p className="mt-1 text-xs font-medium">{b.phone}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
