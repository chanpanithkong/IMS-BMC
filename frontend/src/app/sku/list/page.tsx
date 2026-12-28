"use client";
import React, { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { Act, Acts, Code, DataList, type Dialog, type Field, Moment, Money, Name, REASON, type Row, Status, Tabs, useDialog, useStatusFilter } from "@/components/kit";
import { Button, PageHeader } from "@/components/ui";
import { apiFetchPage } from "@/lib/api";
import { CURRENCIES, patch, post } from "@/lib/ims";

const PRODUCT: Field[] = [{ name: "sku", label: "SKU", hint: "Capital letters, digits, dot and dash" }, { name: "category", label: "Category" }, { name: "name_en", label: "Name (English)" }, { name: "name_km", label: "Name (Khmer)", optional: true }, { name: "warranty_months", label: "Warranty in months", type: "number" }];

async function findProducts(q: string) {
  const { data } = await apiFetchPage<Row>(`/products?page_size=8&q=${encodeURIComponent(q)}`);
  return data.map((p) => ({ value: p.id as string, label: `${p.sku}  ${p.name_en}` }));
}

function Products() {
  const { tr, ts, can } = useAuth();
  const params = useSearchParams();
  const [tab, setTab] = useState(params.get("tab") ?? "products");
  const [turn, setTurn] = useState(0);
  const { open, node } = useDialog();
  const ask = (d: Dialog) => open({ done: () => setTurn((n) => n + 1), ...d });
  const states = useStatusFilter("All statuses", ["DRAFT", "ACTIVE", "INACTIVE"]);
  const unitStates = useStatusFilter("All statuses", ["AVAILABLE", "HELD", "CONTRACTED", "DELIVERED", "DAMAGED", "BLOCKED"]);
  const priceStates = useStatusFilter("All statuses", ["PENDING", "APPROVED", "SUPERSEDED", "REJECTED"]);
  const conditions = ["NEW", "OPENED", "USED", "DAMAGED"].map((v) => ({ value: v, label: ts(v) }));
  const price = (p?: Row) => ask({
    title: "New price", text: "The price is used after another person has approved it. Open quotes with the old price can then no longer be used.", button: "Send for review",
    fields: [...(p ? [] : [{ name: "product_id", label: "Product", type: "pick" as const, find: findProducts }]), { name: "currency", label: "Currency", type: "select", options: CURRENCIES }, { name: "amount", label: "Cash price", type: "money" }, { name: "discount", label: "Discount", type: "money" }],
    initial: { discount: "0" }, submit: (v) => post("/price-versions", { ...v, product_id: p?.id ?? v.product_id }) });

  return (
    <div className="space-y-5">
      <PageHeader title="Products & units" subtitle="Catalogue, cash prices, serial numbers and reservations" action={can("products", "create") && (
        tab === "products" ? <Button onClick={() => ask({ title: "New product", fields: PRODUCT, initial: { warranty_months: 12 }, submit: (v) => post("/products", { ...v, warranty_months: Number(v.warranty_months) }) })}>{tr("New product")}</Button>
        : tab === "units" ? <Button onClick={() => ask({ title: "Register unit", fields: [{ name: "product_id", label: "Product", type: "pick", find: findProducts }, { name: "serial", label: "Serial number" }, { name: "condition", label: "Condition", type: "select", options: conditions }, { name: "note", label: "Note", optional: true, wide: true }], submit: (v) => post("/assets", v) })}>{tr("Register unit")}</Button>
        : <Button onClick={() => price()}>{tr("New price")}</Button>)} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "products", label: "Products" }, { id: "units", label: "Units" }, { id: "prices", label: "Prices" }]} />
      {tab === "products" && <DataList path="/products" turn={turn} search="Search SKU, name or category..." filters={[states]} columns={[
        { label: "SKU", render: (p) => <Code>{p.sku}</Code> }, { label: "Name", render: (p) => <Name row={p} /> }, { label: "Category", render: (p) => tr(p.category) }, { label: "Available", right: true, render: (p) => <span className="tabular-nums">{p.available} / {p.in_stock}</span> },
        { label: "Net price", right: true, render: (p) => p.prices.length ? (p.prices as Row[]).map((x) => <span key={x.id} className="block"><Money value={x.net} currency={x.currency} />{Number(x.discount) > 0 && <span className="ml-1.5 text-xs text-muted-foreground line-through"><Money value={x.amount} currency={x.currency} /></span>}</span>) : "-" },
        { label: "Status", render: (p) => <Status value={p.status} /> },
        { label: "", render: (p) => <Acts>
          {can("products", "create") && <Act label="New price" onClick={() => price(p)} />}
          {can("products", "update") && <><Act label="Edit" onClick={() => ask({ title: "Edit product", fields: PRODUCT.slice(1), initial: p, submit: (v) => patch(`/products/${p.id}`, { ...v, sku: p.sku, unit: p.unit, branch_ids: p.branch_ids, warranty_months: Number(v.warranty_months), row_version: p.row_version }) })} />
            {p.status === "ACTIVE" ? <Act label="Stop selling" onClick={() => ask({ title: "Stop selling", danger: true, button: "Stop selling", submit: () => post(`/products/${p.id}/retire`) })} /> : <Act label="Sell" tone="primary" onClick={() => ask({ title: "Sell this product", button: "Sell", submit: () => post(`/products/${p.id}/publish`) })} />}</>}
        </Acts> },
      ]} />}
      {tab === "units" && <DataList path="/assets" turn={turn} search="Search serial number or product..." filters={[unitStates]} columns={[
        { label: "Serial number", render: (a) => <Code>{a.serial}</Code> }, { label: "Product", render: (a) => <Name row={a} field="product_name" /> }, { label: "Branch", render: (a) => a.branch_code }, { label: "Condition", render: (a) => ts(a.condition) },
        { label: "Status", render: (a) => <><Status value={a.status} />{a.hold?.expires_at && <span className="mt-1 block text-xs text-muted-foreground khmer-safe">{tr("until")} <Moment value={a.hold.expires_at} /></span>}</> },
        { label: "", render: (a) => <Acts>
          {can("products", "process") && a.hold && !a.hold.contracted && <Act label="Release" onClick={() => ask({ title: "Release unit", button: "Release", fields: [REASON], submit: (v) => post(`/asset-holds/${a.hold.id}/release`, v) })} />}
          {can("contracts", "create") && a.hold && !a.hold.contracted && <Act label="Extend" onClick={() => ask({ title: "Extend reservation", fields: [{ name: "minutes", label: "Minutes from now", type: "number" }, REASON], initial: { minutes: 120 }, submit: (v) => post(`/asset-holds/${a.hold.id}/extend`, { ...v, minutes: Number(v.minutes) }) })} />}
          {can("products", "update") && ["AVAILABLE", "DAMAGED", "BLOCKED"].includes(a.status) && <Act label="Change status" onClick={() => ask({ title: "Change status", fields: [{ name: "status", label: "Status", type: "select", options: ["AVAILABLE", "DAMAGED", "BLOCKED"].filter((s) => s !== a.status).map((v) => ({ value: v, label: ts(v) })) }, REASON], submit: (v) => post(`/assets/${a.id}/state`, v) })} />}
        </Acts> },
      ]} />}
      {tab === "prices" && <DataList path="/price-versions" turn={turn} filters={[priceStates]} initial={{ status: params.get("status") ?? "" }} columns={[
        { label: "SKU", render: (p) => <Code>{p.sku}</Code> }, { label: "Name", render: (p) => <Name row={p} /> }, { label: "Version", right: true, render: (p) => p.version }, { label: "Cash price", right: true, render: (p) => <Money value={p.amount} currency={p.currency} /> },
        { label: "Discount", right: true, render: (p) => <Money value={p.discount} currency={p.currency} /> }, { label: "Net price", right: true, render: (p) => <Money value={p.net} currency={p.currency} className="font-medium" /> }, { label: "Status", render: (p) => <Status value={p.status} /> },
        { label: "", render: (p) => p.status === "PENDING" && can("products", "approve") && <Acts><Act label="Approve" tone="primary" onClick={() => ask({ title: "Approve price", button: "Approve", submit: () => post(`/price-versions/${p.id}/approve`) })} /><Act label="Reject" onClick={() => ask({ title: "Reject price", danger: true, button: "Reject", submit: () => post(`/price-versions/${p.id}/approve?accept=false`) })} /></Acts> },
      ]} />}
      {node}
    </div>
  );
}

export default function ProductsPage() {
  return <Suspense fallback={null}><Products /></Suspense>;
}
