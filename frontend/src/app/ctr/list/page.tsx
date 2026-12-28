"use client";
import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { DataList, LinkCode, Money, Name, Status, useStatusFilter } from "@/components/kit";
import { PageHeader } from "@/components/ui";

function Agreements() {
  const { tr } = useAuth();
  const params = useSearchParams();
  const states = useStatusFilter("All statuses", ["ISSUED", "SIGNED", "ACTIVE", "SETTLED", "CANCELLED"]);
  return (
    <div className="space-y-5">
      <PageHeader title="Agreements" subtitle="Signature, deposit, delivery and repayment" />
      <DataList path="/contracts" search="Search agreement, customer, phone or serial number..." filters={[states, { key: "overdue", label: "On time and late", options: [{ value: "true", label: tr("Only overdue") }] }]} initial={{ q: params.get("q") ?? "", status: params.get("status") ?? "" }} columns={[
        { label: "Agreement", render: (c) => <LinkCode href={`/ctr/detail/${c.id}`}>{c.contract_no}</LinkCode> }, { label: "Customer", render: (c) => <Name row={c} field="customer_name" /> }, { label: "Product", render: (c) => <Name row={c} field="product_name" /> },
        { label: "Financed amount", right: true, render: (c) => <Money value={c.principal} currency={c.currency} /> }, { label: "Overdue amount", right: true, render: (c) => <Money value={c.overdue_amount} currency={c.currency} className={c.days_past_due ? "font-medium text-danger" : "text-muted-foreground"} /> },
        { label: "Days late", right: true, render: (c) => c.days_past_due || "-" }, { label: "Status", render: (c) => <Status value={c.status} /> },
      ]} />
    </div>
  );
}

export default function AgreementsPage() {
  return <Suspense fallback={null}><Agreements /></Suspense>;
}
