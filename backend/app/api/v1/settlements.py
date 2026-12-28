"""ARR Phase 2 (FR-077, FR-078, FR-080) and SET Early Payoff & Closure (FR-089 to FR-096)."""
from datetime import date, timedelta
from decimal import Decimal
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.contracts import load as load_contract
from app.api.v1.org import Body, Reason
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, not_found, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver
from app.models.contracts import Contract, Due, Schedule
from app.models.collections import CollectionCase, DisputeCase, ReminderMessage
from app.models.customers import Customer
from app.models.payments import Allocation, Credit, GatewayEvent, Intent, Payment, Receipt
from app.models.plans import PlanVersion, Quote
from app.models.settlement import (
    ChargePause, ChargeRule, ChargeWaiver, ClearanceCertificate, ContractClosure,
    DocumentRelease, LateAssessment, PayoffQuote, PayoffRebate,
)
from app.schemas.common import ok
from app.services import arrears, ledger
from app.services.clock import aware, now, today
from app.services.common import get_system_settings
from app.services.documents import clearance_pdf
from app.services.money import ZERO, check_currency, exact, round_money, text
from app.services.payments import FUNDS, active_dues, active_schedule
from app.services.store import audit, branch_number, locked

router = APIRouter(tags=["Settlements & Charges"])
MS = "settlements"
MA = "arrears"


# ================================================================================================
# ARR PHASE 2: CHARGE RULES, ASSESSMENTS, WAIVERS, PAUSES (FR-076, FR-077, FR-078, FR-080)
# ================================================================================================

class ChargeRuleIn(Body):
    code: str = Field(..., min_length=2, max_length=40)
    branch_id: Optional[uuid.UUID] = None
    plan_id: Optional[uuid.UUID] = None
    currency: str = Field(..., pattern="^(USD|KHR)$")
    rule_type: str = Field(..., pattern="^(FIXED|PERCENT)$")
    amount_or_rate: Decimal
    cap_amount: Decimal
    grace_days: int = Field(3, ge=0, le=60)
    review_reference: Optional[str] = Field(None, max_length=120)


class RunAssessIn(Body):
    period_key: Optional[str] = Field(None, max_length=30)
    as_of: Optional[date] = None
    contract_id: Optional[uuid.UUID] = None


class WaiverIn(Reason):
    assessment_id: uuid.UUID
    amount: Decimal


@router.get("/charge-rules")
async def list_charge_rules(_: CurrentUser = Depends(require_permission(MA, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ChargeRule).order_by(ChargeRule.created_at.desc()).limit(200))).scalars().all()
    return ok([{"id": str(r.id), "code": r.code, "branch_id": str(r.branch_id) if r.branch_id else None, "plan_id": str(r.plan_id) if r.plan_id else None,
                "currency": r.currency, "rule_type": r.rule_type, "amount_or_rate": str(r.amount_or_rate), "cap_amount": text(r.cap_amount, r.currency),
                "grace_days": r.grace_days, "status": r.status, "review_reference": r.review_reference, "created_at": r.created_at.isoformat()} for r in rows])


@router.post("/charge-rules", status_code=201)
async def create_charge_rule(body: ChargeRuleIn, request: Request, user: CurrentUser = Depends(require_permission(MA, "create")), db: AsyncSession = Depends(get_db)):
    check_currency(body.currency)
    if body.amount_or_rate <= 0 or body.cap_amount <= 0:
        raise unprocessable("INVALID_RULE", "Amount/rate and cap must be positive", "ចំនួន និងដែនកំណត់ត្រូវតែធំជាងសូន្យ")
    rule = ChargeRule(
        code=body.code.strip().upper(), branch_id=body.branch_id, plan_id=body.plan_id, currency=body.currency,
        rule_type=body.rule_type, amount_or_rate=body.amount_or_rate, cap_amount=exact(body.cap_amount, body.currency, positive=True),
        grace_days=body.grace_days, review_reference=body.review_reference, status="DRAFT", created_by=user.id,
    )
    db.add(rule)
    await db.flush()
    await audit(db, request, user, "CREATE_CHARGE_RULE", rule, new={"code": rule.code})
    await db.commit()
    return ok({"id": str(rule.id), "code": rule.code, "status": rule.status})


@router.post("/charge-rules/{rule_id}/approve")
async def approve_charge_rule(rule_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_approver(MA)), db: AsyncSession = Depends(get_db)):
    rule = await locked(db, ChargeRule, rule_id, "Charge rule")
    if rule.status != "DRAFT":
        raise conflict("RULE_NOT_DRAFT", "Only draft rules can be approved", "មានតែច្បាប់ព្រាងប៉ុណ្ណោះដែលអាចអនុម័តបាន")
    await assert_independent(db, user, rule.created_by)
    rule.status, rule.approved_by, rule.approved_at = "ACTIVE", user.id, now()
    if not rule.review_reference:
        rule.review_reference = body.reason[:120]
    await audit(db, request, user, "APPROVE_CHARGE_RULE", rule, new={"status": "ACTIVE"}, reason=body.reason)
    await db.commit()
    return ok({"id": str(rule.id), "status": rule.status})


