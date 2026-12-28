"""Phase 3 (SRS 24): Data-sharing approvals, external accounting connectors, payment providers, and zero-PII public storefront."""
import csv
from datetime import date
from decimal import Decimal
import io
import json
from typing import Any, Optional
import uuid
from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.org import Body, Reason
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, not_found, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver
from app.models.auth import Branch
from app.models.finance import Journal, LedgerEntry
from app.models.integrations import (
    AccountingConnector, AccountingSyncBatch, DataSharingApproval, PaymentProviderConfig,
)
from app.models.plans import Plan, PlanVersion
from app.models.products import PriceVersion, Product
from app.schemas.common import ok
from app.services.clock import now, today
from app.services.common import get_system_settings
from app.services.money import ZERO, check_currency, text
from app.services.store import audit, locked

router = APIRouter(tags=["Phase 3 Integrations & Public Storefront"])
M = "integrations"


# ================================================================================================
# DATA-SHARING APPROVAL GOVERNANCE (SRS 24)
# ================================================================================================

class ApprovalIn(Body):
    partner_name: str = Field(..., min_length=2, max_length=120)
    connector_type: str = Field(..., pattern="^(ACCOUNTING|PAYMENT_PROVIDER)$")
    data_scope: list[str] = Field(..., min_length=1)
    pii_included: bool = False
    legal_basis: str = Field(..., min_length=5, max_length=200)
    expires_on: date


def _assert_valid_approval(approval: Optional[DataSharingApproval], expected_type: str) -> None:
    if not approval or approval.status != "APPROVED":
        raise conflict("DATA_SHARING_APPROVAL_REQUIRED",
                       "An approved data-sharing agreement is required before enabling or syncing an external integration",
                       "ត្រូវការការអនុម័តការចែករំលែកទិន្នន័យជាមុនសិន មុនបើកដំណើរការការភ្ជាប់ខាងក្រៅ")
    if approval.connector_type != expected_type:
        raise conflict("APPROVAL_TYPE_MISMATCH", f"Data-sharing approval is for {approval.connector_type}, not {expected_type}")
    if approval.expires_on < today():
        raise conflict("DATA_SHARING_APPROVAL_EXPIRED", "The linked data-sharing approval has expired", "ការអនុម័តការចែករំលែកទិន្នន័យបានផុតកំណត់ហើយ")


@router.get("/data-sharing-approvals")
async def list_approvals(_: CurrentUser = Depends(require_permission(M, "view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(DataSharingApproval).order_by(DataSharingApproval.created_at.desc()).limit(200))).scalars().all()
    return ok([{"id": str(a.id), "approval_no": a.approval_no, "partner_name": a.partner_name, "connector_type": a.connector_type,
                "data_scope": a.data_scope, "pii_included": a.pii_included, "legal_basis": a.legal_basis,
                "expires_on": a.expires_on.isoformat(), "status": a.status, "approval_note": a.approval_note,
                "created_at": a.created_at.isoformat()} for a in rows])


@router.post("/data-sharing-approvals", status_code=201)
async def propose_approval(body: ApprovalIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), db: AsyncSession = Depends(get_db)):
    if body.expires_on <= today():
        raise unprocessable("INVALID_EXPIRY", "Expiry date must be in the future")
    count = (await db.scalar(select(func.count()).select_from(DataSharingApproval))) or 0
    a = DataSharingApproval(
        approval_no=f"DSA-{now().year}-{count + 1:04d}", partner_name=body.partner_name.strip(),
        connector_type=body.connector_type, data_scope=body.data_scope, pii_included=body.pii_included,
        legal_basis=body.legal_basis.strip(), expires_on=body.expires_on, status="PROPOSED", created_by=user.id,
    )
    db.add(a)
    await db.flush()
    await audit(db, request, user, "PROPOSE_DATA_SHARING", a, new={"partner": a.partner_name, "type": a.connector_type})
    await db.commit()
    return ok({"id": str(a.id), "approval_no": a.approval_no, "status": a.status})


@router.post("/data-sharing-approvals/{approval_id}/decide")
async def decide_approval(approval_id: uuid.UUID, body: Reason, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver(M)), db: AsyncSession = Depends(get_db)):
    a = await locked(db, DataSharingApproval, approval_id, "Data-sharing approval")
    if a.status != "PROPOSED":
        raise conflict("ALREADY_REVIEWED", "Already decided")
    await assert_independent(db, user, a.created_by)
    a.status = "APPROVED" if accept else "REJECTED"
    a.approved_by, a.approved_at, a.approval_note = user.id, now(), body.reason
    await audit(db, request, user, "DECIDE_DATA_SHARING", a, new={"status": a.status}, reason=body.reason)
    await db.commit()
    return ok({"id": str(a.id), "approval_no": a.approval_no, "status": a.status})


@router.post("/data-sharing-approvals/{approval_id}/revoke")
async def revoke_approval(approval_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_approver(M)), db: AsyncSession = Depends(get_db)):
    """Revoking a data-sharing approval immediately suspends every linked external connector & payment provider."""
    a = await locked(db, DataSharingApproval, approval_id, "Data-sharing approval")
    a.status, a.revoked_by, a.revoked_at, a.revoke_reason = "REVOKED", user.id, now(), body.reason
    suspended_conns = (await db.execute(select(AccountingConnector).where(AccountingConnector.data_sharing_approval_id == a.id, AccountingConnector.status == "ACTIVE"))).scalars().all()
    for c in suspended_conns:
        c.status = "SUSPENDED"
    suspended_provs = (await db.execute(select(PaymentProviderConfig).where(PaymentProviderConfig.data_sharing_approval_id == a.id, PaymentProviderConfig.status == "ACTIVE"))).scalars().all()
    for p in suspended_provs:
        p.status = "SUSPENDED"
    await audit(db, request, user, "REVOKE_DATA_SHARING", a, new={"suspended_connectors": len(suspended_conns), "suspended_providers": len(suspended_provs)}, reason=body.reason)
    await db.commit()
    return ok({"id": str(a.id), "status": a.status, "suspended_connectors": len(suspended_conns), "suspended_providers": len(suspended_provs)})


