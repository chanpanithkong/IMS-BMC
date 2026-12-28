"""AMD: Rescheduling, returned assets, settlement adjustments, and loss review (FR-097 to FR-104, AT-04)."""
from datetime import date
from decimal import Decimal
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.contracts import load as load_contract
from app.api.v1.org import Body, Reason
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, not_found, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver
from app.models.amendments import Amendment, AssetReturn, LossCase
from app.models.contracts import CalendarDay, Contract, Due, Schedule
from app.models.customers import Customer
from app.models.products import Asset
from app.schemas.common import ok
from app.services import arrears, ledger
from app.services.clock import now
from app.services.digest import digest
from app.services.money import ZERO, exact, round_money, text
from app.services.payments import active_dues, active_schedule
from app.services.schedule import build as build_schedule, check_integrity
from app.services.store import audit, branch_number, locked

router = APIRouter(tags=["Amendments & Returns"])
M = "amendments"


class AmendmentIn(Reason):
    contract_id: uuid.UUID
    effective_date: date
    new_term_count: int = Field(..., ge=1, le=120)
    new_frequency: str = Field("MONTHLY", pattern="^(MONTHLY|WEEKLY)$")
    new_method: str = Field("ZERO", pattern="^(ZERO|FLAT|REDUCING)$")
    new_rate: Decimal = ZERO
    added_fee: Decimal = ZERO
    supporting_doc_ref: Optional[str] = Field(None, max_length=200)


class AmendmentEditIn(Body):
    effective_date: Optional[date] = None
    new_term_count: Optional[int] = Field(None, ge=1, le=120)
    added_fee: Optional[Decimal] = None


class ConsentIn(Body):
    digest: str = Field(..., min_length=64, max_length=64)
    signer_name: str = Field(..., min_length=2, max_length=150)
    method: str = Field(..., pattern="^(WET_INK|THUMBPRINT|DIGITAL)$")
    evidence_ref: str = Field(..., min_length=3, max_length=200)


class ActivateIn(Body):
    simulate_failure: bool = False  # For FR-101 / AT-04 transactional rollback verification


class ReturnIn(Body):
    contract_id: uuid.UUID
    condition: str = Field(..., pattern="^(GOOD|FAIR|DAMAGED|SALVAGE)$")
    custody_location: str = Field(..., min_length=2, max_length=120)
    inspection_note: Optional[str] = Field(None, max_length=500)


class ValueReturnIn(Reason):
    approved_value: Decimal


class LossCaseIn(Reason):
    contract_id: uuid.UUID
    write_off_amount: Decimal
    decision: str = Field(..., pattern="^(ACCOUNTING_WRITE_OFF|CONTRACTUAL_FORGIVENESS)$")