async def _matching_rule(db: AsyncSession, branch_id: uuid.UUID, plan_id: Optional[uuid.UUID], currency: str) -> Optional[ChargeRule]:
    rules = (await db.execute(select(ChargeRule).where(ChargeRule.status == "ACTIVE", ChargeRule.currency == currency))).scalars().all()
    for r in rules:
        if r.branch_id == branch_id and (r.plan_id is None or r.plan_id == plan_id):
            return r
    for r in rules:
        if r.branch_id is None and (r.plan_id is None or r.plan_id == plan_id):
            return r
    return None


@router.get("/assessments")
async def list_assessments(contract_id: Optional[uuid.UUID] = None, _: CurrentUser = Depends(require_permission(MA, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(LateAssessment, Contract, Customer).join(Contract, Contract.id == LateAssessment.contract_id)
                       .join(Customer, Customer.id == Contract.customer_id).order_by(LateAssessment.created_at.desc()).limit(300), LateAssessment.branch_id)
    if contract_id:
        stmt = stmt.where(LateAssessment.contract_id == contract_id)
    return ok([{"id": str(a.id), "assessment_no": a.assessment_no, "contract_id": str(c.id), "contract_no": c.contract_no,
                "due_id": str(a.due_id), "customer_name_en": k.name_en, "customer_name_km": k.name_km, "currency": a.currency,
                "period_key": a.period_key, "assessed_on": a.assessed_on.isoformat(), "amount": text(a.amount, a.currency),
                "waived_amount": text(a.waived_amount, a.currency), "paid_amount": text(a.paid_amount, a.currency),
                "open_amount": text(a.open_amount, a.currency), "status": a.status} for a, c, k in (await db.execute(stmt)).all()])


@router.post("/assessments/run")
async def run_assessments(body: RunAssessIn, request: Request, user: CurrentUser = Depends(require_permission(MA, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-076, FR-077, FR-080: Idempotent, non-compounding late charge assessment respecting grace, caps, and dispute pauses."""
    day = body.as_of or today()
    period_key = (body.period_key or day.strftime("%Y-%m")).strip()
    stmt = scope.where(select(Contract, Quote, PlanVersion).join(Quote, Quote.id == Contract.quote_id)
                       .join(PlanVersion, PlanVersion.id == Quote.plan_version_id).where(Contract.status == "ACTIVE"), Contract.branch_id)
    if body.contract_id:
        stmt = stmt.where(Contract.id == body.contract_id)
    created, skipped_paused, skipped_existing = 0, 0, 0
    for contract, _, pv in (await db.execute(stmt)).all():
        rule = await _matching_rule(db, contract.branch_id, pv.plan_id, contract.currency)
        if not rule:
            continue
        pauses = (await db.execute(select(ChargePause).where(ChargePause.contract_id == contract.id, ChargePause.is_active.is_(True)))).scalars().all()
        contract_paused = any(p.due_id is None for p in pauses)
        paused_due_ids = {p.due_id for p in pauses if p.due_id is not None}
        dues = await active_dues(db, contract.id)
        for due in dues:
            if due.open_amount <= 0 or due.effective_date >= day:
                continue
            days_late = (day - due.effective_date).days
            if days_late <= max(rule.grace_days, pv.grace_days):
                continue
            if contract_paused or due.id in paused_due_ids:
                skipped_paused += 1
                continue
            exists = await db.scalar(select(LateAssessment.id).where(LateAssessment.due_id == due.id, LateAssessment.period_key == period_key))
            if exists:
                skipped_existing += 1
                continue
            # FR-077: Non-compounding — base is ONLY due.open_principal (never includes prior fees!)
            prior_total = round_money(Decimal(await db.scalar(select(func.coalesce(func.sum(LateAssessment.amount), 0)).where(LateAssessment.due_id == due.id))), contract.currency)
            remaining_cap = rule.cap_amount - prior_total
            if remaining_cap <= 0:
                continue
            raw = rule.amount_or_rate if rule.rule_type == "FIXED" else due.open_principal * rule.amount_or_rate
            fee = min(round_money(raw, contract.currency), remaining_cap)
            if fee <= 0:
                continue
            row = LateAssessment(
                assessment_no=await branch_number(db, contract.branch_id, "FEE"),
                contract_id=contract.id, due_id=due.id, branch_id=contract.branch_id, rule_id=rule.id,
                currency=contract.currency, period_key=period_key, assessed_on=day,
                base_amount=due.open_principal, amount=fee, created_by=user.id,
            )
            db.add(row)
            await db.flush()
            await ledger.post_journal(
                db, branch_id=contract.branch_id, currency=contract.currency, source_type="LATE_FEE", source_id=row.id,
                contract_id=contract.id, memo=f"Late charge {row.assessment_no} on {contract.contract_no}", user_id=user.id,
                lines=[(ledger.LATE_FEE, fee, ZERO), (ledger.LATE_INCOME, ZERO, fee)],
            )
            created += 1
    await db.commit()
    return ok({"created": created, "skipped_paused": skipped_paused, "skipped_existing": skipped_existing, "period_key": period_key})


@router.get("/waivers")
async def list_waivers(_: CurrentUser = Depends(require_permission(MA, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(ChargeWaiver, Contract, LateAssessment).join(Contract, Contract.id == ChargeWaiver.contract_id)
                       .join(LateAssessment, LateAssessment.id == ChargeWaiver.assessment_id).order_by(ChargeWaiver.created_at.desc()).limit(300), ChargeWaiver.branch_id)
    return ok([{"id": str(w.id), "waiver_no": w.waiver_no, "assessment_id": str(a.id), "assessment_no": a.assessment_no,
                "contract_id": str(c.id), "contract_no": c.contract_no, "currency": w.currency, "amount": text(w.amount, w.currency),
                "reason": w.reason, "status": w.status, "created_at": w.created_at.isoformat()} for w, c, a in (await db.execute(stmt)).all()])


@router.post("/waivers", status_code=201)
async def request_waiver(body: WaiverIn, request: Request, user: CurrentUser = Depends(require_permission(MA, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-078: Request waiver of a late assessment with mandatory reason."""
    assessment = await locked(db, LateAssessment, body.assessment_id, "Late assessment")
    scope.check(assessment.branch_id, "Late assessment")
    amount = exact(body.amount, assessment.currency, positive=True)
    if amount > assessment.open_amount:
        raise unprocessable("WAIVER_EXCEEDS_FEE", "Waiver cannot exceed open late charge", "ការលើកលែងមិនអាចលើសពីពិន័យដែលនៅសល់")
    waiver = ChargeWaiver(
        waiver_no=await branch_number(db, assessment.branch_id, "WAV"), assessment_id=assessment.id,
        contract_id=assessment.contract_id, branch_id=assessment.branch_id, currency=assessment.currency,
        amount=amount, reason=body.reason, status="REQUESTED", created_by=user.id,
    )
    db.add(waiver)
    await db.flush()
    await audit(db, request, user, "REQUEST_WAIVER", waiver, new={"amount": text(amount, assessment.currency)}, reason=body.reason)
    await db.commit()
    return ok({"id": str(waiver.id), "waiver_no": waiver.waiver_no, "status": waiver.status})


@router.post("/waivers/{waiver_id}/decide")
async def decide_waiver(waiver_id: uuid.UUID, body: Reason, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver(MA)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-078: Independent approver approves or rejects a fee waiver. Never alters principal or due dates."""
    waiver = await locked(db, ChargeWaiver, waiver_id, "Charge waiver")
    scope.check(waiver.branch_id, "Charge waiver")
    if waiver.status != "REQUESTED":
        raise conflict("ALREADY_REVIEWED", "Already decided", "បានសម្រេចរួចហើយ")
    await assert_independent(db, user, waiver.created_by)
    waiver.approved_by, waiver.approved_at, waiver.decision_note = user.id, now(), body.reason
    if accept:
        assessment = await locked(db, LateAssessment, waiver.assessment_id, "Late assessment")
        if waiver.amount > assessment.open_amount:
            raise conflict("WAIVER_EXCEEDS_FEE", "Open late charge is now smaller than this waiver", "ពិន័យនៅសល់តិចជាងការលើកលែងនេះ")
        assessment.waived_amount += waiver.amount
        if assessment.open_amount == 0:
            assessment.status = "WAIVED"
        waiver.status = "APPROVED"
        await ledger.post_journal(
            db, branch_id=waiver.branch_id, currency=waiver.currency, source_type="FEE_WAIVER", source_id=waiver.id,
            contract_id=waiver.contract_id, memo=f"Waiver {waiver.waiver_no}", user_id=user.id,
            lines=[(ledger.FEE_WAIVER, waiver.amount, ZERO), (ledger.LATE_FEE, ZERO, waiver.amount)],
        )
    else:
        waiver.status = "REJECTED"
    await audit(db, request, user, "DECIDE_WAIVER", waiver, new={"status": waiver.status}, reason=body.reason)
    await db.commit()
    return ok({"id": str(waiver.id), "status": waiver.status})


# ================================================================================================
# SET: EARLY PAYOFF QUOTES, REBATES, CLOSURE, CLEARANCE, RELEASE (FR-089 to FR-096)
# ================================================================================================

class PayoffQuoteIn(Body):
    contract_id: uuid.UUID
    as_of: Optional[date] = None
    rebate_amount: Decimal = ZERO
    valid_days: int = Field(3, ge=1, le=30)


class RebateIn(Reason):
    quote_id: uuid.UUID
    amount: Decimal


class SettlePayoffIn(Body):
    method: str = Field(..., pattern="^(CASH|KHQR|MANUAL)$")
    amount: Decimal
    reference: Optional[str] = Field(None, max_length=80)


class ClosureIn(Body):
    contract_id: uuid.UUID


class ReleaseIn(Body):
    closure_id: uuid.UUID
    document_type: str = Field(..., pattern="^(TITLE_DEED|WARRANTY|REGISTRATION_CARD|OTHER)$")
    document_ref: Optional[str] = Field(None, max_length=120)


class AcknowledgeReleaseIn(Body):
    recipient_name: str = Field(..., min_length=2, max_length=150)
    recipient_id_ref: str = Field(..., min_length=2, max_length=80)
    acknowledgment_ref: str = Field(..., min_length=2, max_length=200)


def _quote_view(q: PayoffQuote, contract: Contract, schedule_version: int) -> dict:
    c = q.currency
    stale = q.status == "ACTIVE" and (contract.ledger_seq != q.ledger_seq or schedule_version != q.schedule_version or aware(q.expires_at) <= now())
    eff_status = "INVALIDATED" if stale else q.status
    return {
        "id": str(q.id), "quote_no": q.quote_no, "contract_id": str(q.contract_id), "contract_no": contract.contract_no,
        "currency": c, "as_of": q.as_of.isoformat(), "schedule_version": q.schedule_version, "ledger_seq": q.ledger_seq,
        "outstanding_principal": text(q.outstanding_principal, c),
        "earned_unpaid_charges": text(q.earned_unpaid_charges, c),
        "unearned_charges": text(q.unearned_charges, c),
        "rebate_amount": text(q.rebate_amount, c),
        "late_charges": text(q.late_charges, c),
        "approved_adjustments": text(q.approved_adjustments, c),
        "available_credits": text(q.available_credits, c),
        "total_payable": text(q.total_payable, c),
        "expires_at": q.expires_at.isoformat(), "status": eff_status, "is_valid": eff_status == "ACTIVE",
        "created_at": q.created_at.isoformat(),
    }


@router.get("/payoff-quotes")
async def list_payoff_quotes(contract_id: Optional[uuid.UUID] = None, _: CurrentUser = Depends(require_permission(MS, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(PayoffQuote, Contract).join(Contract, Contract.id == PayoffQuote.contract_id)
                       .order_by(PayoffQuote.created_at.desc()).limit(200), PayoffQuote.branch_id)
    if contract_id:
        stmt = stmt.where(PayoffQuote.contract_id == contract_id)
    items = []
    for q, c in (await db.execute(stmt)).all():
        sched = await active_schedule(db, c.id)
        items.append(_quote_view(q, c, sched.version if sched else q.schedule_version))
    return ok(items)


@router.post("/payoff-quotes", status_code=201)
async def create_payoff_quote(body: PayoffQuoteIn, request: Request, user: CurrentUser = Depends(require_permission(MS, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-089, FR-090, FR-091: Preview & bind early payoff quote to as_of, schedule version, and ledger watermark."""
    c = await load_contract(db, scope, body.contract_id, lock=True)
    if c.status != "ACTIVE":
        raise conflict("CONTRACT_NOT_ACTIVE", "Early payoff quotes are only for active agreements", "សម្រង់បង់ផ្តាច់មានសម្រាប់តែកិច្ចសន្យាសកម្មប៉ុណ្ណោះ")
    sched = await active_schedule(db, c.id)
    if not sched:
        raise conflict("NO_SCHEDULE", "No active schedule found", "មិនមានកាលវិភាគសកម្មទេ")
    dues = await active_dues(db, c.id)
    as_of = body.as_of or today()
    outstanding_principal = sum((d.open_principal for d in dues), ZERO)
    earned_unpaid_charges = sum((d.open_charge for d in dues if d.effective_date <= as_of), ZERO)
    unearned_charges = sum((d.open_charge for d in dues if d.effective_date > as_of), ZERO)
    rebate = exact(body.rebate_amount, c.currency) if body.rebate_amount else ZERO
    if rebate < 0 or rebate > unearned_charges:
        raise unprocessable("INVALID_REBATE", f"Rebate cannot exceed unearned charges ({text(unearned_charges, c)} {c.currency})", "ការបញ្ចុះការប្រាក់មិនអាចលើសពីការប្រាក់មិនទាន់ដល់កំណត់")
    late_rows = (await db.execute(select(LateAssessment).where(LateAssessment.contract_id == c.id, LateAssessment.status == "ASSESSED"))).scalars().all()
    late_charges = sum((a.open_amount for a in late_rows), ZERO)
    credit_rows = (await db.execute(select(Credit).where(Credit.contract_id == c.id, Credit.remaining > 0))).scalars().all()
    available_credits = sum((cr.remaining - cr.reserved for cr in credit_rows), ZERO)
    # FR-090: unearned_charges - rebate (no double subtraction)
    gross = outstanding_principal + earned_unpaid_charges + (unearned_charges - rebate) + late_charges
    total_payable = max(ZERO, round_money(gross - available_credits, c.currency))
    quote = PayoffQuote(
        quote_no=await branch_number(db, c.branch_id, "POQ"), contract_id=c.id, branch_id=c.branch_id,
        currency=c.currency, as_of=as_of, schedule_version=sched.version, ledger_seq=c.ledger_seq,
        outstanding_principal=outstanding_principal, earned_unpaid_charges=earned_unpaid_charges,
        unearned_charges=unearned_charges, rebate_amount=rebate, late_charges=late_charges,
        approved_adjustments=ZERO, available_credits=available_credits, total_payable=total_payable,
        expires_at=now() + timedelta(days=body.valid_days), status="ACTIVE", created_by=user.id,
    )
    db.add(quote)
    await db.flush()
    await audit(db, request, user, "CREATE_PAYOFF_QUOTE", quote, new={"total_payable": text(total_payable, c.currency), "ledger_seq": c.ledger_seq})
    await db.commit()
    return ok(_quote_view(quote, c, sched.version))


@router.get("/payoff-quotes/{quote_id}")
async def get_payoff_quote(quote_id: uuid.UUID, _: CurrentUser = Depends(require_permission(MS, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    q = await db.get(PayoffQuote, quote_id)
    if not q:
        raise not_found("Payoff quote")
    c = await load_contract(db, scope, q.contract_id)
    sched = await active_schedule(db, c.id)
    return ok(_quote_view(q, c, sched.version if sched else q.schedule_version))


@router.post("/rebates", status_code=201)
async def request_rebate(body: RebateIn, request: Request, user: CurrentUser = Depends(require_permission(MS, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-SET-02 / FR-090: Request early-settlement rebate on a payoff quote."""
    q = await locked(db, PayoffQuote, body.quote_id, "Payoff quote")
    c = await load_contract(db, scope, q.contract_id)
    amount = exact(body.amount, q.currency, positive=True)
    if amount > q.unearned_charges:
        raise unprocessable("REBATE_EXCEEDS_UNEARNED", "Rebate cannot exceed unearned charges", "ការបញ្ចុះមិនអាចលើសពីការប្រាក់មិនទាន់ដល់កំណត់")
    reb = PayoffRebate(quote_id=q.id, contract_id=c.id, branch_id=c.branch_id, currency=q.currency, amount=amount, reason=body.reason, status="REQUESTED", created_by=user.id)
    db.add(reb)
    await db.flush()
    await audit(db, request, user, "REQUEST_REBATE", reb, new={"amount": text(amount, q.currency)}, reason=body.reason)
    await db.commit()
    return ok({"id": str(reb.id), "quote_id": str(q.id), "status": reb.status, "amount": text(reb.amount, q.currency)})


@router.post("/rebates/{rebate_id}/decide")
async def decide_rebate(rebate_id: uuid.UUID, body: Reason, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver(MS)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-090: Approves rebate without double subtraction and updates quote total."""
    reb = await locked(db, PayoffRebate, rebate_id, "Payoff rebate")
    scope.check(reb.branch_id, "Payoff rebate")
    if reb.status != "REQUESTED":
        raise conflict("ALREADY_REVIEWED", "Already decided", "បានសម្រេចរួចហើយ")
    await assert_independent(db, user, reb.created_by)
    reb.approved_by, reb.approved_at = user.id, now()
    if accept:
        q = await locked(db, PayoffQuote, reb.quote_id, "Payoff quote")
        if reb.amount > q.unearned_charges:
            raise unprocessable("REBATE_EXCEEDS_UNEARNED", "Rebate exceeds unearned charges", "ការបញ្ចុះលើសពីការប្រាក់មិនទាន់ដល់កំណត់")
        reb.status = "APPROVED"
        # FR-090: Set rebate_amount directly (never subtract twice!)
        q.rebate_amount = reb.amount
        gross = q.outstanding_principal + q.earned_unpaid_charges + (q.unearned_charges - q.rebate_amount) + q.late_charges + q.approved_adjustments
        q.total_payable = max(ZERO, round_money(gross - q.available_credits, q.currency))
    else:
        reb.status = "REJECTED"
    await audit(db, request, user, "DECIDE_REBATE", reb, new={"status": reb.status}, reason=body.reason)
    await db.commit()
    return ok({"id": str(reb.id), "status": reb.status})


async def _stop_collections_on_settlement(db: AsyncSession, contract_id: uuid.UUID) -> None:
    """FR-088: Stop outstanding collection tasks and cancel queued reminders while preserving contact history."""
    cases = (await db.execute(select(CollectionCase).where(CollectionCase.contract_id == contract_id, CollectionCase.status != "CLOSED"))).scalars().all()
    for cs in cases:
        cs.status, cs.closed_at, cs.close_reason = "CLOSED", now(), "Verified settlement"
    msgs = (await db.execute(select(ReminderMessage).where(ReminderMessage.contract_id == contract_id, ReminderMessage.status == "QUEUED"))).scalars().all()
    for m in msgs:
        m.status, m.suppress_reason = "CANCELLED", "Contract settled"


@router.post("/payoff-quotes/{quote_id}/settle")
async def settle_payoff_quote(quote_id: uuid.UUID, body: SettlePayoffIn, request: Request, user: CurrentUser = Depends(require_permission(MS, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-091, FR-092: Settles quote only if watermark matches and verified funds leave zero residual."""
    q = await locked(db, PayoffQuote, quote_id, "Payoff quote")
    c = await load_contract(db, scope, q.contract_id, lock=True)
    sched = await active_schedule(db, c.id)
    if q.status != "ACTIVE":
        raise conflict("QUOTE_NOT_ACTIVE", "This payoff quote is no longer active", "សម្រង់បង់ផ្តាច់នេះលែងសកម្មហើយ")
    # FR-091: Watermark & expiry check
    if c.ledger_seq != q.ledger_seq or (sched and sched.version != q.schedule_version) or aware(q.expires_at) <= now():
        q.status = "INVALIDATED"
        await db.commit()
        raise conflict("QUOTE_INVALIDATED", "An intervening change invalidated this quote. Issue a new quote", "មានការផ្លាស់ប្តូរចន្លោះពេល សម្រង់ចាស់លែងមានសុពលភាព")
    # FR-092: Exact funds required — even 1 cent short leaves agreement open!
    amount = exact(body.amount, c.currency)
    if amount < q.total_payable:
        raise unprocessable("PAYOFF_SHORTFALL", f"Short payment: {text(q.total_payable - amount, c.currency)} {c.currency} still required to settle",
                            "ប្រាក់បង់មិនគ្រប់ចំនួនបង់ផ្តាច់ទេ កិច្ចសន្យានៅតែបើក")
    if amount > q.total_payable:
        raise unprocessable("PAYOFF_OVERPAYMENT", f"Exact payoff amount is {text(q.total_payable, c.currency)} {c.currency}",
                            "សូមបង់ចំនួនពិតប្រាកដនៃសម្រង់បង់ផ្តាច់")
    dues = await active_dues(db, c.id, lock=True)
    payment = Payment(
        reference=await branch_number(db, c.branch_id, "PAY"), contract_id=c.id, branch_id=c.branch_id,
        purpose="PAYOFF", method=body.method, currency=c.currency, amount=amount,
        event_at=now(), business_date=today(), advance=True, status="POSTED", created_by=user.id,
    )
    db.add(payment)
    await db.flush()
    # Apply available free credits first
    credits = (await db.execute(select(Credit).where(Credit.contract_id == c.id, Credit.remaining > 0).with_for_update())).scalars().all()
    credits_used = ZERO
    for cr in credits:
        free = cr.remaining - cr.reserved
        if free > 0:
            cr.remaining -= free
            credits_used += free
    # Close all dues
    c.ledger_seq += 1
    total_prin, total_chg = ZERO, ZERO
    for d in dues:
        if d.open_principal > 0:
            p_part = d.open_principal
            d.principal_paid += p_part
            total_prin += p_part
            db.add(Allocation(contract_id=c.id, payment_id=payment.id, due_id=d.id, kind="PRINCIPAL", amount=p_part, seq=c.ledger_seq, created_by=user.id))
        if d.open_charge > 0:
            c_part = d.open_charge
            d.charge_paid += c_part
            total_chg += c_part
            db.add(Allocation(contract_id=c.id, payment_id=payment.id, due_id=d.id, kind="CHARGE", amount=c_part, seq=c.ledger_seq, created_by=user.id))
        d.status = "PAID"
    # Close late assessments
    late_rows = (await db.execute(select(LateAssessment).where(LateAssessment.contract_id == c.id, LateAssessment.status == "ASSESSED").with_for_update())).scalars().all()
    total_late = ZERO
    for la in late_rows:
        open_la = la.open_amount
        if open_la > 0:
            la.paid_amount += open_la
            la.status = "PAID"
            total_late += open_la
    c.status, c.settled_at = "SETTLED", now()
    q.status = "SETTLED"
    # Balanced journal: Funds + Credits + Rebate = Principal + Charge + LateFee
    journal_lines = [
        (FUNDS[body.method], amount, ZERO),
        (ledger.CREDITS, credits_used, ZERO),
        (ledger.REBATE, q.rebate_amount, ZERO),
        (ledger.PRINCIPAL, ZERO, total_prin),
        (ledger.CHARGE, ZERO, total_chg),
        (ledger.LATE_FEE, ZERO, total_late),
    ]
    await ledger.post_journal(db, branch_id=c.branch_id, currency=c.currency, source_type="PAYOFF", source_id=payment.id,
                              contract_id=c.id, memo=f"Early payoff {q.quote_no} for {c.contract_no}", lines=journal_lines, user_id=user.id)
    receipt = Receipt(payment_id=payment.id, receipt_no=await branch_number(db, c.branch_id, "RCT"), created_by=user.id,
                      snapshot={"payment_id": str(payment.id), "reference": payment.reference, "currency": c.currency, "amount": text(amount, c.currency),
                                "contract_no": c.contract_no, "customer": c.terms["customer"], "purpose": "PAYOFF", "method": body.method,
                                "rebate_amount": text(q.rebate_amount, c.currency), "event_at": payment.event_at.isoformat(), "posted_at": now().isoformat()})
    db.add(receipt)
    closure = ContractClosure(
        closure_no=await branch_number(db, c.branch_id, "CLS"), contract_id=c.id, branch_id=c.branch_id,
        quote_id=q.id, payment_id=payment.id, status="PENDING_REVIEW", created_by=user.id,
    )
    db.add(closure)
    await db.flush()
    await _stop_collections_on_settlement(db, c.id)
    await arrears.recompute(db, [c.id])
    await audit(db, request, user, "SETTLE_PAYOFF", closure, new={"quote_no": q.quote_no, "amount": text(amount, c.currency)})
    await db.commit()
    return ok({"closure_id": str(closure.id), "closure_no": closure.closure_no, "payment_id": str(payment.id),
               "receipt_no": receipt.receipt_no, "contract_status": c.status, "closure_status": closure.status})


@router.get("/closures")
async def list_closures(_: CurrentUser = Depends(require_permission(MS, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(ContractClosure, Contract, Customer).join(Contract, Contract.id == ContractClosure.contract_id)
                       .join(Customer, Customer.id == Contract.customer_id).order_by(ContractClosure.created_at.desc()).limit(200), ContractClosure.branch_id)
    return ok([{"id": str(cl.id), "closure_no": cl.closure_no, "contract_id": str(c.id), "contract_no": c.contract_no,
                "contract_status": c.status, "customer_name_en": k.name_en, "customer_name_km": k.name_km, "currency": c.currency,
                "status": cl.status, "closed_at": cl.closed_at.isoformat() if cl.closed_at else None,
                "reopen_reason": cl.reopen_reason, "created_at": cl.created_at.isoformat()} for cl, c, k in (await db.execute(stmt)).all()])


@router.post("/closures", status_code=201)
async def open_closure(body: ClosureIn, request: Request, user: CurrentUser = Depends(require_permission(MS, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    c = await load_contract(db, scope, body.contract_id, lock=True)
    if c.status != "SETTLED":
        raise conflict("CONTRACT_NOT_SETTLED", "Only settled agreements can enter closure review", "មានតែកិច្ចសន្យាដែលបានបង់ផ្តាច់ប៉ុណ្ណោះដែលអាចបិទបាន")
    closure = ContractClosure(closure_no=await branch_number(db, c.branch_id, "CLS"), contract_id=c.id, branch_id=c.branch_id, status="PENDING_REVIEW", created_by=user.id)
    db.add(closure)
    await db.flush()
    await audit(db, request, user, "OPEN_CLOSURE", closure)
    await db.commit()
    return ok({"id": str(closure.id), "closure_no": closure.closure_no, "status": closure.status})


@router.post("/closures/{closure_id}/confirm")
async def confirm_closure(closure_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_approver(MS)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-093: Prevents closure while disputes, unconfirmed transfers, or unresolved credits remain."""
    cl = await locked(db, ContractClosure, closure_id, "Closure")
    c = await load_contract(db, scope, cl.contract_id, lock=True)
    if cl.status != "PENDING_REVIEW":
        raise conflict("CLOSURE_NOT_PENDING", "Closure is not awaiting review", "ការបិទកិច្ចសន្យាមិនស្ថិតក្នុងការពិនិត្យទេ")
    blockers = []
    open_disputes = await db.scalar(select(func.count()).select_from(DisputeCase).where(DisputeCase.contract_id == c.id, DisputeCase.status.in_(("OPEN", "UNDER_REVIEW"))))
    if open_disputes:
        blockers.append(f"{open_disputes} open financial dispute(s)")
    open_intents = await db.scalar(select(func.count()).select_from(Intent).where(Intent.contract_id == c.id, Intent.status.in_(("ACTIVE", "UNKNOWN"))))
    if open_intents:
        blockers.append(f"{open_intents} unconfirmed payment intent(s)")
    review_events = await db.scalar(select(func.count()).select_from(GatewayEvent).where(GatewayEvent.contract_id == c.id, GatewayEvent.status == "REVIEW"))
    if review_events:
        blockers.append(f"{review_events} unreviewed bank transfer(s)")
    unused_credit = round_money(Decimal(await db.scalar(select(func.coalesce(func.sum(Credit.remaining), 0)).where(Credit.contract_id == c.id, Credit.remaining > 0))), c.currency)
    if unused_credit > 0:
        blockers.append(f"Unused credit of {text(unused_credit, c.currency)} {c.currency} requires disposition")
    dues = await active_dues(db, c.id)
    if any(d.open_amount > 0 for d in dues):
        blockers.append("Remaining installment balance is not zero")
    if blockers:
        raise conflict("PENDING_ITEMS_BLOCK_CLOSURE", "Cannot close agreement: " + "; ".join(blockers), "មិនអាចបិទកិច្ចសន្យាបានទេ ព្រោះនៅមានបញ្ហាមិនទាន់ដោះស្រាយ", {"blockers": blockers})
    cl.status, cl.closed_by, cl.closed_at = "CLOSED", user.id, now()
    c.status = "CLOSED"
    await _stop_collections_on_settlement(db, c.id)
    await audit(db, request, user, "CONFIRM_CLOSURE", cl, new={"contract_status": "CLOSED"})
    await db.commit()
    return ok({"id": str(cl.id), "status": cl.status, "contract_status": c.status})


@router.post("/closures/{closure_id}/reopen")
async def reopen_closure(closure_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_approver(MS)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-096: Only an authorized approver can reopen a closed agreement for reviewed correction."""
    cl = await locked(db, ContractClosure, closure_id, "Closure")
    c = await load_contract(db, scope, cl.contract_id, lock=True)
    if cl.status != "CLOSED":
        raise conflict("NOT_CLOSED", "Only a closed agreement can be reopened", "មានតែកិច្ចសន្យាដែលបានបិទប៉ុណ្ណោះដែលអាចបើកឡើងវិញបាន")
    cl.status, cl.reopen_reason, cl.reopen_approved_by, cl.reopened_at = "REOPENED", body.reason, user.id, now()
    c.status = "ACTIVE"
    await audit(db, request, user, "REOPEN_CLOSURE", cl, new={"status": "REOPENED"}, reason=body.reason)
    await db.commit()
    return ok({"id": str(cl.id), "status": cl.status, "contract_status": c.status})


@router.get("/clearances")
async def list_clearances(_: CurrentUser = Depends(require_permission(MS, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(ClearanceCertificate).order_by(ClearanceCertificate.issued_at.desc()).limit(200), ClearanceCertificate.branch_id)
    return ok([{"id": str(x.id), "certificate_no": x.certificate_no, "closure_id": str(x.closure_id), "contract_id": str(x.contract_id),
                "agreement_no": x.agreement_no, "paid_date": x.paid_date.isoformat(), "verified_balance": text(x.verified_balance, x.currency),
                "currency": x.currency, "issued_at": x.issued_at.isoformat()} for x in (await db.execute(stmt)).scalars().all()])


@router.post("/clearances", status_code=201)
async def issue_clearance(body: Body, request: Request, closure_id: uuid.UUID, user: CurrentUser = Depends(require_permission(MS, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-094: Issues immutable clearance certificate; re-issuing returns the same original certificate reference."""
    cl = await locked(db, ContractClosure, closure_id, "Closure")
    c = await load_contract(db, scope, cl.contract_id)
    if cl.status != "CLOSED":
        raise conflict("NOT_CLOSED", "Clearance certificate requires verified financial closure", "វិញ្ញាបនបត្របង់ផ្តាច់ត្រូវការការបិទហិរញ្ញវត្ថុជាមុនសិន")
    existing = (await db.execute(select(ClearanceCertificate).where(ClearanceCertificate.closure_id == cl.id))).scalar_one_or_none()
    if existing:
        return ok({"id": str(existing.id), "certificate_no": existing.certificate_no, "agreement_no": existing.agreement_no,
                   "paid_date": existing.paid_date.isoformat(), "verified_balance": text(existing.verified_balance, existing.currency), "reprint": True})
    cert = ClearanceCertificate(
        certificate_no=await branch_number(db, c.branch_id, "CLR"), closure_id=cl.id, contract_id=c.id, branch_id=c.branch_id,
        agreement_no=c.contract_no, paid_date=(c.settled_at.date() if c.settled_at else today()),
        verified_balance=ZERO, currency=c.currency, issued_by=user.id, issued_at=now(),
        snapshot={"agreement_no": c.contract_no, "customer": c.terms["customer"], "goods": c.terms["goods"], "branch": c.terms["branch"],
                  "paid_date": (c.settled_at.date() if c.settled_at else today()).isoformat(), "verified_balance": text(ZERO, c.currency), "currency": c.currency},
        created_by=user.id,
    )
    db.add(cert)
    await db.flush()
    await audit(db, request, user, "ISSUE_CLEARANCE", cert, new={"certificate_no": cert.certificate_no})
    await db.commit()
    return ok({"id": str(cert.id), "certificate_no": cert.certificate_no, "agreement_no": cert.agreement_no,
               "paid_date": cert.paid_date.isoformat(), "verified_balance": text(cert.verified_balance, cert.currency), "reprint": False})


@router.get("/clearances/{clearance_id}/pdf")
async def download_clearance_pdf(clearance_id: uuid.UUID, locale: str = "en", _: CurrentUser = Depends(require_permission(MS, "export")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    cert = await db.get(ClearanceCertificate, clearance_id)
    if not cert:
        raise not_found("Clearance certificate")
    scope.check(cert.branch_id, "Clearance certificate")
    settings = await get_system_settings(db)
    pdf_bytes = clearance_pdf(settings, cert.certificate_no, cert.snapshot, locale=locale if locale in ("en", "km", "zh") else "en")
    return Response(content=pdf_bytes, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{cert.certificate_no}.pdf"'})


@router.get("/releases")
async def list_releases(_: CurrentUser = Depends(require_permission(MS, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(DocumentRelease, Contract).join(Contract, Contract.id == DocumentRelease.contract_id)
                       .order_by(DocumentRelease.created_at.desc()).limit(200), DocumentRelease.branch_id)
    return ok([{"id": str(r.id), "release_no": r.release_no, "closure_id": str(r.closure_id), "contract_id": str(c.id),
                "contract_no": c.contract_no, "document_type": r.document_type, "document_ref": r.document_ref,
                "status": r.status, "recipient_name": r.recipient_name, "acknowledgment_ref": r.acknowledgment_ref,
                "released_at": r.released_at.isoformat() if r.released_at else None} for r, c in (await db.execute(stmt)).all()])


@router.post("/releases", status_code=201)
async def create_release(body: ReleaseIn, request: Request, user: CurrentUser = Depends(require_permission(MS, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-095: Separate controlled document release; financial closure never fabricates ownership transfer."""
    cl = await locked(db, ContractClosure, body.closure_id, "Closure")
    scope.check(cl.branch_id, "Closure")
    if cl.status != "CLOSED":
        raise conflict("NOT_CLOSED", "Document release requires verified financial closure", "ការប្រគល់ឯកសារត្រូវការការបិទហិរញ្ញវត្ថុជាមុនសិន")
    rel = DocumentRelease(release_no=await branch_number(db, cl.branch_id, "REL"), closure_id=cl.id, contract_id=cl.contract_id,
                          branch_id=cl.branch_id, document_type=body.document_type, document_ref=body.document_ref, status="PENDING", created_by=user.id)
    db.add(rel)
    await db.flush()
    await audit(db, request, user, "CREATE_RELEASE", rel, new={"document_type": rel.document_type})
    await db.commit()
    return ok({"id": str(rel.id), "release_no": rel.release_no, "status": rel.status})


@router.post("/releases/{release_id}/acknowledge")
async def acknowledge_release(release_id: uuid.UUID, body: AcknowledgeReleaseIn, request: Request, user: CurrentUser = Depends(require_permission(MS, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    rel = await locked(db, DocumentRelease, release_id, "Document release")
    scope.check(rel.branch_id, "Document release")
    if rel.status != "PENDING":
        raise conflict("ALREADY_RELEASED", "Document was already released", "ឯកសារនេះត្រូវបានប្រគល់រួចហើយ")
    rel.recipient_name, rel.recipient_id_ref, rel.acknowledgment_ref = body.recipient_name, body.recipient_id_ref, body.acknowledgment_ref
    rel.status, rel.released_by, rel.released_at = "RELEASED", user.id, now()
    await audit(db, request, user, "ACKNOWLEDGE_RELEASE", rel, new={"recipient_name": rel.recipient_name, "acknowledgment_ref": rel.acknowledgment_ref})
    await db.commit()
    return ok({"id": str(rel.id), "release_no": rel.release_no, "status": rel.status})
