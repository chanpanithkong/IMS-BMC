"use client";
import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { DataList, LinkCode, Moment, Money, Name, Status, useStatusFilter } from "@/components/kit";
import { PageHeader } from "@/components/ui";

function Applications() {
  const { tr } = useAuth();
  const params = useSearchParams();
  const states = useStatusFilter("All statuses", ["DRAFT", "SUBMITTED", "CHANGES_REQUESTED", "APPROVED", "REJECTED", "CONTRACTED", "WITHDRAWN"]);
  return (
    <div className="space-y-5">
      <PageHeader title="Applications" subtitle="Every decision is made by a person, with a reason" />
      <DataList path="/applications" search="Search application number or customer..." filters={[states, { key: "mine", label: "All reviewers", options: [{ value: "true", label: tr("My reviews") }] }]} initial={{ q: params.get("q") ?? "", status: params.get("status") ?? "" }} columns={[
        { label: "Application", render: (a) => <LinkCode href={`/app/detail/${a.id}`}>{a.application_no}</LinkCode> }, { label: "Customer", render: (a) => <Name row={a} field="customer_name" /> }, { label: "Product", render: (a) => <Name row={a} field="product_name" /> },
        { label: "Financed amount", right: true, render: (a) => <Money value={a.principal} currency={a.currency} /> }, { label: "Installments", right: true, render: (a) => a.term_count }, { label: "Submitted", render: (a) => <Moment value={a.submitted_at} /> }, { label: "Status", render: (a) => <Status value={a.status} /> },
      ]} />
    </div>
  );
}

export default function ApplicationsPage() {
  return <Suspense fallback={null}><Applications /></Suspense>;
}
