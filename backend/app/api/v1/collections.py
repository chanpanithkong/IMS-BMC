"""COL: Collections work queue, respectful communication, promises, disputes, hardship, reminders (FR-081 to FR-088, AT-06)."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.contracts import load as load_contract
from app.api.v1.org import Body, Reason
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, not_found, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver
from app.models.collections import (
    CollectionCase, ContactLog, DisputeCase, HardshipRequest, PaymentPromise, ReminderMessage,
)
from app.models.contracts import Contract, Due, Schedule
from app.models.customers import Customer
from app.models.payments import Payment
from app.models.portal import PortalLink, TelegramBotLink
from app.models.settlement import ChargePause
from app.schemas.common import ok
from app.services.clock import ZONE, now, today
from app.services.money import ZERO, exact, text
from app.services.payments import active_dues
from app.services.store import audit, branch_number, locked

router = APIRouter(tags=["Collections"])
M = "collections"

# FR-084: Generic private lock-screen/Telegram notice — NEVER includes debt details or guarantor info
PRIVATE_NOTICE_EN = "You have a private account update. Please open your customer portal for details."
PRIVATE_NOTICE_KM = "អ្នកមានព័ត៌មានបច្ចុប្បន្នភាពគណនីផ្ទាល់ខ្លួន។ សូមបើកគេហទំព័រអតិថិជនដើម្បីមើលព័ត៌មានលម្អិត។"
ALLOWED_START_HOUR = 8
ALLOWED_END_HOUR = 19


class CaseIn(Body):
    contract_id: uuid.UUID
    assignee_id: Optional[uuid.UUID] = None
    priority: str = Field("NORMAL", pattern="^(LOW|NORMAL|HIGH|URGENT)$")
    next_action_date: Optional[date] = None
    next_action_note: Optional[str] = Field(None, max_length=200)


class AssignIn(Body):
    assignee_id: uuid.UUID
    priority: Optional[str] = Field(None, pattern="^(LOW|NORMAL|HIGH|URGENT)$")
    next_action_date: Optional[date] = None


class ContactIn(Body):
    case_id: uuid.UUID
    channel: str = Field(..., pattern="^(PHONE|SMS|TELEGRAM|VISIT|EMAIL)$")
    outcome: str = Field(..., pattern="^(REACHED|NO_ANSWER|PROMISED|DISPUTED|HARDSHIP|WRONG_NUMBER)$")
    note: str = Field(..., min_length=3, max_length=500)


class PromiseIn(Body):
    case_id: uuid.UUID
    promised_amount: Decimal
    promised_on: date
    note: Optional[str] = Field(None, max_length=500)


class CompletePromiseIn(Body):
    outcome: str = Field(..., pattern="^(KEPT|BROKEN|CANCELLED)$")
    note: Optional[str] = Field(None, max_length=300)


class DisputeIn(Reason):
    contract_id: uuid.UUID
    case_id: Optional[uuid.UUID] = None
    due_id: Optional[uuid.UUID] = None
    disputed_amount: Decimal


class ResolveDisputeIn(Reason):
    resolution: str = Field(..., pattern="^(RESOLVED_UPHELD|RESOLVED_REJECTED)$")


class HardshipIn(Reason):
    contract_id: uuid.UUID
    case_id: Optional[uuid.UUID] = None
    requested_accommodation: str = Field(..., min_length=5, max_length=500)


class ScheduleRemindersIn(Body):
    as_of: Optional[date] = None
    channel: str = Field("SMS", pattern="^(SMS|TELEGRAM|APP)$")
    contract_id: Optional[uuid.UUID] = None


# ------------------------------------------------------------------------------------------------ work queue (FR-081, FR-088)
@router.get("/cases")
async def list_cases(status: Optional[str] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-081: Branch-scoped collection work queue."""
    stmt = scope.where(select(CollectionCase, Contract, Customer).join(Contract, Contract.id == CollectionCase.contract_id)
                       .join(Customer, Customer.id == CollectionCase.customer_id).order_by(CollectionCase.created_at.desc()).limit(200), CollectionCase.branch_id)
    if status:
        stmt = stmt.where(CollectionCase.status == status.upper())
    return ok([{"id": str(cs.id), "case_no": cs.case_no, "contract_id": str(c.id), "contract_no": c.contract_no,
                "contract_status": c.status, "customer_id": str(k.id), "customer_name_en": k.name_en, "customer_name_km": k.name_km,
                "currency": c.currency, "assignee_id": str(cs.assignee_id) if cs.assignee_id else None,
                "priority": cs.priority, "status": cs.status,
                "next_action_date": cs.next_action_date.isoformat() if cs.next_action_date else None,
                "next_action_note": cs.next_action_note,
                "last_contact_at": cs.last_contact_at.isoformat() if cs.last_contact_at else None,
                "closed_at": cs.closed_at.isoformat() if cs.closed_at else None, "created_at": cs.created_at.isoformat()} for cs, c, k in (await db.execute(stmt)).all()])


