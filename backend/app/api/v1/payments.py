"""PAY: cash, KHQR, provider callbacks, receipts, manual receipts (FR-057 to FR-064, FR-126)."""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.contracts import load as load_contract
from app.api.v1.org import Body, Reason, _branch
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import CurrentUser, get_client_ip, require_permission
from app.core.exceptions import AppException, conflict, not_found, unprocessable
from app.core.scope import Scope, get_scope, require_approver
from app.models.auth import Branch
from app.models.contracts import Contract, Deposit
from app.models.customers import Customer
from app.models.finance import Shift
from app.models.org import ReceivingAccount, Terminal, TerminalPairing
from app.models.payments import GatewayEvent, Intent, Payment, Receipt, SandboxTransfer
from app.schemas.common import ok
from app.services import khqr
from app.services.clock import ZONE, aware, now
from app.services.common import apply_sort, get_system_settings, paginate, record_audit_log
from app.services.documents import qr_svg, receipt_pdf
from app.services.identity import device_hash
from app.services.money import ZERO, exact, text
from app.services.payments import active_dues, active_schedule, payable, plan_allocation, post_payment
from app.services.store import audit, claim_key, locked, stale

router = APIRouter(tags=["Payments"])
M = "payments"


class CashIn(Body):
    currency: str
    tendered: Decimal
    intended_amount: Decimal
    schedule_version: Optional[int] = None
    ledger_seq: Optional[int] = None   # the balance the cashier looked at
    purpose: str = Field("INSTALLMENT", pattern="^(INSTALLMENT|DEPOSIT)$")
    advance: bool = False


class KhqrIn(Body):
    amount: Decimal
    purpose: str = Field("INSTALLMENT", pattern="^(INSTALLMENT|DEPOSIT)$")
    advance: bool = False


class PreviewIn(Body):
    amount: Decimal
    advance: bool = False


async def current_shift(db: AsyncSession, request: Request, user: CurrentUser, branch_id: uuid.UUID, currency: str) -> Shift:
    """FR-006, FR-057: the named drawer of this person, on the device that is paired with its desk."""
    shift = (await db.execute(select(Shift).where(Shift.cashier_id == user.id, Shift.branch_id == branch_id, Shift.currency == currency, Shift.status == "OPEN").with_for_update())).scalar_one_or_none()
    if not shift:
        raise conflict("NO_OPEN_DRAWER", f"Open your {currency} drawer first", f"សូមបើកថតប្រាក់ {currency} របស់អ្នកជាមុនសិន")
    await assert_paired(db, request, shift.terminal_id)
    return shift


async def assert_paired(db: AsyncSession, request: Request, terminal_id: uuid.UUID) -> None:
    ref = request.headers.get("X-Device-Ref")
    if not ref or not await db.scalar(select(TerminalPairing.id).join(Terminal, Terminal.id == TerminalPairing.terminal_id)
                                      .where(TerminalPairing.terminal_id == terminal_id, TerminalPairing.device_hash == device_hash(ref), TerminalPairing.revoked_at.is_(None), Terminal.is_active)):
        raise conflict("DEVICE_NOT_PAIRED", "This device is not paired with the cash desk", "ឧបករណ៍នេះមិនទាន់បានភ្ជាប់ជាមួយតុបេឡាទេ")


