"""OPS Phase 2: Post-restoration recovery cases (FR-127, AT-08) and retention/preservation holds (FR-128)."""
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.org import Body, Reason
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict
from app.core.scope import Scope, get_scope
from app.models.payments import Credit, GatewayEvent, Intent
from app.models.portal import PreservationHold, RecoveryCase, RetentionPolicy
from app.schemas.common import ok
from app.services.clock import now
from app.services.money import text
from app.services.store import audit, locked

router = APIRouter(tags=["Operations Phase 2"])


class RecoveryIn(Body):
    branch_id: Optional[uuid.UUID] = None
    summary: str = Field(..., min_length=5, max_length=500)


class RetentionPolicyIn(Body):
    record_class: str = Field(..., pattern="^(CONTRACTS|PAYMENTS|AUDIT_LOGS|CUSTOMER_DOCS|COLLECTIONS)$")
    retention_days: int = Field(..., ge=30, le=36500)
    legal_basis: str = Field(..., min_length=5, max_length=200)


class HoldIn(Reason):
    record_class: str = Field(..., pattern="^(CONTRACTS|PAYMENTS|AUDIT_LOGS|CUSTOMER_DOCS|COLLECTIONS|ALL)$")
    contract_id: Optional[uuid.UUID] = None


# ------------------------------------------------------------------------------------------------ recovery cases (FR-127, AT-08)
@router.get("/recovery-cases")
async def list_recovery_cases(_: CurrentUser = Depends(require_permission("settings", "view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(RecoveryCase).order_by(RecoveryCase.created_at.desc()).limit(100))).scalars().all()
    return ok([{"id": str(r.id), "incident_no": r.incident_no, "branch_id": str(r.branch_id) if r.branch_id else None,
                "summary": r.summary, "write_lock": r.write_lock, "missing_transfers": r.missing_transfers,
                "status": r.status, "resolution_note": r.resolution_note, "created_at": r.created_at.isoformat()} for r in rows])


@router.get("/recovery-cases/status")
async def recovery_lock_status(_: CurrentUser = Depends(require_permission("dashboard", "view")), db: AsyncSession = Depends(get_db)):
    locked_cases = (await db.execute(select(RecoveryCase).where(RecoveryCase.write_lock.is_(True), RecoveryCase.status == "OPEN"))).scalars().all()
    return ok({"write_locked": len(locked_cases) > 0, "open_incidents": [r.incident_no for r in locked_cases]})


@router.post("/recovery-cases", status_code=201)
async def open_recovery_case(body: RecoveryIn, request: Request, user: CurrentUser = Depends(require_permission("settings", "update")), db: AsyncSession = Depends(get_db)):
    """FR-127 / AT-08: Opens post-restoration recovery case, locks writes, and flags missing/unreconciled bank transfers."""
    ev_stmt = select(GatewayEvent).where(GatewayEvent.status == "REVIEW")
    in_stmt = select(Intent).where(Intent.status == "UNKNOWN")
    if body.branch_id:
        ev_stmt = ev_stmt.where(GatewayEvent.branch_id == body.branch_id)
        in_stmt = in_stmt.where(Intent.branch_id == body.branch_id)
    missing = [
        {"type": "GATEWAY_EVENT", "id": str(e.id), "provider_tx": e.provider_tx, "amount": text(e.amount, e.currency), "currency": e.currency, "reason": e.review_reason}
        for e in (await db.execute(ev_stmt)).scalars().all()
    ] + [
        {"type": "UNKNOWN_INTENT", "id": str(i.id), "reference": i.reference, "amount": text(i.amount, i.currency), "currency": i.currency, "reason": "Outcome unknown after outage"}
        for i in (await db.execute(in_stmt)).scalars().all()
    ]
    count = (await db.scalar(select(func.count()).select_from(RecoveryCase))) or 0
    rc = RecoveryCase(
        incident_no=f"REC-{now().year}-{count + 1:04d}", branch_id=body.branch_id, owner_id=user.id,
        summary=body.summary, write_lock=True, missing_transfers=missing, status="OPEN", created_by=user.id,
    )
    db.add(rc)
    await db.flush()
    await audit(db, request, user, "OPEN_RECOVERY_CASE", rc, new={"write_lock": True, "missing_count": len(missing)})
    await db.commit()
    return ok({"id": str(rc.id), "incident_no": rc.incident_no, "write_lock": rc.write_lock, "missing_transfers": rc.missing_transfers, "status": rc.status})


@router.post("/recovery-cases/{case_id}/reconcile")
async def reconcile_recovery_case(case_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission("settings", "update")), db: AsyncSession = Depends(get_db)):
    """FR-127: Lifts write lock only after missing transfers are reconciled and documented."""
    rc = await locked(db, RecoveryCase, case_id, "Recovery case")
    if rc.status != "OPEN":
        raise conflict("ALREADY_RECONCILED", "Recovery case is already closed")
    # Re-check whether flagged provider events are still in REVIEW
    ev_stmt = select(func.count()).select_from(GatewayEvent).where(GatewayEvent.status == "REVIEW")
    if rc.branch_id:
        ev_stmt = ev_stmt.where(GatewayEvent.branch_id == rc.branch_id)
    unresolved = await db.scalar(ev_stmt)
    if unresolved:
        raise conflict("UNRESOLVED_BANK_EVENTS", f"{unresolved} missing/unreviewed bank transfer(s) still require investigation before lifting write lock")
    rc.write_lock = False
    rc.status, rc.resolution_note, rc.resolved_by, rc.resolved_at = "RECONCILED", body.reason, user.id, now()
    await audit(db, request, user, "RECONCILE_RECOVERY", rc, new={"write_lock": False, "status": "RECONCILED"}, reason=body.reason)
    await db.commit()
    return ok({"id": str(rc.id), "incident_no": rc.incident_no, "write_lock": rc.write_lock, "status": rc.status})


# ------------------------------------------------------------------------------------------------ retention & holds (FR-128)
@router.get("/retention-policies")
async def list_retention_policies(_: CurrentUser = Depends(require_permission("settings", "view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(RetentionPolicy).order_by(RetentionPolicy.record_class))).scalars().all()
    return ok([{"id": str(r.id), "record_class": r.record_class, "retention_days": r.retention_days, "legal_basis": r.legal_basis, "status": r.status} for r in rows])


@router.post("/retention-policies", status_code=201)
async def upsert_retention_policy(body: RetentionPolicyIn, request: Request, user: CurrentUser = Depends(require_permission("settings", "update")), db: AsyncSession = Depends(get_db)):
    existing = (await db.execute(select(RetentionPolicy).where(RetentionPolicy.record_class == body.record_class))).scalar_one_or_none()
    if existing:
        existing.retention_days, existing.legal_basis, existing.approved_by, existing.approved_at = body.retention_days, body.legal_basis, user.id, now()
        pol = existing
    else:
        pol = RetentionPolicy(record_class=body.record_class, retention_days=body.retention_days, legal_basis=body.legal_basis,
                              status="ACTIVE", approved_by=user.id, approved_at=now(), created_by=user.id)
        db.add(pol)
    await db.flush()
    await audit(db, request, user, "UPSERT_RETENTION", pol, new={"record_class": pol.record_class, "retention_days": pol.retention_days})
    await db.commit()
    return ok({"id": str(pol.id), "record_class": pol.record_class, "retention_days": pol.retention_days})


@router.get("/preservation-holds")
async def list_holds(_: CurrentUser = Depends(require_permission("settings", "view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(PreservationHold).order_by(PreservationHold.created_at.desc()).limit(200))).scalars().all()
    return ok([{"id": str(h.id), "hold_no": h.hold_no, "record_class": h.record_class,
                "contract_id": str(h.contract_id) if h.contract_id else None, "reason": h.reason,
                "is_active": h.is_active, "released_at": h.released_at.isoformat() if h.released_at else None} for h in rows])


@router.post("/preservation-holds", status_code=201)
async def create_hold(body: HoldIn, request: Request, user: CurrentUser = Depends(require_permission("settings", "update")), db: AsyncSession = Depends(get_db)):
    count = (await db.scalar(select(func.count()).select_from(PreservationHold))) or 0
    h = PreservationHold(hold_no=f"HLD-{now().year}-{count + 1:04d}", record_class=body.record_class,
                         contract_id=body.contract_id, reason=body.reason, is_active=True, created_by=user.id)
    db.add(h)
    await db.flush()
    await audit(db, request, user, "CREATE_PRESERVATION_HOLD", h, reason=body.reason)
    await db.commit()
    return ok({"id": str(h.id), "hold_no": h.hold_no, "is_active": h.is_active})


@router.post("/preservation-holds/{hold_id}/release")
async def release_hold(hold_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission("settings", "update")), db: AsyncSession = Depends(get_db)):
    h = await locked(db, PreservationHold, hold_id, "Preservation hold")
    h.is_active, h.released_by, h.released_at, h.release_reason = False, user.id, now(), body.reason
    await audit(db, request, user, "RELEASE_PRESERVATION_HOLD", h, reason=body.reason)
    await db.commit()
    return ok({"id": str(h.id), "hold_no": h.hold_no, "is_active": h.is_active})


@router.post("/retention/check-exit")
async def check_tenant_exit(_: CurrentUser = Depends(require_permission("settings", "update")), db: AsyncSession = Depends(get_db)):
    """FR-128: Blocks final archival/exit if any active preservation hold or unresolved customer credit remains."""
    blockers = []
    active_holds = await db.scalar(select(func.count()).select_from(PreservationHold).where(PreservationHold.is_active.is_(True)))
    if active_holds:
        blockers.append(f"{active_holds} active preservation hold(s)")
    unresolved_credits = await db.scalar(select(func.count()).select_from(Credit).where(Credit.remaining > 0))
    if unresolved_credits:
        blockers.append(f"{unresolved_credits} unresolved customer credit(s) must be refunded or applied before archival")
    if blockers:
        raise conflict("EXIT_BLOCKED", "Archival/exit blocked: " + "; ".join(blockers), "ការបិទទិន្នន័យត្រូវបានរារាំង", {"blockers": blockers})
    return ok({"exit_allowed": True, "blockers": []})