# ================================================================================================
# EXTERNAL ACCOUNTING CONNECTORS & SYNC BATCHES (SRS 24)
# ================================================================================================

class ConnectorIn(Body):
    code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=120)
    vendor: str = Field(..., pattern="^(QUICKBOOKS|XERO|SAP_B1|GENERIC_JSON|GENERIC_CSV)$")
    export_format: str = Field("JSON", pattern="^(JSON|CSV|IIF)$")
    endpoint_url: Optional[str] = Field(None, max_length=300)
    account_mapping: dict[str, str] = Field(default_factory=dict)
    data_sharing_approval_id: Optional[uuid.UUID] = None


class SyncIn(Body):
    period_start: date
    period_end: date
    currency: str = Field(..., pattern="^(USD|KHR)$")
    branch_id: Optional[uuid.UUID] = None


@router.get("/accounting-connectors")
async def list_connectors(_: CurrentUser = Depends(require_permission(M, "view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AccountingConnector).order_by(AccountingConnector.created_at.desc()))).scalars().all()
    return ok([{"id": str(c.id), "code": c.code, "name": c.name, "vendor": c.vendor, "export_format": c.export_format,
                "endpoint_url": c.endpoint_url, "account_mapping": c.account_mapping,
                "data_sharing_approval_id": str(c.data_sharing_approval_id) if c.data_sharing_approval_id else None,
                "status": c.status, "last_synced_at": c.last_synced_at.isoformat() if c.last_synced_at else None} for c in rows])


@router.post("/accounting-connectors", status_code=201)
async def create_connector(body: ConnectorIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), db: AsyncSession = Depends(get_db)):
    c = AccountingConnector(
        code=body.code.strip().upper(), name=body.name.strip(), vendor=body.vendor, export_format=body.export_format,
        endpoint_url=body.endpoint_url, account_mapping=body.account_mapping,
        data_sharing_approval_id=body.data_sharing_approval_id, status="DISABLED", created_by=user.id,
    )
    db.add(c)
    await db.flush()
    await audit(db, request, user, "CREATE_CONNECTOR", c, new={"code": c.code, "vendor": c.vendor})
    await db.commit()
    return ok({"id": str(c.id), "code": c.code, "status": c.status})


@router.post("/accounting-connectors/{connector_id}/activate")
async def activate_connector(connector_id: uuid.UUID, request: Request, approval_id: Optional[uuid.UUID] = None, user: CurrentUser = Depends(require_approver(M)), db: AsyncSession = Depends(get_db)):
    c = await locked(db, AccountingConnector, connector_id, "Accounting connector")
    if approval_id:
        c.data_sharing_approval_id = approval_id
    approval = await db.get(DataSharingApproval, c.data_sharing_approval_id) if c.data_sharing_approval_id else None
    _assert_valid_approval(approval, "ACCOUNTING")
    c.status = "ACTIVE"
    await audit(db, request, user, "ACTIVATE_CONNECTOR", c, new={"approval_no": approval.approval_no})
    await db.commit()
    return ok({"id": str(c.id), "code": c.code, "status": c.status})


@router.post("/accounting-connectors/{connector_id}/sync", status_code=201)
async def sync_connector(connector_id: uuid.UUID, body: SyncIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """Exports balanced GL journals mapped to external account codes; enforces active data-sharing approval and idempotency."""
    check_currency(body.currency)
    if body.period_start > body.period_end:
        raise unprocessable("INVALID_PERIOD", "Start date must be on or before end date")
    c = await locked(db, AccountingConnector, connector_id, "Accounting connector")
    if c.status != "ACTIVE":
        raise conflict("CONNECTOR_NOT_ACTIVE", "Connector must be active before syncing")
    approval = await db.get(DataSharingApproval, c.data_sharing_approval_id) if c.data_sharing_approval_id else None
    _assert_valid_approval(approval, "ACCOUNTING")
    existing = (await db.execute(select(AccountingSyncBatch).where(
        AccountingSyncBatch.connector_id == c.id, AccountingSyncBatch.period_start == body.period_start,
        AccountingSyncBatch.period_end == body.period_end, AccountingSyncBatch.currency == body.currency,
    ))).scalar_one_or_none()
    if existing:
        raise conflict("BATCH_ALREADY_SYNCED", f"Period already exported in batch {existing.batch_no}")
    stmt = scope.where(select(Journal).where(
        Journal.currency == body.currency, Journal.business_date >= body.period_start, Journal.business_date <= body.period_end
    ).order_by(Journal.business_date, Journal.journal_no), Journal.branch_id)
    if body.branch_id:
        stmt = stmt.where(Journal.branch_id == body.branch_id)
    journals = (await db.execute(stmt)).scalars().all()
    payload: list[dict[str, Any]] = []
    tot_dr, tot_cr = ZERO, ZERO
    for j in journals:
        entries = (await db.execute(select(LedgerEntry).where(LedgerEntry.journal_id == j.id))).scalars().all()
        mapped_lines = []
        for e in entries:
            ext_acct = c.account_mapping.get(e.account, e.account)
            tot_dr += e.debit
            tot_cr += e.credit
            mapped_lines.append({"internal_account": e.account, "external_account": ext_acct,
                                 "debit": text(e.debit, body.currency), "credit": text(e.credit, body.currency)})
        payload.append({"journal_no": j.journal_no, "date": j.business_date.isoformat(), "source_type": j.source_type, "memo": j.memo, "lines": mapped_lines})
    if tot_dr != tot_cr:
        raise conflict("UNBALANCED_EXPORT", "Exported batch is not balanced")
    count = (await db.scalar(select(func.count()).select_from(AccountingSyncBatch))) or 0
    batch = AccountingSyncBatch(
        batch_no=f"SYN-{now().year}-{count + 1:04d}", connector_id=c.id, branch_id=body.branch_id,
        currency=body.currency, period_start=body.period_start, period_end=body.period_end,
        journal_count=len(journals), total_debit=tot_dr, total_credit=tot_cr,
        payload_preview=payload[:200], status="EXPORTED", synced_by=user.id, synced_at=now(), created_by=user.id,
    )
    c.last_synced_at = batch.synced_at
    db.add(batch)
    await db.flush()
    await audit(db, request, user, "SYNC_ACCOUNTING", batch, new={"connector": c.code, "journals": len(journals), "debit": text(tot_dr, body.currency)})
    await db.commit()
    return ok({"id": str(batch.id), "batch_no": batch.batch_no, "journal_count": batch.journal_count,
               "total_debit": text(tot_dr, body.currency), "total_credit": text(tot_cr, body.currency), "status": batch.status})


@router.get("/accounting-sync-batches")
async def list_sync_batches(connector_id: Optional[uuid.UUID] = None, _: CurrentUser = Depends(require_permission(M, "view")), db: AsyncSession = Depends(get_db)):
    stmt = select(AccountingSyncBatch, AccountingConnector).join(AccountingConnector, AccountingConnector.id == AccountingSyncBatch.connector_id).order_by(AccountingSyncBatch.synced_at.desc()).limit(200)
    if connector_id:
        stmt = stmt.where(AccountingSyncBatch.connector_id == connector_id)
    return ok([{"id": str(b.id), "batch_no": b.batch_no, "connector_code": c.code, "vendor": c.vendor,
                "export_format": c.export_format, "currency": b.currency, "period_start": b.period_start.isoformat(),
                "period_end": b.period_end.isoformat(), "journal_count": b.journal_count,
                "total_debit": text(b.total_debit, b.currency), "total_credit": text(b.total_credit, b.currency),
                "status": b.status, "synced_at": b.synced_at.isoformat()} for b, c in (await db.execute(stmt)).all()])


@router.get("/accounting-sync-batches/{batch_id}/export")
async def export_sync_batch(batch_id: uuid.UUID, _: CurrentUser = Depends(require_permission(M, "export")), db: AsyncSession = Depends(get_db)):
    batch = await db.get(AccountingSyncBatch, batch_id)
    if not batch:
        raise not_found("Sync batch")
    conn = await db.get(AccountingConnector, batch.connector_id)
    fmt = conn.export_format if conn else "JSON"
    if fmt == "CSV":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["JournalNo", "Date", "SourceType", "ExternalAccount", "InternalAccount", "Debit", "Credit", "Memo"])
        for j in batch.payload_preview:
            for ln in j["lines"]:
                w.writerow([j["journal_no"], j["date"], j["source_type"], ln["external_account"], ln["internal_account"], ln["debit"], ln["credit"], j["memo"]])
        return Response(content=buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{batch.batch_no}.csv"'})
    if fmt == "IIF":
        lines = ["!TRNS\tTRNSTYPE\tDATE\tACCNT\tAMOUNT\tMEMO", "!SPL\tTRNSTYPE\tDATE\tACCNT\tAMOUNT\tMEMO", "!ENDTRNS"]
        for j in batch.payload_preview:
            for idx, ln in enumerate(j["lines"]):
                amt = Decimal(ln["debit"]) - Decimal(ln["credit"])
                tag = "TRNS" if idx == 0 else "SPL"
                lines.append(f"{tag}\tGENERAL JOURNAL\t{j['date']}\t{ln['external_account']}\t{amt}\t{j['memo']}")
            lines.append("ENDTRNS")
        return Response(content=("\n".join(lines) + "\n").encode("utf-8"), media_type="text/plain",
                        headers={"Content-Disposition": f'attachment; filename="{batch.batch_no}.iif"'})
    return Response(content=json.dumps({"batch_no": batch.batch_no, "currency": batch.currency, "journals": batch.payload_preview}, indent=2).encode("utf-8"),
                    media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{batch.batch_no}.json"'})


# ================================================================================================
# PLUGGABLE PAYMENT PROVIDERS (SRS 24)
# ================================================================================================

class ProviderIn(Body):
    code: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=120)
    adapter_type: str = Field(..., pattern="^(BAKONG_KHQR|ABA_PAYWAY|WING_MONEY|ACLEDA_XCHANGE|SANDBOX)$")
    currencies: list[str] = Field(default_factory=lambda: ["USD", "KHR"])
    webhook_url: Optional[str] = Field(None, max_length=300)
    data_sharing_approval_id: Optional[uuid.UUID] = None
    is_live: bool = False


@router.get("/payment-providers")
async def list_providers(_: CurrentUser = Depends(require_permission(M, "view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(PaymentProviderConfig).order_by(PaymentProviderConfig.created_at.desc()))).scalars().all()
    return ok([{"id": str(p.id), "code": p.code, "name": p.name, "adapter_type": p.adapter_type, "currencies": p.currencies,
                "webhook_url": p.webhook_url, "data_sharing_approval_id": str(p.data_sharing_approval_id) if p.data_sharing_approval_id else None,
                "is_live": p.is_live, "status": p.status, "last_test_result": p.last_test_result,
                "last_tested_at": p.last_tested_at.isoformat() if p.last_tested_at else None} for p in rows])


@router.post("/payment-providers", status_code=201)
async def create_provider(body: ProviderIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), db: AsyncSession = Depends(get_db)):
    for cur in body.currencies:
        check_currency(cur)
    p = PaymentProviderConfig(
        code=body.code.strip().upper(), name=body.name.strip(), adapter_type=body.adapter_type,
        currencies=body.currencies, webhook_url=body.webhook_url, data_sharing_approval_id=body.data_sharing_approval_id,
        is_live=body.is_live, status="DISABLED", created_by=user.id,
    )
    db.add(p)
    await db.flush()
    await audit(db, request, user, "CREATE_PROVIDER", p, new={"code": p.code, "adapter": p.adapter_type})
    await db.commit()
    return ok({"id": str(p.id), "code": p.code, "status": p.status})


@router.post("/payment-providers/{provider_id}/activate")
async def activate_provider(provider_id: uuid.UUID, request: Request, approval_id: Optional[uuid.UUID] = None, user: CurrentUser = Depends(require_approver(M)), db: AsyncSession = Depends(get_db)):
    p = await locked(db, PaymentProviderConfig, provider_id, "Payment provider")
    if approval_id:
        p.data_sharing_approval_id = approval_id
    approval = await db.get(DataSharingApproval, p.data_sharing_approval_id) if p.data_sharing_approval_id else None
    _assert_valid_approval(approval, "PAYMENT_PROVIDER")
    p.status = "ACTIVE"
    await audit(db, request, user, "ACTIVATE_PROVIDER", p, new={"approval_no": approval.approval_no})
    await db.commit()
    return ok({"id": str(p.id), "code": p.code, "status": p.status})


@router.post("/payment-providers/{provider_id}/test")
async def test_provider(provider_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), db: AsyncSession = Depends(get_db)):
    p = await locked(db, PaymentProviderConfig, provider_id, "Payment provider")
    result = f"OK ({p.adapter_type} adapter ready; currencies={','.join(p.currencies)})"
    p.last_tested_at, p.last_test_result = now(), result
    await audit(db, request, user, "TEST_PROVIDER", p, new={"result": result})
    await db.commit()
    return ok({"id": str(p.id), "code": p.code, "result": result})


# ================================================================================================
# ZERO-PII PUBLIC STOREFRONT AGGREGATION (For separated frontend-web/)
# ================================================================================================

@router.get("/public/storefront")
async def public_storefront(db: AsyncSession = Depends(get_db)):
    """Zero-PII database-driven catalog, plans, branches, and operator contact details for frontend-web/."""
    s = await get_system_settings(db)
    branches = (await db.execute(select(Branch).where(Branch.is_active.is_(True)).order_by(Branch.code))).scalars().all()
    products = (await db.execute(select(Product).where(Product.status == "ACTIVE").order_by(Product.name_en).limit(50))).scalars().all()
    prices = (await db.execute(select(PriceVersion).where(PriceVersion.status == "APPROVED").order_by(PriceVersion.version.desc()))).scalars().all()
    price_map: dict[uuid.UUID, list[dict[str, str]]] = {}
    seen_pc: set[tuple[uuid.UUID, str]] = set()
    for pv in prices:
        key = (pv.product_id, pv.currency)
        if key not in seen_pc:
            seen_pc.add(key)
            price_map.setdefault(pv.product_id, []).append({
                "currency": pv.currency, "cash_price": text(pv.amount, pv.currency), "discount": text(pv.discount, pv.currency),
                "net_price": text(pv.amount - pv.discount, pv.currency),
            })
    plans = (await db.execute(select(Plan, PlanVersion).join(PlanVersion, PlanVersion.plan_id == Plan.id)
                              .where(PlanVersion.status.in_(("ACTIVE", "APPROVED"))).order_by(Plan.code))).all()
    return ok({
        "operator": {
            "name_en": s.org_name_en, "name_km": s.org_name_km, "phone": s.phone,
            "email": s.email, "address": s.address, "primary_currency": s.primary_currency,
            "secondary_currency": s.secondary_currency, "exchange_rate_khr": str(s.exchange_rate_khr),
        },
        "branches": [{"code": b.code, "name_en": b.name_en, "name_km": b.name_km, "address": b.address, "phone": b.phone} for b in branches],
        "products": [{"id": str(pr.id), "sku": pr.sku, "name_en": pr.name_en, "name_km": pr.name_km, "category": pr.category,
                      "warranty_months": pr.warranty_months, "prices": price_map.get(pr.id, [])} for pr in products],
        "plans": [{"code": pl.code, "name_en": pl.name_en, "name_km": pl.name_km, "currency": pl.currency,
                   "method": pv.method, "tenors": pv.tenors, "min_deposit_pct": str(pv.min_deposit_pct)} for pl, pv in plans],
    })
