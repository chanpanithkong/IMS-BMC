"use client";
import React, { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { DataList, LinkCode, Moment, Name, type Row, Status, useDialog, useStatusFilter } from "@/components/kit";
import { Button, PageHeader } from "@/components/ui";
import { useCustomerFields } from "@/lib/customer-fields";
import { post } from "@/lib/ims";

function Customers() {
  const { tr, can } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const { open, node } = useDialog();
  const fields = useCustomerFields();
  const status = useStatusFilter("All statuses", ["UNVERIFIED", "VERIFIED", "DUPLICATE"]);
  const create = React.useCallback(() => open({
    title: "New customer", fields: [...fields.slice(0, 5), { name: "phone", label: "Phone", hint: "For example 012345678" }, ...fields.slice(5)],
    submit: (v) => post("/customers", v), done: (c) => router.push(`/cus/detail/${(c as Row).id}`),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [open, router]);
  React.useEffect(() => { if (params.get("create") === "1" && can("customers", "create")) create(); }, [params, can, create]);
  return (
    <div className="space-y-5">
      <PageHeader title="Customers" subtitle="Registration, identity check and history" action={can("customers", "create") && <Button onClick={create}>{tr("New customer")}</Button>} />
      <DataList path="/customers" search="Search name, number, phone or full identity number..." filters={[status]} initial={{ q: params.get("q") ?? "", status: params.get("status") ?? "" }} columns={[
        { label: "Number", render: (c) => <LinkCode href={`/cus/detail/${c.id}`}>{c.customer_no}</LinkCode> }, { label: "Name", render: (c) => <Name row={c} /> },
        { label: "Identity number", render: (c) => <span className="font-mono text-xs">{c.id_number ?? "-"}</span> }, { label: "Status", render: (c) => <Status value={c.status} /> }, { label: "Registered", render: (c) => <Moment value={c.created_at} /> },
      ]} />
      {node}
    </div>
  );
}

export default function CustomersPage() {
  return <Suspense fallback={null}><Customers /></Suspense>;
}