async def _build_amendment_plan(db: AsyncSession, c: Contract, dues: list[Due], effective_date: date,
                                term_count: int, frequency: str, method: str, rate: Decimal, added_fee: Decimal):
    """FR-098 & FR-099: Excludes settled principal; displays old vs new dates, totals, and fees separately."""
    settled_principal = sum((d.principal_paid for d in dues), ZERO)
    open_dues = [d for d in dues if d.open_amount > 0]
    eligible_principal = sum((d.open_principal for d in open_dues), ZERO)
    if eligible_principal <= 0:
        raise conflict("NOTHING_TO_RESCHEDULE", "No remaining principal to reschedule", "មិនមានប្រាក់ដើមនៅសល់ដើម្បីកែសម្រួលទេ")
    old_open_charge = sum((d.open_charge for d in open_dues), ZERO)
    old_remaining_total = eligible_principal + old_open_charge
    holidays = set((await db.execute(select(CalendarDay.local_date).where(CalendarDay.status == "PUBLISHED"))).scalars().all())
    # FR-099: added_fee is NEVER capitalized into eligible_principal
    rows = build_schedule(eligible_principal, term_count, method, rate, c.currency, effective_date, frequency, holidays, "NEXT_BUSINESS_DAY")
    new_charge = sum((r.charge for r in rows), ZERO)
    new_total_without_fee = eligible_principal + new_charge
    new_total_with_fee = new_total_without_fee + added_fee
    cur = c.currency
    snapshot = {
        "contract_principal": text(c.principal, cur),
        "settled_principal": text(settled_principal, cur),
        "eligible_principal": text(eligible_principal, cur),
        "old_open_charge": text(old_open_charge, cur),
        "old_open_rows": len(open_dues),
        "ledger_seq": c.ledger_seq,
    }
    comparison = {
        "old_dates": [d.effective_date.isoformat() for d in open_dues],
        "new_dates": [r.effective_date.isoformat() for r in rows],
        "old_remaining_principal": text(eligible_principal, cur),
        "old_remaining_charge": text(old_open_charge, cur),
        "old_remaining_total": text(old_remaining_total, cur),
        "new_principal": text(eligible_principal, cur),
        "new_charge": text(new_charge, cur),
        "added_fee": text(added_fee, cur),
        "new_total_with_fee": text(new_total_with_fee, cur),
        "customer_impact_delta": text(new_total_with_fee - old_remaining_total, cur),
    }
    proposed_dues = [
        {"ordinal": r.ordinal, "due_date": r.due_date.isoformat(), "effective_date": r.effective_date.isoformat(),
         "opening": text(r.opening, cur), "principal": text(r.principal, cur), "charge": text(r.charge, cur),
         "payment": text(r.payment, cur), "closing": text(r.closing, cur)}
        for r in rows
    ]
    terms_digest = digest({"contract_id": str(c.id), "effective_date": effective_date.isoformat(), "added_fee": text(added_fee, cur), "proposed_dues": proposed_dues})
    return snapshot, comparison, proposed_dues, terms_digest


def _amendment_view(a: Amendment, contract_no: str) -> dict:
    return {
        "id": str(a.id), "amendment_no": a.amendment_no, "contract_id": str(a.contract_id), "contract_no": contract_no,
        "currency": a.currency, "effective_date": a.effective_date.isoformat(), "reason": a.reason,
        "supporting_doc_ref": a.supporting_doc_ref, "new_term_count": a.new_term_count, "new_frequency": a.new_frequency,
        "new_method": a.new_method, "added_fee": text(a.added_fee, a.currency), "snapshot": a.snapshot,
        "comparison": a.comparison, "proposed_dues": a.proposed_dues, "terms_digest": a.terms_digest,
        "status": a.status, "consented_by_name": a.consented_by_name, "consent_digest": a.consent_digest,
        "activated_at": a.activated_at.isoformat() if a.activated_at else None, "created_at": a.created_at.isoformat(),
    }


@router.get("/amendments")
async def list_amendments(contract_id: Optional[uuid.UUID] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(Amendment, Contract).join(Contract, Contract.id == Amendment.contract_id)
                       .order_by(Amendment.created_at.desc()).limit(200), Amendment.branch_id)
    if contract_id:
        stmt = stmt.where(Amendment.contract_id == contract_id)
    return ok([_amendment_view(a, c.contract_no) for a, c in (await db.execute(stmt)).all()])