@router.post("/cases", status_code=201)
async def open_case(body: CaseIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    c = await load_contract(db, scope, body.contract_id)
    if c.status != "ACTIVE":
        raise conflict("CONTRACT_NOT_ACTIVE", "Collection cases are only for active agreements", "សំណុំរឿងតាមដានបំណុលមានសម្រាប់តែកិច្ចសន្យាសកម្មប៉ុណ្ណោះ")
    existing = (await db.execute(select(CollectionCase).where(CollectionCase.contract_id == c.id, CollectionCase.status != "CLOSED"))).scalar_one_or_none()
    if existing:
        return ok({"id": str(existing.id), "case_no": existing.case_no, "status": existing.status})
    cs = CollectionCase(
        case_no=await branch_number(db, c.branch_id, "COL"), contract_id=c.id, branch_id=c.branch_id,
        customer_id=c.customer_id, assignee_id=body.assignee_id or user.id, priority=body.priority,
        next_action_date=body.next_action_date or today(), next_action_note=body.next_action_note,
        status="OPEN", created_by=user.id,
    )
    db.add(cs)
    await db.flush()
    await audit(db, request, user, "OPEN_COL_CASE", cs, new={"case_no": cs.case_no})
    await db.commit()
    return ok({"id": str(cs.id), "case_no": cs.case_no, "status": cs.status})


@router.get("/cases/{case_id}")
async def get_case(case_id: uuid.UUID, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    cs = await db.get(CollectionCase, case_id)
    if not cs:
        raise not_found("Collection case")
    scope.check(cs.branch_id, "Collection case")
    c = await db.get(Contract, cs.contract_id)
    k = await db.get(Customer, cs.customer_id)
    contacts = (await db.execute(select(ContactLog).where(ContactLog.case_id == cs.id).order_by(ContactLog.contacted_at.desc()))).scalars().all()
    promises = (await db.execute(select(PaymentPromise).where(PaymentPromise.case_id == cs.id).order_by(PaymentPromise.created_at.desc()))).scalars().all()
    disputes = (await db.execute(select(DisputeCase).where(DisputeCase.contract_id == cs.contract_id).order_by(DisputeCase.created_at.desc()))).scalars().all()
    hardships = (await db.execute(select(HardshipRequest).where(HardshipRequest.contract_id == cs.contract_id).order_by(HardshipRequest.created_at.desc()))).scalars().all()
    return ok({
        "id": str(cs.id), "case_no": cs.case_no, "contract_id": str(c.id), "contract_no": c.contract_no,
        "contract_status": c.status, "currency": c.currency, "customer_id": str(k.id), "customer_name_en": k.name_en,
        "customer_name_km": k.name_km, "assignee_id": str(cs.assignee_id) if cs.assignee_id else None,
        "priority": cs.priority, "status": cs.status,
        "next_action_date": cs.next_action_date.isoformat() if cs.next_action_date else None,
        "next_action_note": cs.next_action_note,
        "contacts": [{"id": str(x.id), "channel": x.channel, "outcome": x.outcome, "note": x.note, "contacted_at": x.contacted_at.isoformat()} for x in contacts],
        "promises": [{"id": str(x.id), "promise_no": x.promise_no, "promised_amount": text(x.promised_amount, x.currency), "promised_on": x.promised_on.isoformat(), "status": x.status, "note": x.note} for x in promises],
        "disputes": [{"id": str(x.id), "dispute_no": x.dispute_no, "disputed_amount": text(x.disputed_amount, x.currency), "reason": x.reason, "status": x.status} for x in disputes],
        "hardships": [{"id": str(x.id), "request_no": x.request_no, "reason": x.reason, "requested_accommodation": x.requested_accommodation, "status": x.status} for x in hardships],
    })


@router.post("/cases/{case_id}/assign")
async def assign_case(case_id: uuid.UUID, body: AssignIn, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    cs = await locked(db, CollectionCase, case_id, "Collection case")
    scope.check(cs.branch_id, "Collection case")
    cs.assignee_id = body.assignee_id
    if body.priority:
        cs.priority = body.priority
    if body.next_action_date:
        cs.next_action_date = body.next_action_date
    await audit(db, request, user, "ASSIGN_COL_CASE", cs, new={"assignee_id": str(body.assignee_id)})
    await db.commit()
    return ok({"id": str(cs.id), "assignee_id": str(cs.assignee_id), "priority": cs.priority})


@router.post("/cases/{case_id}/close")
async def close_case(case_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-088: Stops outstanding collection tasks and cancels queued reminders while preserving contact history."""
    cs = await locked(db, CollectionCase, case_id, "Collection case")
    scope.check(cs.branch_id, "Collection case")
    cs.status, cs.closed_at, cs.close_reason = "CLOSED", now(), body.reason[:120]
    msgs = (await db.execute(select(ReminderMessage).where(ReminderMessage.contract_id == cs.contract_id, ReminderMessage.status == "QUEUED"))).scalars().all()
    for m in msgs:
        m.status, m.suppress_reason = "CANCELLED", "Collection case closed"
    await audit(db, request, user, "CLOSE_COL_CASE", cs, new={"status": "CLOSED"}, reason=body.reason)
    await db.commit()
    return ok({"id": str(cs.id), "status": cs.status})


# ------------------------------------------------------------------------------------------------ contacts log
@router.get("/contacts-log")
async def list_contacts(case_id: Optional[uuid.UUID] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(ContactLog).order_by(ContactLog.contacted_at.desc()).limit(300), ContactLog.branch_id)
    if case_id:
        stmt = stmt.where(ContactLog.case_id == case_id)
    return ok([{"id": str(x.id), "case_id": str(x.case_id), "contract_id": str(x.contract_id), "channel": x.channel,
                "outcome": x.outcome, "note": x.note, "contacted_at": x.contacted_at.isoformat()} for x in (await db.execute(stmt)).scalars().all()])


@router.post("/contacts-log", status_code=201)
async def record_contact(body: ContactIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    cs = await locked(db, CollectionCase, body.case_id, "Collection case")
    scope.check(cs.branch_id, "Collection case")
    entry = ContactLog(
        case_id=cs.id, contract_id=cs.contract_id, branch_id=cs.branch_id, channel=body.channel,
        outcome=body.outcome, note=body.note, contacted_by=user.id, contacted_at=now(), created_by=user.id,
    )
    cs.last_contact_at = entry.contacted_at
    db.add(entry)
    await db.flush()
    await audit(db, request, user, "RECORD_CONTACT", entry, new={"channel": entry.channel, "outcome": entry.outcome})
    await db.commit()
    return ok({"id": str(entry.id), "case_id": str(cs.id), "outcome": entry.outcome})


# ------------------------------------------------------------------------------------------------ promises (FR-085)
@router.get("/promises")
async def list_promises(status: Optional[str] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(PaymentPromise, Contract).join(Contract, Contract.id == PaymentPromise.contract_id)
                       .order_by(PaymentPromise.promised_on.desc()).limit(200), PaymentPromise.branch_id)
    if status:
        stmt = stmt.where(PaymentPromise.status == status.upper())
    return ok([{"id": str(p.id), "promise_no": p.promise_no, "case_id": str(p.case_id), "contract_id": str(c.id),
                "contract_no": c.contract_no, "currency": p.currency, "promised_amount": text(p.promised_amount, p.currency),
                "promised_on": p.promised_on.isoformat(), "actual_collected": text(p.actual_collected, p.currency),
                "status": p.status, "note": p.note} for p, c in (await db.execute(stmt)).all()])


@router.post("/promises", status_code=201)
async def record_promise(body: PromiseIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-085: Records payment promise without changing any contract due date."""
    cs = await locked(db, CollectionCase, body.case_id, "Collection case")
    c = await load_contract(db, scope, cs.contract_id)
    amt = exact(body.promised_amount, c.currency, positive=True)
    pr = PaymentPromise(
        promise_no=await branch_number(db, c.branch_id, "PRM"), case_id=cs.id, contract_id=c.id,
        branch_id=c.branch_id, currency=c.currency, promised_amount=amt, promised_on=body.promised_on,
        note=body.note, status="OPEN", created_by=user.id,
    )
    cs.status = "PROMISED"
    cs.next_action_date = body.promised_on
    db.add(pr)
    await db.flush()
    await audit(db, request, user, "RECORD_PROMISE", pr, new={"promised_amount": text(amt, c.currency), "promised_on": body.promised_on.isoformat()})
    await db.commit()
    return ok({"id": str(pr.id), "promise_no": pr.promise_no, "status": pr.status})


@router.post("/promises/{promise_id}/complete")
async def complete_promise(promise_id: uuid.UUID, body: CompletePromiseIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-085: Unfulfilled (BROKEN) promise creates review work without moving original due dates."""
    pr = await locked(db, PaymentPromise, promise_id, "Payment promise")
    scope.check(pr.branch_id, "Payment promise")
    cs = await locked(db, CollectionCase, pr.case_id, "Collection case")
    # Sum verified posted payments on this contract since promise creation
    paid = await db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.contract_id == pr.contract_id, Payment.status == "POSTED", Payment.created_at >= pr.created_at))
    pr.actual_collected = Decimal(paid or 0)
    pr.status, pr.checked_at = body.outcome, now()
    if body.outcome == "BROKEN":
        cs.status = "OPEN"
        cs.priority = "HIGH"
        cs.next_action_date = today()
        cs.next_action_note = f"Review broken promise {pr.promise_no}" + (f": {body.note}" if body.note else "")
    elif body.outcome == "KEPT":
        cs.status = "OPEN"
    await audit(db, request, user, "COMPLETE_PROMISE", pr, new={"status": pr.status, "actual_collected": text(pr.actual_collected, pr.currency)})
    await db.commit()
    return ok({"id": str(pr.id), "status": pr.status, "actual_collected": text(pr.actual_collected, pr.currency), "case_priority": cs.priority})


# ------------------------------------------------------------------------------------------------ disputes (FR-086, FR-080)
@router.get("/disputes")
async def list_disputes(status: Optional[str] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(DisputeCase, Contract).join(Contract, Contract.id == DisputeCase.contract_id)
                       .order_by(DisputeCase.created_at.desc()).limit(200), DisputeCase.branch_id)
    if status:
        stmt = stmt.where(DisputeCase.status == status.upper())
    return ok([{"id": str(d.id), "dispute_no": d.dispute_no, "contract_id": str(c.id), "contract_no": c.contract_no,
                "currency": d.currency, "disputed_amount": text(d.disputed_amount, d.currency), "reason": d.reason,
                "status": d.status, "resolution_note": d.resolution_note, "created_at": d.created_at.isoformat()} for d, c in (await db.execute(stmt)).all()])


@router.post("/disputes", status_code=201)
async def open_dispute(body: DisputeIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-086 & FR-080: Opens dispute, creates ChargePause, and cancels queued automated outreach messages."""
    c = await load_contract(db, scope, body.contract_id)
    amt = exact(body.disputed_amount, c.currency, positive=True)
    disp = DisputeCase(
        dispute_no=await branch_number(db, c.branch_id, "DSP"), case_id=body.case_id, contract_id=c.id,
        due_id=body.due_id, branch_id=c.branch_id, currency=c.currency, disputed_amount=amt,
        reason=body.reason, status="OPEN", created_by=user.id,
    )
    db.add(disp)
    await db.flush()
    # FR-080: Pause automated late charges while dispute is pending
    db.add(ChargePause(contract_id=c.id, due_id=body.due_id, dispute_id=disp.id, branch_id=c.branch_id,
                       reason=f"Dispute {disp.dispute_no}: {body.reason}", is_active=True, paused_at=now(), created_by=user.id))
    # FR-086: Cancel any queued automated reminder messages immediately
    queued = (await db.execute(select(ReminderMessage).where(ReminderMessage.contract_id == c.id, ReminderMessage.status == "QUEUED"))).scalars().all()
    for m in queued:
        m.status, m.suppress_reason = "CANCELLED", f"Suppressed by dispute {disp.dispute_no}"
    if body.case_id:
        cs = await db.get(CollectionCase, body.case_id)
        if cs:
            cs.status = "DISPUTED"
    await audit(db, request, user, "OPEN_DISPUTE", disp, new={"disputed_amount": text(amt, c.currency), "cancelled_messages": len(queued)}, reason=body.reason)
    await db.commit()
    return ok({"id": str(disp.id), "dispute_no": disp.dispute_no, "status": disp.status, "cancelled_messages": len(queued)})


@router.post("/disputes/{dispute_id}/resolve")
async def resolve_dispute(dispute_id: uuid.UUID, body: ResolveDisputeIn, request: Request, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-086: Independent reviewer resolves dispute and lifts the associated ChargePause."""
    disp = await locked(db, DisputeCase, dispute_id, "Dispute")
    scope.check(disp.branch_id, "Dispute")
    if disp.status not in ("OPEN", "UNDER_REVIEW"):
        raise conflict("ALREADY_RESOLVED", "Dispute is already resolved", "វិវាទនេះត្រូវបានដោះស្រាយរួចហើយ")
    await assert_independent(db, user, disp.created_by)
    disp.status, disp.reviewer_id, disp.resolution_note, disp.resolved_at = body.resolution, user.id, body.reason, now()
    pauses = (await db.execute(select(ChargePause).where(ChargePause.dispute_id == disp.id, ChargePause.is_active.is_(True)))).scalars().all()
    for p in pauses:
        p.is_active, p.resumed_at, p.resumed_by = False, now(), user.id
    await audit(db, request, user, "RESOLVE_DISPUTE", disp, new={"status": disp.status}, reason=body.reason)
    await db.commit()
    return ok({"id": str(disp.id), "status": disp.status})


# ------------------------------------------------------------------------------------------------ hardship (FR-087)
@router.get("/hardship-requests")
async def list_hardships(_: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(HardshipRequest, Contract).join(Contract, Contract.id == HardshipRequest.contract_id)
                       .order_by(HardshipRequest.created_at.desc()).limit(200), HardshipRequest.branch_id)
    return ok([{"id": str(h.id), "request_no": h.request_no, "contract_id": str(c.id), "contract_no": c.contract_no,
                "reason": h.reason, "requested_accommodation": h.requested_accommodation, "status": h.status,
                "review_note": h.review_note, "created_at": h.created_at.isoformat()} for h, c in (await db.execute(stmt)).all()])


@router.post("/hardship-requests", status_code=201)
async def create_hardship(body: HardshipIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-087: Records voluntary assistance request without editing existing dues or taking adverse action."""
    c = await load_contract(db, scope, body.contract_id)
    hr = HardshipRequest(
        request_no=await branch_number(db, c.branch_id, "HRD"), case_id=body.case_id, contract_id=c.id,
        branch_id=c.branch_id, reason=body.reason, requested_accommodation=body.requested_accommodation,
        status="SUBMITTED", created_by=user.id,
    )
    db.add(hr)
    await db.flush()
    if body.case_id:
        cs = await db.get(CollectionCase, body.case_id)
        if cs:
            cs.status = "HARDSHIP"
    await audit(db, request, user, "CREATE_HARDSHIP", hr, reason=body.reason)
    await db.commit()
    return ok({"id": str(hr.id), "request_no": hr.request_no, "status": hr.status})


@router.post("/hardship-requests/{request_id}/decide")
async def decide_hardship(request_id: uuid.UUID, body: Reason, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    hr = await locked(db, HardshipRequest, request_id, "Hardship request")
    scope.check(hr.branch_id, "Hardship request")
    if hr.status not in ("SUBMITTED", "UNDER_REVIEW"):
        raise conflict("ALREADY_REVIEWED", "Already decided", "បានសម្រេចរួចហើយ")
    await assert_independent(db, user, hr.created_by)
    hr.status = "APPROVED" if accept else "DECLINED"
    hr.reviewed_by, hr.review_note, hr.reviewed_at = user.id, body.reason, now()
    await audit(db, request, user, "DECIDE_HARDSHIP", hr, new={"status": hr.status}, reason=body.reason)
    await db.commit()
    return ok({"id": str(hr.id), "status": hr.status})


# ------------------------------------------------------------------------------------------------ reminders (FR-082 to FR-084, AT-06)
def _clamp_local_hours(day: date) -> datetime:
    """FR-083: Schedule within approved local business hours (08:00-19:00 Asia/Phnom_Penh)."""
    local_now = now().astimezone(ZONE)
    if day == local_now.date():
        hour = max(ALLOWED_START_HOUR, min(local_now.hour, ALLOWED_END_HOUR - 1))
        if local_now.hour >= ALLOWED_END_HOUR:
            return datetime.combine(day + timedelta(days=1), time(ALLOWED_START_HOUR, 0), tzinfo=ZONE)
        return datetime.combine(day, time(hour, local_now.minute), tzinfo=ZONE)
    return datetime.combine(day, time(9, 0), tzinfo=ZONE)


@router.get("/messages")
async def list_messages(status: Optional[str] = None, contract_id: Optional[uuid.UUID] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(ReminderMessage, Contract).join(Contract, Contract.id == ReminderMessage.contract_id)
                       .order_by(ReminderMessage.created_at.desc()).limit(300), ReminderMessage.branch_id)
    if status:
        stmt = stmt.where(ReminderMessage.status == status.upper())
    if contract_id:
        stmt = stmt.where(ReminderMessage.contract_id == contract_id)
    return ok([{"id": str(m.id), "contract_id": str(c.id), "contract_no": c.contract_no, "customer_id": str(m.customer_id),
                "channel": m.channel, "cadence_stage": m.cadence_stage, "local_date": m.local_date.isoformat(),
                "scheduled_for": m.scheduled_for.isoformat(), "body_public": m.body_public, "status": m.status,
                "suppress_reason": m.suppress_reason, "sent_at": m.sent_at.isoformat() if m.sent_at else None} for m, c in (await db.execute(stmt)).all()])


@router.post("/messages/schedule")
async def schedule_reminders(body: ScheduleRemindersIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-082, FR-083, FR-084, FR-086, FR-088, AT-06: Cadence scheduler with 1/day cap, dispute suppression, and privacy-safe text."""
    day = body.as_of or today()
    stmt = scope.where(select(Contract).where(Contract.status == "ACTIVE"), Contract.branch_id)
    if body.contract_id:
        stmt = stmt.where(Contract.id == body.contract_id)
    queued, suppressed = 0, 0
    for c in (await db.execute(stmt)).scalars().all():
        # Skip if contract has an open dispute (FR-086)
        has_dispute = await db.scalar(select(func.count()).select_from(DisputeCase).where(
            DisputeCase.contract_id == c.id, DisputeCase.status.in_(("OPEN", "UNDER_REVIEW"))))
        if has_dispute:
            suppressed += 1
            continue
        # Check customer portal preferences & Telegram link (FR-083, FR-119)
        plink = (await db.execute(select(PortalLink).where(PortalLink.customer_id == c.customer_id))).scalar_one_or_none()
        if plink and not plink.allow_reminders:
            suppressed += 1
            continue
        if body.channel == "TELEGRAM":
            if plink and not plink.allow_telegram:
                suppressed += 1
                continue
            active_bot = await db.scalar(select(TelegramBotLink.id).where(TelegramBotLink.customer_id == c.customer_id, TelegramBotLink.status == "ACTIVE"))
            if not active_bot:
                suppressed += 1
                continue
        dues = await active_dues(db, c.id)
        open_dues = [d for d in dues if d.open_amount > 0]
        if not open_dues:
            continue
        # Determine cadence stage for the earliest open due (skip already-elapsed pre-due for newly activated agreements FR-082)
        first = open_dues[0]
        delta = (first.effective_date - day).days
        stage = None
        if delta == 3:
            stage = "PRE_DUE_3D"
        elif delta == 0:
            stage = "DUE_DAY"
        elif delta < 0:
            stage = "OVERDUE"
        else:
            continue
        # FR-083 / AT-06: One-per-day per recipient rule
        already_today = await db.scalar(select(func.count()).select_from(ReminderMessage).where(
            ReminderMessage.customer_id == c.customer_id, ReminderMessage.local_date == day,
            ReminderMessage.status.in_(("QUEUED", "SENT")),
        ))
        lang = plink.language if plink else "en"
        notice = PRIVATE_NOTICE_KM if lang == "km" else PRIVATE_NOTICE_EN
        sched_dt = _clamp_local_hours(day)
        if already_today:
            db.add(ReminderMessage(
                contract_id=c.id, customer_id=c.customer_id, branch_id=c.branch_id, due_id=first.id,
                channel=body.channel, cadence_stage=stage, local_date=day, scheduled_for=sched_dt,
                body_public=notice, status="SUPPRESSED", suppress_reason="Daily frequency limit (1/day)", created_by=user.id,
            ))
            suppressed += 1
            continue
        db.add(ReminderMessage(
            contract_id=c.id, customer_id=c.customer_id, branch_id=c.branch_id, due_id=first.id,
            channel=body.channel, cadence_stage=stage, local_date=day, scheduled_for=sched_dt,
            body_public=notice, status="QUEUED", created_by=user.id,
        ))
        queued += 1
    await db.commit()
    return ok({"queued": queued, "suppressed": suppressed, "as_of": day.isoformat()})


@router.post("/messages/dispatch")
async def dispatch_reminders(request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """Dispatches queued reminders after re-checking contract status, disputes, and Telegram unlink (FR-088, FR-119)."""
    stmt = scope.where(select(ReminderMessage).where(ReminderMessage.status == "QUEUED"), ReminderMessage.branch_id)
    sent, cancelled = 0, 0
    for m in (await db.execute(stmt)).scalars().all():
        c = await db.get(Contract, m.contract_id)
        if not c or c.status != "ACTIVE":
            m.status, m.suppress_reason = "CANCELLED", "Agreement no longer active"
            cancelled += 1
            continue
        has_dispute = await db.scalar(select(func.count()).select_from(DisputeCase).where(
            DisputeCase.contract_id == c.id, DisputeCase.status.in_(("OPEN", "UNDER_REVIEW"))))
        if has_dispute:
            m.status, m.suppress_reason = "CANCELLED", "Open dispute suppresses outreach"
            cancelled += 1
            continue
        if m.channel == "TELEGRAM":
            active_bot = await db.scalar(select(TelegramBotLink.id).where(TelegramBotLink.customer_id == m.customer_id, TelegramBotLink.status == "ACTIVE"))
            if not active_bot:
                m.status, m.suppress_reason = "CANCELLED", "Telegram unlinked before execution"
                cancelled += 1
                continue
        m.status, m.sent_at = "SENT", now()
        sent += 1
    await db.commit()
    return ok({"sent": sent, "cancelled": cancelled})


@router.post("/messages/{message_id}/suppress")
async def suppress_message(message_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    m = await locked(db, ReminderMessage, message_id, "Reminder message")
    scope.check(m.branch_id, "Reminder message")
    if m.status != "QUEUED":
        raise conflict("NOT_QUEUED", "Only queued messages can be suppressed", "មានតែសារដែលកំពុងរង់ចាំផ្ញើប៉ុណ្ណោះដែលអាចបញ្ឈប់បាន")
    m.status, m.suppress_reason = "SUPPRESSED", body.reason[:120]
    await audit(db, request, user, "SUPPRESS_MESSAGE", m, reason=body.reason)
    await db.commit()
    return ok({"id": str(m.id), "status": m.status})
