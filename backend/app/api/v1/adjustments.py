"""ALC and ARR: credits, refunds, reversals, arrears (FR-065 to FR-076)."""
from decimal import Decimal
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.contracts import load as load_contract
from app.api.v1.notifications import notify
from app.api.v1.org import Body, Reason
from app.api.v1.payments import current_shift
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver
from app.models.contracts import Arrear, Contract, Deposit
from app.models.customers import Customer
from app.models.finance import CashMove
from app.models.payments import Credit, Payment, Refund, Reversal
from app.schemas.common import ok
from app.services import arrears, ledger
from app.services.clock import now, today
from app.services.common import paginate
from app.services.money import ZERO, exact, text
from app.services.payments import apply_credit, reverse_payment
from app.services.store import audit, branch_number, locked

router = APIRouter(tags=["Adjustments"])
M = "adjustments"


class ApplyIn(Body):
    amount: Decimal
    advance: bool = False


class RefundIn(Reason):
    amount: Decimal


class PayRefundIn(Body):
    method: str = Field(..., pattern="^(CASH|BANK)$")
    reference: Optional[str] = Field(None, max_length=80)


class ReversalIn(Reason):
    payment_id: uuid.UUID


# ------------------------------------------------------------------------------------------------ credits
@router.get("/credits")
async def list_credits(open_only: bool = True, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-ALC-02"""
    stmt = scope.where(select(Credit, Contract, Customer).join(Contract, Contract.id == Credit.contract_id).join(Customer, Customer.id == Contract.customer_id).order_by(Credit.created_at.desc()).limit(300), Credit.branch_id)
    if open_only:
        stmt = stmt.where(Credit.remaining > 0)
    return ok([{"id": str(x.id), "contract_id": str(c.id), "contract_no": c.contract_no, "contract_status": c.status, "customer_name_en": k.name_en, "customer_name_km": k.name_km, "currency": x.currency,
                "amount": text(x.amount, x.currency), "remaining": text(x.remaining, x.currency), "reserved": text(x.reserved, x.currency), "free": text(x.remaining - x.reserved, x.currency),
                "created_at": x.created_at.isoformat()} for x, c, k in (await db.execute(stmt)).all()])


async def _credit(db, scope, credit_id) -> tuple[Contract, Credit]:
    found = await db.get(Credit, credit_id)
    c = await load_contract(db, scope, found.contract_id if found else credit_id, lock=True)
    return c, await locked(db, Credit, credit_id)


@router.post("/credits/{credit_id}/apply")
async def use_credit(credit_id: uuid.UUID, body: ApplyIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    c, credit = await _credit(db, scope, credit_id)
    result = await apply_credit(db, c, credit, exact(body.amount, c.currency, positive=True), body.advance, user.id)
    await audit(db, request, user, "APPLY_CREDIT", credit, new={"amount": body.amount})
    await db.commit()
    return ok(result)


@router.post("/credits/{credit_id}/refund", status_code=201)
async def request_refund(credit_id: uuid.UUID, body: RefundIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-071: the amount is reserved at once, so two requests cannot promise the same money."""
    c, credit = await _credit(db, scope, credit_id)
    amount = exact(body.amount, c.currency, positive=True)
    if amount > credit.remaining - credit.reserved:
        raise conflict("CREDIT_EXCEEDED", f"Only {text(credit.remaining - credit.reserved, c.currency)} {c.currency} is free", "លើសពីឥណទានដែលនៅសល់")
    credit.reserved += amount
    refund = Refund(refund_no=await branch_number(db, c.branch_id, "RFD"), contract_id=c.id, branch_id=c.branch_id, credit_id=credit.id, currency=c.currency, amount=amount, reason=body.reason, created_by=user.id)
    db.add(refund)
    await db.flush()
    await notify(db, title="A refund waits for approval", message=refund.refund_no, href="/alc/list?tab=refunds", role_code="FINANCE_MANAGER", category="approvals")
    await audit(db, request, user, "REQUEST_REFUND", refund, new={"amount": amount}, reason=body.reason)
    await db.commit()
    return ok({"id": str(refund.id), "refund_no": refund.refund_no, "status": refund.status})


# ------------------------------------------------------------------------------------------------ refunds
@router.get("/refunds")
async def list_refunds(status: Optional[str] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(Refund, Contract, Customer).join(Contract, Contract.id == Refund.contract_id).join(Customer, Customer.id == Contract.customer_id).order_by(Refund.created_at.desc()).limit(300), Refund.branch_id)
    if status:
        stmt = stmt.where(Refund.status == status.upper())
    return ok([{"id": str(r.id), "refund_no": r.refund_no, "contract_id": str(c.id), "contract_no": c.contract_no, "customer_name_en": k.name_en, "customer_name_km": k.name_km, "currency": r.currency,
                "amount": text(r.amount, r.currency), "source": "DEPOSIT" if r.deposit_id else "CREDIT", "reason": r.reason, "status": r.status, "paid_method": r.paid_method, "paid_reference": r.paid_reference,
                "created_at": r.created_at.isoformat()} for r, c, k in (await db.execute(stmt)).all()])


async def _refund(db, scope, refund_id):
    found = await db.get(Refund, refund_id)
    c = await load_contract(db, scope, found.contract_id if found else refund_id, lock=True)
    return c, await locked(db, Refund, refund_id)


@router.post("/refunds/{refund_id}/decide")
async def decide_refund(refund_id: uuid.UUID, body: Reason, request: Request, accept: bool, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    c, refund = await _refund(db, scope, refund_id)
    if refund.status != "REQUESTED":
        raise conflict("ALREADY_REVIEWED", "Already decided", "បានសម្រេចរួចហើយ")
    await assert_independent(db, user, refund.created_by)
    refund.status, refund.approved_by, refund.approved_at = "APPROVED" if accept else "REJECTED", user.id, now()
    if not accept:
        credit = await locked(db, Credit, refund.credit_id)
        credit.reserved -= refund.amount
    await audit(db, request, user, f"REFUND_{refund.status}", refund, reason=body.reason)
    await db.commit()
    return ok({"id": str(refund.id), "status": refund.status})


@router.post("/refunds/{refund_id}/pay")
async def pay_refund(refund_id: uuid.UUID, body: PayRefundIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """AT-07: the money leaves once. A bank refund is recorded with the bank's own reference, after it happened."""
    c, refund = await _refund(db, scope, refund_id)
    if refund.status == "PAID":
        return ok({"id": str(refund.id), "status": "PAID", "paid_reference": refund.paid_reference})
    if refund.status != "APPROVED":
        raise conflict("INVALID_STATUS_TRANSITION", f"The refund is {refund.status}", "ការសងប្រាក់មិនទាន់បានអនុម័ត")
    await assert_independent(db, user, refund.approved_by)
    if body.method == "CASH":
        shift = await current_shift(db, request, user, c.branch_id, c.currency)
        db.add(CashMove(shift_id=shift.id, kind="REFUND", amount=refund.amount, evidence_ref=refund.refund_no, refund_id=refund.id, status="CONFIRMED", confirmed_by=refund.approved_by, confirmed_at=now(),
                        created_by=user.id))
        funds = ledger.CASH
    else:
        if not user.has_permission(M, "process"):
            raise conflict("NOT_ALLOWED", "Bank refunds are recorded by the accountant", "ការសងតាមធនាគារត្រូវកត់ត្រាដោយគណនេយ្យករ")
        if not body.reference:
            raise unprocessable("REFERENCE_REQUIRED", "Enter the bank's reference of the refund", "សូមបញ្ចូលលេខយោងរបស់ធនាគារ", [{"field": "reference"}])
        funds = ledger.BANK
    if refund.credit_id:
        credit = await locked(db, Credit, refund.credit_id)
        credit.remaining -= refund.amount
        credit.reserved -= refund.amount
        source = ledger.CREDITS
    else:
        deposit = await locked(db, Deposit, refund.deposit_id)
        deposit.status, deposit.resolved_at = "REFUNDED", now()
        source = ledger.DEPOSITS
    refund.status, refund.paid_method, refund.paid_reference, refund.paid_by, refund.paid_at, refund.business_date = "PAID", body.method, body.reference, user.id, now(), today()
    c.ledger_seq += 1
    await db.flush()
    await ledger.post_journal(db, branch_id=c.branch_id, currency=c.currency, source_type="REFUND", source_id=refund.id, contract_id=c.id, memo=f"Refund {refund.refund_no}", user_id=user.id,
                              lines=[(source, refund.amount, ZERO), (funds, ZERO, refund.amount)])
    await audit(db, request, user, "PAY_REFUND", refund, new={"method": body.method, "reference": body.reference})
    await db.commit()
    return ok({"id": str(refund.id), "status": "PAID", "paid_reference": refund.paid_reference})


# ------------------------------------------------------------------------------------------------ reversals
@router.get("/reversals")
async def list_reversals(status: Optional[str] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-ALC-03"""
    stmt = scope.where(select(Reversal, Payment, Contract).join(Payment, Payment.id == Reversal.payment_id).join(Contract, Contract.id == Payment.contract_id).order_by(Reversal.created_at.desc()).limit(300), Reversal.branch_id)
    if status:
        stmt = stmt.where(Reversal.status == status.upper())
    return ok([{"id": str(r.id), "payment_id": str(p.id), "reference": p.reference, "contract_id": str(c.id), "contract_no": c.contract_no, "method": p.method, "currency": p.currency, "amount": text(p.amount, p.currency),
                "reason": r.reason, "status": r.status, "decision_note": r.decision_note, "created_at": r.created_at.isoformat()} for r, p, c in (await db.execute(stmt)).all()])


@router.post("/reversals", status_code=201)
async def request_reversal(body: ReversalIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    payment = await db.get(Payment, body.payment_id)
    scope.check(payment.branch_id if payment else None, "Payment")
    payment = await locked(db, Payment, body.payment_id)
    if payment.status != "POSTED" or await db.scalar(select(Reversal.id).where(Reversal.payment_id == payment.id, Reversal.status != "REJECTED")):
        raise conflict("ALREADY_REVERSED", "A reversal of this payment already exists", "ការបញ្ច្រាសការបង់ប្រាក់នេះមានរួចហើយ")
    reversal = Reversal(payment_id=payment.id, branch_id=payment.branch_id, reason=body.reason, created_by=user.id)
    db.add(reversal)
    await db.flush()
    await notify(db, title="A payment reversal waits for approval", message=payment.reference, href="/alc/list?tab=reversals", role_code="FINANCE_MANAGER", category="approvals")
    await audit(db, request, user, "REQUEST_REVERSAL", reversal, new={"payment": payment.reference}, reason=body.reason)
    await db.commit()
    return ok({"id": str(reversal.id), "status": reversal.status})


@router.post("/reversals/{reversal_id}/decide")
async def decide_reversal(reversal_id: uuid.UUID, body: Reason, request: Request, accept: bool, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-070: approved by somebody who neither asked for it nor took the payment."""
    found = await db.get(Reversal, reversal_id)
    scope.check(found.branch_id if found else None, "Reversal")
    payment = await db.get(Payment, found.payment_id)
    await locked(db, Contract, payment.contract_id)
    reversal = await locked(db, Reversal, reversal_id)
    if reversal.status != "REQUESTED":
        raise conflict("ALREADY_REVIEWED", "Already decided", "បានសម្រេចរួចហើយ")
    await assert_independent(db, user, reversal.created_by, payment.created_by)
    result = await reverse_payment(db, reversal, user.id) if accept else {}
    reversal.status, reversal.decided_by, reversal.decided_at, reversal.decision_note = "APPROVED" if accept else "REJECTED", user.id, now(), body.reason
    await audit(db, request, user, f"REVERSAL_{reversal.status}", reversal, new=result, reason=body.reason)
    await db.commit()
    return ok({"id": str(reversal.id), "status": reversal.status, **result})


# ------------------------------------------------------------------------------------------------ arrears
@router.get("/arrears")
async def list_arrears(q: Optional[str] = None, bucket: Optional[str] = None, currency: Optional[str] = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                       _: CurrentUser = Depends(require_permission("arrears", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-ARR-01. No late charge exists in this phase (FR-076): there is no rule, so there is no entry."""
    stmt = scope.where(select(Arrear).options(selectinload(Arrear.contract).selectinload(Contract.customer)).join(Contract, Contract.id == Arrear.contract_id).join(Customer, Customer.id == Contract.customer_id)
                       .where(Arrear.days_past_due > 0), Arrear.branch_id)
    if bucket in arrears.BUCKETS:
        stmt = stmt.where(Arrear.bucket == bucket)
    if currency:
        stmt = stmt.where(Arrear.currency == currency)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Contract.contract_no.ilike(like), Customer.name_en.ilike(like), Customer.name_km.ilike(like)))
    rows, total, page, page_size = await paginate(db, stmt.order_by(Arrear.days_past_due.desc(), Arrear.id), page, page_size)
    return ok([{"id": str(a.id), "contract_id": str(a.contract_id), "contract_no": a.contract.contract_no, "customer_name_en": a.contract.customer.name_en, "customer_name_km": a.contract.customer.name_km,
                "currency": a.currency, "oldest_due_date": a.oldest_due_date.isoformat(), "days_past_due": a.days_past_due, "bucket": a.bucket, "in_grace": a.in_grace, "overdue_amount": text(a.overdue_amount, a.currency),
                "principal_outstanding": text(a.principal_outstanding, a.currency), "total_outstanding": text(a.total_outstanding, a.currency), "as_of": a.as_of.isoformat()} for a in rows],
              page=page, page_size=page_size, total=total)


@router.get("/arrears/summary")
async def arrears_summary(_: CurrentUser = Depends(require_permission("arrears", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-074: every active agreement once, in one bucket; one block per currency."""
    order = case({b: i for i, b in enumerate(arrears.BUCKETS)}, value=Arrear.bucket)
    rows = (await db.execute(scope.where(select(Arrear.currency, Arrear.bucket, func.count(), func.sum(Arrear.overdue_amount), func.sum(Arrear.principal_outstanding)), Arrear.branch_id)
                             .group_by(Arrear.currency, Arrear.bucket).order_by(Arrear.currency.desc(), order))).all()
    return ok([{"currency": c, "bucket": b, "contracts": n, "overdue_amount": text(Decimal(o), c), "principal_outstanding": text(Decimal(p), c)} for c, b, n, o, p in rows])


@router.post("/arrears/recompute")
async def recompute_arrears(request: Request, user: CurrentUser = Depends(require_permission("arrears", "process")), db: AsyncSession = Depends(get_db)):
    """FR-079: safe to run again; the result depends only on the dues and the date."""
    count = await arrears.recompute(db)
    await db.commit()
    return ok({"contracts": count, "as_of": today().isoformat()})