@router.post("/amendments", status_code=201)
async def create_amendment(body: AmendmentIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-097, FR-098, FR-099: Captures reschedule request without changing any posted obligation."""
    c = await load_contract(db, scope, body.contract_id)
    if c.status != "ACTIVE":
        raise conflict("CONTRACT_NOT_ACTIVE", "Only active agreements can be rescheduled", "មានតែកិច្ចសន្យាសកម្មប៉ុណ្ណោះដែលអាចកែសម្រួលបាន")
    dues = await active_dues(db, c.id)
    added_fee = exact(body.added_fee, c.currency) if body.added_fee else ZERO
    if added_fee < 0:
        raise unprocessable("INVALID_FEE", "Added fee cannot be negative", "កម្រៃបន្ថែមមិនអាចអវិជ្ជមានទេ")
    snapshot, comparison, proposed_dues, terms_digest = await _build_amendment_plan(
        db, c, dues, body.effective_date, body.new_term_count, body.new_frequency, body.new_method, body.new_rate, added_fee,
    )
    a = Amendment(
        amendment_no=await branch_number(db, c.branch_id, "AMD"), contract_id=c.id, branch_id=c.branch_id,
        currency=c.currency, effective_date=body.effective_date, reason=body.reason,
        supporting_doc_ref=body.supporting_doc_ref, new_term_count=body.new_term_count,
        new_frequency=body.new_frequency, new_method=body.new_method, new_rate=body.new_rate,
        added_fee=added_fee, snapshot=snapshot, comparison=comparison, proposed_dues=proposed_dues,
        terms_digest=terms_digest, status="DRAFT", created_by=user.id,
    )
    db.add(a)
    await db.flush()
    await audit(db, request, user, "CREATE_AMENDMENT", a, new={"amendment_no": a.amendment_no, "eligible_principal": snapshot["eligible_principal"]})
    await db.commit()
    return ok(_amendment_view(a, c.contract_no))


@router.get("/amendments/{amendment_id}")
async def get_amendment(amendment_id: uuid.UUID, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    a = await db.get(Amendment, amendment_id)
    if not a:
        raise not_found("Amendment")
    c = await load_contract(db, scope, a.contract_id)
    return ok(_amendment_view(a, c.contract_no))


@router.patch("/amendments/{amendment_id}")
async def edit_amendment(amendment_id: uuid.UUID, body: AmendmentEditIn, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-100: Editing a due date or fee after approval/consent invalidates approval and requires re-approval & re-consent."""
    a = await locked(db, Amendment, amendment_id, "Amendment")
    c = await load_contract(db, scope, a.contract_id)
    if a.status == "ACTIVATED":
        raise conflict("ALREADY_ACTIVATED", "Activated amendments cannot be edited", "ការកែសម្រួលដែលបានដាក់ឱ្យប្រើមិនអាចកែបានទេ")
    if body.effective_date is not None:
        a.effective_date = body.effective_date
    if body.new_term_count is not None:
        a.new_term_count = body.new_term_count
    if body.added_fee is not None:
        a.added_fee = exact(body.added_fee, c.currency)
    dues = await active_dues(db, c.id)
    a.snapshot, a.comparison, a.proposed_dues, a.terms_digest = await _build_amendment_plan(
        db, c, dues, a.effective_date, a.new_term_count, a.new_frequency, a.new_method, a.new_rate, a.added_fee,
    )
    # Invalidate prior approval and consent whenever terms change!
    a.status = "DRAFT"
    a.approved_by, a.approved_at, a.approval_note = None, None, None
    a.consented_by_name, a.consent_method, a.consent_evidence_ref, a.consent_digest, a.consented_at = None, None, None, None, None
    a.row_version += 1
    await audit(db, request, user, "EDIT_AMENDMENT", a, new={"status": "DRAFT", "terms_digest": a.terms_digest})
    await db.commit()
    return ok(_amendment_view(a, c.contract_no))


@router.post("/amendments/{amendment_id}/approve")
async def approve_amendment(amendment_id: uuid.UUID, body: Reason, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-100: Independent authorization of the exact proposed reschedule."""
    a = await locked(db, Amendment, amendment_id, "Amendment")
    c = await load_contract(db, scope, a.contract_id)
    if a.status != "DRAFT":
        raise conflict("AMENDMENT_NOT_DRAFT", "Only draft amendments can be reviewed", "មានតែសំណើព្រាងប៉ុណ្ណោះដែលអាចពិនិត្យបាន")
    await assert_independent(db, user, a.created_by)
    a.status = "APPROVED" if accept else "REJECTED"
    a.approved_by, a.approved_at, a.approval_note = user.id, now(), body.reason
    await audit(db, request, user, "APPROVE_AMENDMENT", a, new={"status": a.status}, reason=body.reason)
    await db.commit()
    return ok(_amendment_view(a, c.contract_no))


@router.post("/amendments/{amendment_id}/consent")
async def record_consent(amendment_id: uuid.UUID, body: ConsentIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-100: Recorded acceptance bound to the exact terms_digest."""
    a = await locked(db, Amendment, amendment_id, "Amendment")
    c = await load_contract(db, scope, a.contract_id)
    if a.status != "APPROVED":
        raise conflict("AMENDMENT_NOT_APPROVED", "Amendment must be approved before recording consent", "សំណើត្រូវតែអនុម័តជាមុនសិន មុនកត់ត្រាការយល់ព្រម")
    if body.digest != a.terms_digest:
        raise conflict("DIGEST_MISMATCH", "The revised document changed. Re-approve and re-sign the exact document", "ឯកសារបានផ្លាស់ប្តូរ សូមអនុម័ត និងចុះហត្ថលេខាឡើងវិញ")
    a.consented_by_name, a.consent_method, a.consent_evidence_ref = body.signer_name, body.method, body.evidence_ref
    a.consent_digest, a.consented_at, a.status = body.digest, now(), "CONSENTED"
    await audit(db, request, user, "CONSENT_AMENDMENT", a, new={"signer_name": body.signer_name, "digest": body.digest})
    await db.commit()
    return ok(_amendment_view(a, c.contract_no))


@router.post("/amendments/{amendment_id}/activate")
async def activate_amendment(amendment_id: uuid.UUID, body: ActivateIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-101 / AT-04: Atomically supersede old schedule and activate replacement dues; failure leaves original intact."""
    a = await locked(db, Amendment, amendment_id, "Amendment")
    c = await load_contract(db, scope, a.contract_id, lock=True)
    if a.status != "CONSENTED" or a.consent_digest != a.terms_digest:
        raise conflict("CONSENT_INVALID", "Valid approval and matching customer consent are required before activation", "ត្រូវការការអនុម័ត និងការយល់ព្រមដែលត្រូវគ្នាជាមុនសិន")
    old_sched = await active_schedule(db, c.id)
    if not old_sched:
        raise conflict("NO_ACTIVE_SCHEDULE", "No active schedule found", "មិនមានកាលវិភាគសកម្មទេ")
    old_dues = await active_dues(db, c.id, lock=True)
    try:
        async with db.begin_nested():
            # Mark old schedule superseded and supersede open rows
            old_sched.status = "SUPERSEDED"
            for d in old_dues:
                if d.status != "PAID":
                    d.status = "SUPERSEDED"
            await db.flush()
            new_principal = sum((Decimal(r["principal"]) for r in a.proposed_dues), ZERO)
            new_charge = sum((Decimal(r["charge"]) for r in a.proposed_dues), ZERO)
            new_sched = Schedule(contract_id=c.id, version=old_sched.version + 1, status="ACTIVE", principal=new_principal, charge_total=new_charge, created_by=user.id)
            db.add(new_sched)
            await db.flush()
            new_due_objs = [
                Due(
                    schedule_id=new_sched.id, contract_id=c.id, ordinal=int(r["ordinal"]),
                    due_date=date.fromisoformat(r["due_date"]), effective_date=date.fromisoformat(r["effective_date"]),
                    opening=Decimal(r["opening"]), principal=Decimal(r["principal"]), charge=Decimal(r["charge"]),
                    closing=Decimal(r["closing"]), status="OPEN", created_by=user.id,
                )
                for r in a.proposed_dues
            ]
            check_integrity(new_due_objs, new_principal)
            db.add_all(new_due_objs)
            if body.simulate_failure:
                raise RuntimeError("Simulated mid-transaction failure for AT-04 verification")
            c.ledger_seq += 1
            a.status, a.activated_by, a.activated_at, a.new_schedule_id = "ACTIVATED", user.id, now(), new_sched.id
            await db.flush()
    except RuntimeError as exc:
        await db.rollback()
        raise conflict("ACTIVATION_ROLLED_BACK", f"Atomic replacement failed and rolled back cleanly: {exc}", "ការជំនួសកាលវិភាគបរាជ័យ និងបានត្រឡប់ទៅសភាពដើមវិញ")
    await arrears.recompute(db, [c.id])
    await audit(db, request, user, "ACTIVATE_AMENDMENT", a, new={"new_schedule_version": old_sched.version + 1})
    await db.commit()
    return ok(_amendment_view(a, c.contract_no))


# ================================================================================================
# RETURNED ASSETS & SETTLEMENT ADJUSTMENT (FR-102, FR-103)
# ================================================================================================

@router.get("/returns")
async def list_returns(_: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(AssetReturn, Contract, Asset).join(Contract, Contract.id == AssetReturn.contract_id)
                       .join(Asset, Asset.id == AssetReturn.asset_id).order_by(AssetReturn.created_at.desc()).limit(200), AssetReturn.branch_id)
    return ok([{"id": str(r.id), "return_no": r.return_no, "contract_id": str(c.id), "contract_no": c.contract_no,
                "asset_id": str(ast.id), "serial": ast.serial, "asset_status": ast.status, "condition": r.condition,
                "custody_location": r.custody_location, "currency": r.currency, "status": r.status,
                "eligible_principal": text(r.eligible_principal, r.currency),
                "approved_value": text(r.approved_value, r.currency) if r.approved_value is not None else None,
                "remaining_after_credit": text(r.remaining_after_credit, r.currency) if r.remaining_after_credit is not None else None,
                "calculation_detail": r.calculation_detail, "created_at": r.created_at.isoformat()} for r, c, ast in (await db.execute(stmt)).all()])


@router.post("/returns", status_code=201)
async def record_return(body: ReturnIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-102: Records voluntary return condition and custody without clearing debt; asset stays unavailable for resale."""
    c = await load_contract(db, scope, body.contract_id, lock=True)
    if c.status != "ACTIVE":
        raise conflict("CONTRACT_NOT_ACTIVE", "Only active agreements can record a voluntary asset return", "មានតែកិច្ចសន្យាសកម្មប៉ុណ្ណោះដែលអាចកត់ត្រាការប្រគល់ទំនិញវិញ")
    asset = await locked(db, Asset, c.asset_id, "Asset")
    dues = await active_dues(db, c.id)
    eligible_principal = sum((d.open_principal for d in dues), ZERO)
    asset.status = "RETURNED_REVIEW"  # FR-102: unavailable for resale until reviewed
    ret = AssetReturn(
        return_no=await branch_number(db, c.branch_id, "RET"), contract_id=c.id, asset_id=asset.id, branch_id=c.branch_id,
        currency=c.currency, condition=body.condition, custody_location=body.custody_location,
        inspection_note=body.inspection_note, status="RECEIVED", eligible_principal=eligible_principal, created_by=user.id,
    )
    db.add(ret)
    await db.flush()
    await audit(db, request, user, "RECORD_RETURN", ret, new={"asset_status": "RETURNED_REVIEW", "eligible_principal": text(eligible_principal, c.currency)})
    await db.commit()
    return ok({"id": str(ret.id), "return_no": ret.return_no, "status": ret.status, "asset_status": asset.status,
               "eligible_principal": text(eligible_principal, c.currency)})


@router.post("/returns/{return_id}/value")
async def value_return(return_id: uuid.UUID, body: ValueReturnIn, request: Request, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-103: Approves return valuation independently with customer-visible calculation."""
    ret = await locked(db, AssetReturn, return_id, "Asset return")
    scope.check(ret.branch_id, "Asset return")
    if ret.status != "RECEIVED":
        raise conflict("ALREADY_VALUED", "Return is already valued or applied", "ការប្រគល់ទំនិញនេះត្រូវបានវាយតម្លៃរួចហើយ")
    await assert_independent(db, user, ret.created_by)
    val = exact(body.approved_value, ret.currency, positive=True)
    if val > ret.eligible_principal:
        raise unprocessable("VALUE_EXCEEDS_PRINCIPAL", "Approved return value cannot exceed eligible principal", "តម្លៃវាយតម្លៃមិនអាចលើសពីប្រាក់ដើមនៅសល់")
    rem = ret.eligible_principal - val
    ret.approved_value, ret.remaining_after_credit = val, rem
    ret.valued_by, ret.valued_at, ret.approved_by, ret.approved_at = user.id, now(), user.id, now()
    ret.status = "VALUED"
    ret.calculation_detail = {
        "eligible_principal": text(ret.eligible_principal, ret.currency),
        "approved_return_credit": text(val, ret.currency),
        "remaining_principal": text(rem, ret.currency),
        "reason": body.reason,
    }
    await audit(db, request, user, "VALUE_RETURN", ret, new=ret.calculation_detail, reason=body.reason)
    await db.commit()
    return ok({"id": str(ret.id), "status": ret.status, "calculation_detail": ret.calculation_detail})


@router.post("/returns/{return_id}/apply")
async def apply_return_credit(return_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-103: Applies approved return credit against eligible principal with balanced journal."""
    ret = await locked(db, AssetReturn, return_id, "Asset return")
    c = await load_contract(db, scope, ret.contract_id, lock=True)
    if ret.status != "VALUED" or ret.approved_value is None:
        raise conflict("NOT_VALUED", "Return must be valued and approved before applying", "ត្រូវវាយតម្លៃ និងអនុម័តជាមុនសិន")
    dues = await active_dues(db, c.id, lock=True)
    to_apply = ret.approved_value
    for d in dues:
        if to_apply <= 0:
            break
        part = min(to_apply, d.open_principal)
        if part > 0:
            d.principal_paid += part
            if d.open_amount == 0:
                d.status = "PAID"
            elif d.principal_paid + d.charge_paid > 0:
                d.status = "PARTIAL"
            to_apply -= part
    c.ledger_seq += 1
    ret.status, ret.applied_at = "APPLIED", now()
    await ledger.post_journal(
        db, branch_id=c.branch_id, currency=c.currency, source_type="RETURN_CREDIT", source_id=ret.id,
        contract_id=c.id, memo=f"Return credit {ret.return_no} on {c.contract_no}", user_id=user.id,
        lines=[(ledger.RETURNED_INVENTORY, ret.approved_value, ZERO), (ledger.PRINCIPAL, ZERO, ret.approved_value)],
    )
    await arrears.recompute(db, [c.id])
    remaining = sum((d.open_principal for d in dues), ZERO)
    await audit(db, request, user, "APPLY_RETURN", ret, new={"applied": text(ret.approved_value, c.currency), "remaining_principal": text(remaining, c.currency)})
    await db.commit()
    return ok({"id": str(ret.id), "status": ret.status, "applied_credit": text(ret.approved_value, c.currency), "remaining_principal": text(remaining, c.currency)})


@router.post("/returns/{return_id}/release-resale")
async def release_return_for_resale(return_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    ret = await locked(db, AssetReturn, return_id, "Asset return")
    scope.check(ret.branch_id, "Asset return")
    if ret.status not in ("VALUED", "APPLIED"):
        raise conflict("NOT_REVIEWED", "Asset must be reviewed and valued before releasing for resale", "ទំនិញត្រូវពិនិត្យ និងវាយតម្លៃមុនពេលអនុញ្ញាតឱ្យលក់វិញ")
    asset = await locked(db, Asset, ret.asset_id, "Asset")
    asset.status = "AVAILABLE"
    ret.status = "RELEASED_FOR_RESALE"
    await audit(db, request, user, "RELEASE_RESALE", ret, new={"asset_status": "AVAILABLE"})
    await db.commit()
    return ok({"id": str(ret.id), "status": ret.status, "asset_status": asset.status})


# ================================================================================================
# LOSS RECOGNITION (FR-104)
# ================================================================================================

@router.get("/loss-cases")
async def list_loss_cases(_: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(LossCase, Contract, Customer).join(Contract, Contract.id == LossCase.contract_id)
                       .join(Customer, Customer.id == Contract.customer_id).order_by(LossCase.created_at.desc()).limit(200), LossCase.branch_id)
    return ok([{"id": str(x.id), "case_no": x.case_no, "contract_id": str(c.id), "contract_no": c.contract_no,
                "customer_name_en": k.name_en, "customer_name_km": k.name_km, "currency": x.currency,
                "eligible_principal": text(x.eligible_principal, x.currency), "write_off_amount": text(x.write_off_amount, x.currency),
                "decision": x.decision, "reason": x.reason, "status": x.status, "created_at": x.created_at.isoformat()} for x, c, k in (await db.execute(stmt)).all()])


@router.post("/loss-cases", status_code=201)
async def propose_loss_case(body: LossCaseIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-104: Propose accounting write-off or contractual forgiveness separately."""
    c = await load_contract(db, scope, body.contract_id)
    dues = await active_dues(db, c.id)
    eligible = sum((d.open_principal for d in dues), ZERO)
    amt = exact(body.write_off_amount, c.currency, positive=True)
    if amt > eligible:
        raise unprocessable("EXCEEDS_PRINCIPAL", "Write-off amount cannot exceed eligible principal", "ចំនួនកាត់ចោលមិនអាចលើសពីប្រាក់ដើមនៅសល់")
    lc = LossCase(
        case_no=await branch_number(db, c.branch_id, "LOS"), contract_id=c.id, branch_id=c.branch_id,
        currency=c.currency, eligible_principal=eligible, write_off_amount=amt, decision=body.decision,
        reason=body.reason, status="PROPOSED", created_by=user.id,
    )
    db.add(lc)
    await db.flush()
    await audit(db, request, user, "PROPOSE_LOSS_CASE", lc, new={"decision": lc.decision, "amount": text(amt, c.currency)}, reason=body.reason)
    await db.commit()
    return ok({"id": str(lc.id), "case_no": lc.case_no, "status": lc.status, "decision": lc.decision})


@router.post("/loss-cases/{case_id}/decide")
async def decide_loss_case(case_id: uuid.UUID, body: Reason, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    lc = await locked(db, LossCase, case_id, "Loss case")
    scope.check(lc.branch_id, "Loss case")
    if lc.status != "PROPOSED":
        raise conflict("ALREADY_REVIEWED", "Already decided", "បានសម្រេចរួចហើយ")
    await assert_independent(db, user, lc.created_by)
    lc.status = "APPROVED" if accept else "REJECTED"
    lc.approved_by, lc.approved_at, lc.approval_note = user.id, now(), body.reason
    await audit(db, request, user, "DECIDE_LOSS_CASE", lc, new={"status": lc.status}, reason=body.reason)
    await db.commit()
    return ok({"id": str(lc.id), "status": lc.status})


@router.post("/loss-cases/{case_id}/record")
async def record_loss_case(case_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-104: Records accounting write-off journal without marking the contract SETTLED or issuing a paid certificate."""
    lc = await locked(db, LossCase, case_id, "Loss case")
    c = await load_contract(db, scope, lc.contract_id, lock=True)
    if lc.status != "APPROVED":
        raise conflict("NOT_APPROVED", "Loss case must be approved before recording", "ករណីខាតបង់ត្រូវអនុម័តជាមុនសិន")
    lc.status, lc.recorded_by, lc.recorded_at = "RECORDED", user.id, now()
    credit_acct = ledger.LOSS_ALLOWANCE if lc.decision == "ACCOUNTING_WRITE_OFF" else ledger.PRINCIPAL
    await ledger.post_journal(
        db, branch_id=c.branch_id, currency=c.currency, source_type="LOSS_WRITE_OFF", source_id=lc.id,
        contract_id=c.id, memo=f"{lc.decision} {lc.case_no} on {c.contract_no}", user_id=user.id,
        lines=[(ledger.CREDIT_LOSS, lc.write_off_amount, ZERO), (credit_acct, ZERO, lc.write_off_amount)],
    )
    # FR-104: Accounting write-off NEVER marks contract SETTLED and NEVER issues a paid certificate!
    await audit(db, request, user, "RECORD_LOSS_CASE", lc, new={"decision": lc.decision, "contract_status": c.status})
    await db.commit()
    return ok({"id": str(lc.id), "status": lc.status, "decision": lc.decision, "contract_status": c.status})