@router.post("/contracts/{contract_id}/preview")
async def preview_payment(contract_id: uuid.UUID, body: PreviewIn, _: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """SRS 14.1: what this amount would pay, before anything is posted."""
    c = await load_contract(db, scope, contract_id)
    amount = exact(body.amount, c.currency, "amount", positive=True)
    dues = await active_dues(db, c.id)
    parts, left = plan_allocation(payable(dues, body.advance), amount, c.allocation_order)
    return ok({"parts": [{"row": d.ordinal, "due_date": d.due_date.isoformat(), "kind": k, "amount": text(a, c.currency)} for d, k, a in parts], "credit": text(left, c.currency),
               "payable_now": text(sum((d.open_amount for d in payable(dues)), ZERO), c.currency), "total_open": text(sum((d.open_amount for d in dues), ZERO), c.currency)})


@router.post("/contracts/{contract_id}/cash", status_code=201)
async def post_cash(contract_id: uuid.UUID, body: CashIn, request: Request, response: Response, idempotency_key: Optional[str] = Header(None),
                    user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-057: change is given back and never counted as collected."""
    await load_contract(db, scope, contract_id)
    key = await claim_key(db, user, idempotency_key, "CASH", contract_id, body.model_dump(mode="json"))
    if key.response:
        response.status_code = 200
        return ok(key.response)
    c = await load_contract(db, scope, contract_id, lock=True)
    if body.currency != c.currency:
        raise unprocessable("CURRENCY_MISMATCH", f"This agreement is in {c.currency}", "រូបិយប័ណ្ណមិនត្រូវនឹងកិច្ចសន្យា")
    amount, tendered = exact(body.intended_amount, c.currency, "intended_amount", positive=True), exact(body.tendered, c.currency, "tendered")
    if tendered < amount:
        raise unprocessable("TENDER_TOO_LOW", "The customer gave less than the amount to pay", "ប្រាក់ដែលទទួលតិចជាងចំនួនត្រូវបង់", [{"field": "tendered"}])
    if body.purpose == "INSTALLMENT":
        schedule = await active_schedule(db, c.id)
        if (schedule and body.schedule_version is not None and body.schedule_version != schedule.version) or (body.ledger_seq is not None and body.ledger_seq != c.ledger_seq):
            raise stale("The balance changed in the meantime. Load the agreement again")
    shift = await current_shift(db, request, user, c.branch_id, c.currency)
    payment, result = await post_payment(db, c, purpose=body.purpose, method="CASH", amount=amount, user_id=user.id, advance=body.advance, tendered=tendered, change_given=tendered - amount, shift_id=shift.id)
    key.response = result
    await audit(db, request, user, "POST_CASH", payment, new={"amount": amount, "receipt": result["receipt_no"]})
    await db.commit()
    return ok(result)


# ------------------------------------------------------------------------------------------------ KHQR
@router.post("/contracts/{contract_id}/khqr", status_code=201)
async def request_khqr(contract_id: uuid.UUID, body: KhqrIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-058"""
    c = await load_contract(db, scope, contract_id, lock=True)
    amount = exact(body.amount, c.currency, "amount", positive=True)
    if body.purpose == "DEPOSIT":
        paid = await db.scalar(select(Deposit.id).where(Deposit.contract_id == c.id, Deposit.status != "REVERSED"))
        if c.status != "SIGNED" or paid or amount != c.deposit:
            raise conflict("DEPOSIT_AMOUNT", f"No deposit of {text(amount, c.currency)} is due on this agreement", "កិច្ចសន្យានេះមិនមានប្រាក់កក់ត្រូវបង់ចំនួននេះទេ")
    else:
        dues = await active_dues(db, c.id)
        open_total = sum((d.open_amount for d in payable(dues, body.advance)), ZERO)
        if c.status != "ACTIVE" or amount > open_total:
            raise unprocessable("AMOUNT_TOO_HIGH", f"At most {text(open_total, c.currency)} {c.currency} is payable now", "លើសពីចំនួនដែលត្រូវបង់", [{"field": "amount", "maximum": text(open_total, c.currency)}])
    intent = await khqr.request_payment(db, c, body.purpose, amount, body.advance, user.id)
    await audit(db, request, user, "REQUEST_KHQR", intent, new={"amount": amount})
    await db.commit()
    return ok(await _intent(db, intent))


async def _intent(db: AsyncSession, intent: Intent) -> dict:
    account = await db.get(ReceivingAccount, intent.receiving_account_id)
    paid = (await db.execute(select(Payment.id, Receipt.id, Receipt.receipt_no).join(Receipt, Receipt.payment_id == Payment.id).where(Payment.intent_id == intent.id))).first()
    return {**khqr.describe(intent), "payee": account.account_name, "bank": account.bank_name, "qr_svg": qr_svg(intent.qr_payload),
            "receipt_id": str(paid[1]) if paid else None, "receipt_no": paid[2] if paid else None}


async def _load_intent(db, scope, intent_id) -> Intent:
    intent = await db.get(Intent, intent_id)
    scope.check(intent.branch_id if intent else None, "Payment request")
    return intent


@router.get("/intents/{intent_id}")
async def get_intent(intent_id: uuid.UUID, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return ok(await _intent(db, await _load_intent(db, scope, intent_id)))


@router.post("/intents/{intent_id}/refresh")
async def refresh_intent(intent_id: uuid.UUID, _: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-PAY-02, FR-064: ask the bank. While it does not answer, the outcome is UNKNOWN."""
    intent = await _load_intent(db, scope, intent_id)
    await khqr.check(db, intent)
    return ok(await _intent(db, await locked(db, Intent, intent_id)))


@router.post("/callbacks/payments")
async def payment_callback(request: Request, x_timestamp: str = Header(""), x_signature: str = Header(""), db: AsyncSession = Depends(get_db)):
    """FR-059: the signature covers the exact bytes. Nothing in an unsigned message is read."""
    body = await request.body()
    if len(body) > 20_000 or not khqr.signature_fits(body, x_timestamp, x_signature):
        await record_audit_log(db, user_id=None, role_code=None, client_ip=get_client_ip(request), endpoint=str(request.url.path), action="DENIED", entity_type="GatewayEvent", entity_id=None,
                               reason="Invalid callback signature")
        await db.commit()
        raise AppException(401, "INVALID_SIGNATURE", "The signature does not match")
    khqr.gateway()
    try:
        d = json.loads(body, parse_float=Decimal)
        settled = datetime.fromisoformat(str(d["settled_at"]).replace("Z", "+00:00"))
        transfer = khqr.Transfer(str(d["event_id"])[:80], str(d["transaction_id"])[:80], str(d["reference"])[:40], str(d["payee"])[:60], str(d["currency"])[:3], Decimal(str(d["amount"])), aware(settled))
        if not transfer.amount.is_finite() or not 0 < transfer.amount < Decimal("1e13"):
            raise ValueError
        final = d["status"] == "SUCCESS"
    except (KeyError, TypeError, ValueError, InvalidOperation):
        raise unprocessable("INVALID_EVENT", "The event is not complete")
    if not final:
        return ok({"status": "IGNORED"})
    event = await khqr.settle(db, transfer, "CALLBACK")
    return ok({"status": event.status})


class SandboxPay(Body):
    reference: str
    amount: Optional[Decimal] = None
    currency: Optional[str] = None
    late: bool = False
    silent: bool = False      # the money moves, but the callback gets lost


class SandboxOutage(Body):
    on: bool


def _sandbox() -> None:
    if get_settings().KHQR_PROVIDER != "sandbox":
        raise not_found("Page")


@router.post("/khqr-sandbox/pay")
async def sandbox_pay(body: SandboxPay, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """Testing only: plays the customer's bank, then sends the same signed callback that a bank would send."""
    _sandbox()
    intent = (await db.execute(select(Intent).where(Intent.reference == body.reference))).scalar_one_or_none()
    scope.check(intent.branch_id if intent else None, "Payment request")
    account = await db.get(ReceivingAccount, intent.receiving_account_id)
    moment = aware(intent.expires_at) + timedelta(minutes=1) if body.late else min(now(), aware(intent.expires_at))
    t = SandboxTransfer(reference=intent.reference, provider_tx=f"SBX-{uuid.uuid4().hex[:16].upper()}", payee=account.khqr_id, currency=body.currency or intent.currency, amount=body.amount or intent.amount,
                        settled_at=moment, created_by=user.id)
    db.add(t)
    await db.flush()
    await audit(db, request, user, "SANDBOX_PAY", t)
    await db.commit()
    if body.silent:
        return ok({"transaction_id": t.provider_tx, "status": "SENT"})
    event = await khqr.settle(db, khqr.Transfer(f"evt:{t.provider_tx}", t.provider_tx, t.reference, t.payee, t.currency, Decimal(t.amount), aware(t.settled_at)), "CALLBACK")
    return ok({"transaction_id": t.provider_tx, "status": event.status})


@router.post("/khqr-sandbox/outage")
async def sandbox_outage(body: SandboxOutage, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), db: AsyncSession = Depends(get_db)):
    """Testing only: the bank stops answering (FR-064, FR-125)."""
    _sandbox()
    s = await get_system_settings(db)
    s.extra = {**(s.extra or {}), "sandbox_outage": body.on}
    await audit(db, request, user, "SANDBOX_OUTAGE", s, new={"on": body.on})
    await db.commit()
    return ok({"on": body.on})


# ------------------------------------------------------------------------------------------------ provider events
def _event(e: GatewayEvent, contract_no: Optional[str]) -> dict:
    return {"id": str(e.id), "event_id": e.event_id, "source": e.source, "reference": e.reference, "provider_tx": e.provider_tx, "payee": e.payee, "currency": e.currency, "amount": text(e.amount, e.currency)
            if e.currency in ("USD", "KHR") else str(e.amount), "settled_at": aware(e.settled_at).isoformat(), "status": e.status, "review_reason": e.review_reason, "contract_id": str(e.contract_id) if e.contract_id else None,
            "contract_no": contract_no, "resolution": e.resolution, "resolution_note": e.resolution_note, "created_at": e.created_at.isoformat()}


@router.get("/gateway-events")
async def list_events(status: Optional[str] = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), _: CurrentUser = Depends(require_permission(M, "view")),
                      scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-PAY-03. Transfers to an unknown payee belong to no branch; people with every branch see them."""
    stmt = select(GatewayEvent).order_by(GatewayEvent.created_at.desc())
    stmt = scope.where(stmt, GatewayEvent.branch_id)
    if status:
        stmt = stmt.where(GatewayEvent.status == status.upper())
    rows, total, page, page_size = await paginate(db, stmt, page, page_size)
    numbers = dict((await db.execute(select(Contract.id, Contract.contract_no).where(Contract.id.in_([e.contract_id for e in rows if e.contract_id])))).all())
    return ok([_event(e, numbers.get(e.contract_id)) for e in rows], page=page, page_size=page_size, total=total)


class ResolveIn(Reason):
    resolution: str = Field(..., pattern="^(POST|RETURNED)$")
    contract_id: Optional[uuid.UUID] = None


@router.post("/gateway-events/{event_id}/reconcile")
async def reconcile_event(event_id: uuid.UUID, body: ResolveIn, request: Request, user: CurrentUser = Depends(require_approver(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-062: a real transfer that did not fit is posted by a person, or was returned by the bank."""
    event = await db.get(GatewayEvent, event_id)
    if not event or (scope.branches is not None and not scope.allows(event.branch_id)):
        raise not_found("Transfer")
    c = None
    if body.resolution == "POST":
        c = await load_contract(db, scope, body.contract_id or event.contract_id or event_id, lock=True)
    event = await locked(db, GatewayEvent, event_id)
    if event.status != "REVIEW":
        raise conflict("ALREADY_REVIEWED", "This transfer is already settled", "ការផ្ទេរនេះត្រូវបានដោះស្រាយរួចហើយ")
    if c:
        account = (await db.execute(select(ReceivingAccount).where(ReceivingAccount.khqr_id == event.payee, ReceivingAccount.branch_id == c.branch_id, ReceivingAccount.currency == event.currency,
                                                                   ReceivingAccount.status.in_(("APPROVED", "SUPERSEDED"))).order_by(ReceivingAccount.version.desc()).limit(1))).scalar_one_or_none()
        if event.currency != c.currency or not account:
            raise unprocessable("CURRENCY_MISMATCH", "Payee or currency does not belong to this agreement. Return the money instead", "អ្នកទទួល ឬរូបិយប័ណ្ណមិនត្រូវនឹងកិច្ចសន្យា")
        purpose = "DEPOSIT" if c.status == "SIGNED" else "INSTALLMENT"
        payment, result = await post_payment(db, c, purpose=purpose, method="KHQR", amount=exact(event.amount, c.currency, positive=True), user_id=user.id, event_at=aware(event.settled_at),
                                             receiving_account_id=account.id, provider_tx=event.provider_tx)
        event.payment_id, event.contract_id = payment.id, c.id
    event.status, event.resolution, event.resolution_note, event.resolved_by = "RESOLVED", body.resolution, body.reason, user.id
    await audit(db, request, user, "RECONCILE", event, new={"resolution": body.resolution}, reason=body.reason)
    await db.commit()
    return ok(_event(event, c.contract_no if c else None))


# ------------------------------------------------------------------------------------------------ payments and receipts
@router.get("/payments")
async def list_payments(q: Optional[str] = None, method: Optional[str] = None, status: Optional[str] = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), sort: Optional[str] = None,
                        _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-PAY-01"""
    stmt = scope.where(select(Payment).join(Contract, Contract.id == Payment.contract_id).join(Customer, Customer.id == Contract.customer_id).outerjoin(Receipt, Receipt.payment_id == Payment.id), Payment.branch_id)
    if method:
        stmt = stmt.where(Payment.method == method.upper())
    if status:
        stmt = stmt.where(Payment.status == status.upper())
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Payment.reference.ilike(like), Receipt.receipt_no.ilike(like), Contract.contract_no.ilike(like), Customer.name_en.ilike(like), Customer.name_km.ilike(like), Payment.provider_tx.ilike(like)))
    rows, total, page, page_size = await paginate(db, apply_sort(stmt, Payment, sort, ("reference", "amount", "business_date", "created_at")), page, page_size)
    info = {r[0]: r[1:] for r in (await db.execute(select(Payment.id, Contract.contract_no, Customer.name_en, Customer.name_km, Receipt.id, Receipt.receipt_no, Receipt.print_count)
                                                  .join(Contract, Contract.id == Payment.contract_id).join(Customer, Customer.id == Contract.customer_id).outerjoin(Receipt, Receipt.payment_id == Payment.id)
                                                  .where(Payment.id.in_([p.id for p in rows])))).all()}
    return ok([{"id": str(p.id), "reference": p.reference, "contract_id": str(p.contract_id), "contract_no": info[p.id][0], "customer_name_en": info[p.id][1], "customer_name_km": info[p.id][2], "purpose": p.purpose,
                "method": p.method, "currency": p.currency, "amount": text(p.amount, p.currency), "status": p.status, "business_date": p.business_date.isoformat(), "event_at": aware(p.event_at).isoformat(),
                "receipt_id": str(info[p.id][3]) if info[p.id][3] else None, "receipt_no": info[p.id][4], "print_count": info[p.id][5] or 0} for p in rows], page=page, page_size=page_size, total=total)


@router.post("/receipts/{receipt_id}/print")
async def print_receipt(receipt_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "export")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-PAY-04, FR-063: the first print is the original, every later one says COPY with the same number."""
    r = await locked(db, Receipt, receipt_id, "Receipt")
    p = await db.get(Payment, r.payment_id)
    scope.check(p.branch_id, "Receipt")
    r.print_count += 1
    posted = datetime.fromisoformat(r.snapshot["posted_at"]).astimezone(ZONE).strftime("%Y-%m-%d %H:%M")
    pdf = receipt_pdf(await get_system_settings(db), _branch(await db.get(Branch, p.branch_id)), r.receipt_no, {**r.snapshot, "posted_local": posted}, r.print_count > 1, p.status == "REVERSED")
    await audit(db, request, user, "REPRINT" if r.print_count > 1 else "PRINT", r, new={"count": r.print_count})
    await db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store", "X-Receipt-Copy": "1" if r.print_count > 1 else "0", "Content-Disposition": f'inline; filename="{r.receipt_no}.pdf"'})


# ------------------------------------------------------------------------------------------------ paper receipts from an outage
class ManualIn(Body):
    contract_id: uuid.UUID
    paper_no: str = Field(..., pattern=r"^[A-Za-z0-9-]{1,40}$")
    amount: Decimal
    received_at: datetime
    received_by: str = Field(..., min_length=2, max_length=120)


@router.post("/manual-receipts", status_code=201)
async def record_manual(body: ManualIn, request: Request, response: Response, idempotency_key: Optional[str] = Header(None), user: CurrentUser = Depends(require_approver(M, "process")),
                        scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-126: money taken on paper while the system was down, posted by the accountant against the paper and the cash in the safe."""
    await load_contract(db, scope, body.contract_id)
    key = await claim_key(db, user, idempotency_key, "MANUAL", body.contract_id, body.model_dump(mode="json"))
    if key.response:
        response.status_code = 200
        return ok(key.response)
    c = await load_contract(db, scope, body.contract_id, lock=True)
    if body.received_at.tzinfo is None or body.received_at > now():
        raise unprocessable("INVALID_TIME", "Enter when the money was received, with its time zone", "សូមបញ្ចូលពេលវេលាទទួលប្រាក់")
    paper = body.paper_no.upper()
    if await db.scalar(select(Payment.id).where(Payment.branch_id == c.branch_id, Payment.paper_no == paper)):
        raise conflict("DUPLICATE_PAPER", "This paper receipt is already recorded in the branch", "បង្កាន់ដៃក្រដាសនេះបានកត់ត្រារួចហើយ")
    payment, result = await post_payment(db, c, purpose="DEPOSIT" if c.status == "SIGNED" else "INSTALLMENT", method="MANUAL", amount=exact(body.amount, c.currency, positive=True), user_id=user.id,
                                         event_at=body.received_at, paper_no=paper)
    key.response = result
    await audit(db, request, user, "POST_MANUAL", payment, new={"paper_no": paper, "received_by": body.received_by, "received_at": body.received_at})
    await db.commit()
    return ok(result)
