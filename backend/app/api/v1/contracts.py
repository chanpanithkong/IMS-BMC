"""CTR and SCH: issue, sign, deposit, handover, delivery, cancellation, schedule, calendar (FR-041 to FR-056)."""
from datetime import date
from decimal import Decimal
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.applications import load as load_application
from app.api.v1.org import Body, Reason, _branch
from app.api.v1.plans import assert_current
from app.api.v1.products import serial_key
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import AppException, conflict, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver, selling_branch
from app.models.applications import Application
from app.models.auth import Branch
from app.models.contracts import Arrear, CalendarDay, Contract, Delivery, Deposit, Due, Schedule, Signature
from app.models.customers import Customer, CustomerContact
from app.models.payments import Allocation, Credit, Intent, Payment, Receipt, Refund
from app.models.plans import Quote
from app.models.products import Asset
from app.schemas.common import ok
from app.services import arrears, ledger
from app.services.applications import approval_digest
from app.services.clock import aware, now, today
from app.services.common import apply_sort, assert_transition, get_system_settings, paginate
from app.services.digest import digest
from app.services.documents import CLAUSES, contract_pdf
from app.services.holds import active_hold, end_hold, option, reserve
from app.services.money import ZERO, text
from app.services.payments import active_dues, active_schedule, position
from app.services.schedule import check_integrity
from app.services.store import audit, branch_number, locked

router = APIRouter(tags=["Contracts"])
M = "contracts"
TEMPLATE = "AGREEMENT-1.0"
STATES = {"ISSUED": ["SIGNED", "CANCELLED"], "SIGNED": ["ACTIVE", "CANCELLED"], "ACTIVE": ["SETTLED"], "SETTLED": ["ACTIVE", "CLOSED"]}
PARTIES = {"CUSTOMER": "Customer / អតិថិជន", "GUARANTOR": "Guarantor / អ្នកធានា", "MERCHANT": "Merchant / អ្នកលក់"}


class IssueIn(Body):
    application_id: uuid.UUID


class SignatureIn(Body):
    party: str = Field(..., pattern="^(CUSTOMER|GUARANTOR|MERCHANT)$")
    signer_name: str = Field(..., min_length=2, max_length=150)
    method: str = Field(..., pattern="^(WET_INK|THUMBPRINT)$")
    evidence_ref: str = Field(..., min_length=3, max_length=200)


class SignIn(Body):
    digest: str = Field(..., min_length=64, max_length=64)
    signatures: List[SignatureIn] = Field(..., min_length=1, max_length=3)


class HandoverIn(Body):
    contract_id: uuid.UUID
    serial: str = Field(..., min_length=3, max_length=80)
    condition: str = Field(..., pattern="^(NEW|OPENED|USED)$")
    note: Optional[str] = Field(None, max_length=300)


class DeliverIn(Body):
    recipient_name: str = Field(..., min_length=2, max_length=150)
    acknowledgement_ref: str = Field(..., min_length=3, max_length=200)


class DispositionIn(Reason):
    disposition: str = Field(..., pattern="^(REFUND|RETAIN)$")


async def load(db: AsyncSession, scope: Scope, contract_id: uuid.UUID, lock: bool = False) -> Contract:
    if lock:
        await locked(db, Contract, contract_id, "Contract")
    c = (await db.execute(select(Contract).options(selectinload(Contract.customer), selectinload(Contract.asset).selectinload(Asset.product), selectinload(Contract.signatures))
                          .where(Contract.id == contract_id).execution_options(populate_existing=True))).scalar_one_or_none()
    scope.check(c.branch_id if c else None, "Contract")
    return c


def blanks(terms: dict) -> list[str]:
    """FR-042: a required field that is empty stops the signature."""
    needed = {"Khmer name": terms["customer"]["name_km"], "Identity number": terms["customer"]["id_last4"], "Customer address": terms["customer"]["address"], "Customer phone": terms["customer"]["phone"],
              "Serial number": terms["goods"]["serial"], "Branch address": terms["branch"]["address"], "Branch phone": terms["branch"]["phone"], "Branch Khmer name": terms["branch"]["name_km"]}
    return [name for name, value in needed.items() if not value]


def due_view(d: Due, c: str) -> dict:
    day = today()
    status = "PAID" if d.status == "PAID" else "OVERDUE" if d.effective_date < day else "PARTIAL" if d.status == "PARTIAL" else "OPEN"
    return {"id": str(d.id), "ordinal": d.ordinal, "due_date": d.due_date.isoformat(), "effective_date": d.effective_date.isoformat(), "opening": text(d.opening, c), "principal": text(d.principal, c),
            "charge": text(d.charge, c), "amount": text(d.principal + d.charge, c), "closing": text(d.closing, c), "principal_paid": text(d.principal_paid, c), "charge_paid": text(d.charge_paid, c),
            "paid": text(d.principal_paid + d.charge_paid, c), "remaining": text(d.open_amount, c), "status": status}


def _row(c: Contract, a: Optional[Arrear]) -> dict:
    k = c.currency
    return {"id": str(c.id), "contract_no": c.contract_no, "branch_id": str(c.branch_id), "status": c.status, "customer_id": str(c.customer_id), "customer_no": c.customer.customer_no,
            "customer_name_en": c.customer.name_en, "customer_name_km": c.customer.name_km, "currency": k, "net_price": text(c.net_price, k), "deposit": text(c.deposit, k), "principal": text(c.principal, k),
            "charge_total": text(c.charge_total, k), "product_name_en": c.asset.product.name_en, "product_name_km": c.asset.product.name_km, "serial": c.asset.serial,
            "days_past_due": a.days_past_due if a else 0, "overdue_amount": text(a.overdue_amount if a else ZERO, k), "created_at": c.created_at.isoformat(), "ledger_seq": c.ledger_seq}


async def _detail(db: AsyncSession, c: Contract) -> dict:
    k = c.currency
    schedule = await active_schedule(db, c.id)
    dues = await active_dues(db, c.id)
    deposit = (await db.execute(select(Deposit).where(Deposit.contract_id == c.id))).scalar_one_or_none()
    delivery = (await db.execute(select(Delivery).where(Delivery.contract_id == c.id))).scalar_one_or_none()
    payments = (await db.execute(select(Payment, Receipt).outerjoin(Receipt, Receipt.payment_id == Payment.id).where(Payment.contract_id == c.id).order_by(Payment.created_at.desc()))).all()
    credit = await db.scalar(select(func.coalesce(func.sum(Credit.remaining), 0)).where(Credit.contract_id == c.id))
    a = (await db.execute(select(Arrear).where(Arrear.contract_id == c.id))).scalar_one_or_none()
    return {**_row(c, a), "application_id": str(c.application_id), "quote_id": str(c.quote_id), "digest": c.digest, "digest_ok": digest(c.terms) == c.digest, "terms": c.terms, "blanks": blanks(c.terms),
            "allocation_order": c.allocation_order, "cancel_reason": c.cancel_reason, "schedule_version": schedule.version if schedule else None, "credit": text(Decimal(credit), k),
            **{x: aware(getattr(c, x)).isoformat() if getattr(c, x) else None for x in ("signed_at", "activated_at", "settled_at", "cancelled_at")},
            "signatures": [{"party": s.party, "name": s.signer_name, "method": s.method, "evidence_ref": s.evidence_ref, "date": s.created_at.isoformat()} for s in c.signatures],
            "deposit_case": {"id": str(deposit.id), "amount": text(deposit.amount, k), "status": deposit.status, "disposition": deposit.disposition, "reason": deposit.disposition_reason} if deposit else None,
            "delivery": {"id": str(delivery.id), "serial": delivery.serial, "condition": delivery.condition, "status": delivery.status, "recipient_name": delivery.recipient_name, "note": delivery.note,
                         "confirmed_at": aware(delivery.confirmed_at).isoformat() if delivery.confirmed_at else None} if delivery else None,
            "dues": [due_view(d, k) for d in dues], "position": position(c, dues) if dues else None,
            "payments": [{"id": str(p.id), "reference": p.reference, "purpose": p.purpose, "method": p.method, "amount": text(p.amount, k), "status": p.status, "business_date": p.business_date.isoformat(),
                          "event_at": aware(p.event_at).isoformat(), "receipt_id": str(r.id) if r else None, "receipt_no": r.receipt_no if r else None} for p, r in payments]}


@router.get("/contracts")
async def list_contracts(q: Optional[str] = None, status: Optional[str] = None, overdue: bool = False, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), sort: Optional[str] = None,
                         _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-CTR-01"""
    stmt = scope.where(select(Contract).options(selectinload(Contract.customer), selectinload(Contract.asset).selectinload(Asset.product)).join(Customer, Customer.id == Contract.customer_id)
                       .join(Asset, Asset.id == Contract.asset_id), Contract.branch_id)
    if status:
        stmt = stmt.where(Contract.status == status.upper())
    if overdue:
        stmt = stmt.where(Contract.id.in_(select(Arrear.contract_id).where(Arrear.days_past_due > 0)))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Contract.contract_no.ilike(like), Customer.name_en.ilike(like), Customer.name_km.ilike(like), Customer.customer_no.ilike(like), Asset.serial.ilike(like),
                              Customer.id.in_(select(CustomerContact.customer_id).where(CustomerContact.value.like(like), CustomerContact.is_active))))
    rows, total, page, page_size = await paginate(db, apply_sort(stmt, Contract, sort, ("contract_no", "status", "principal", "created_at")), page, page_size)
    late = {a.contract_id: a for a in (await db.execute(select(Arrear).where(Arrear.contract_id.in_([c.id for c in rows])))).scalars()}
    return ok([_row(c, late.get(c.id)) for c in rows], page=page, page_size=page_size, total=total)


@router.post("/contracts", status_code=201)
async def issue_contract(body: IssueIn, request: Request, response: Response, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-041: one agreement for one approval. A second attempt gets the first one back."""
    a = await load_application(db, scope, body.application_id, lock=True)
    existing = await db.scalar(select(Contract.id).where(Contract.application_id == a.id))
    if existing:
        response.status_code = 200
        return ok(await _detail(db, await load(db, scope, existing)))
    if a.status != "APPROVED":
        raise conflict("NOT_APPROVED", "The application is not approved", "ពាក្យសុំមិនទាន់បានអនុម័ត")
    branch = await selling_branch(db, scope, a.branch_id)
    if aware(a.approval_expires_at) <= now() or a.approved_digest != await approval_digest(db, a):
        raise conflict("APPROVAL_INVALID", "The approval has expired or something changed since. Review it again", "ការអនុម័តបានផុតកំណត់ ឬមានការផ្លាស់ប្តូរ")
    q = a.quote
    await assert_current(db, q)
    number = await branch_number(db, branch.id, "CTR")
    settings = await get_system_settings(db)
    k = a.customer
    phone = await db.scalar(select(CustomerContact.value).where(CustomerContact.customer_id == k.id, CustomerContact.is_primary, CustomerContact.is_active))
    money = lambda v: text(v, q.currency)  # noqa: E731
    parties = [p for p in PARTIES if p != "GUARANTOR" or a.guarantors]
    terms = {
        "template": TEMPLATE, "contract_no": number, "issued_on": today().isoformat(), "merchant": {"name_en": settings.org_name_en, "name_km": settings.org_name_km},
        "branch": {x: v for x, v in _branch(branch).items() if x in ("code", "name_en", "name_km", "address", "phone")},
        "customer": {"customer_no": k.customer_no, "name_en": k.name_en, "name_km": k.name_km, "id_type": k.id_type, "id_last4": k.id_number_last4, "address": k.address, "phone": phone},
        "guarantors": [{"customer_no": g.person.customer_no, "name_en": g.person.name_en, "name_km": g.person.name_km, "scope": g.scope} for g in a.guarantors],
        "goods": {"sku": q.product.sku, "name_en": q.product.name_en, "name_km": q.product.name_km, "serial": q.asset.serial, "warranty_months": q.product.warranty_months},
        "plan": {"code": q.plan_version.plan.code, "version": q.plan_version.version, "method": q.plan_version.method, "rate": f"{q.plan_version.rate.normalize():f}", "rate_unit": q.plan_version.rate_unit,
                 "grace_days": q.plan_version.grace_days, "allocation_order": q.plan_version.allocation_order},
        "currency": q.currency, "cash_price": money(q.cash_price), "discount": money(q.discount), "net_price": money(q.net_price), "deposit": money(q.deposit), "principal": money(q.principal),
        "charge_total": money(q.charge_total), "fees": money(q.fees), "total_payable": money(q.total_payable), "term_count": q.term_count, "frequency": q.plan_version.frequency, "rows": q.rows,
        "clauses": [list(x) for x in CLAUSES], "parties": [[p, PARTIES[p]] for p in parties],
    }
    c = Contract(contract_no=number, branch_id=branch.id, application_id=a.id, customer_id=k.id, quote_id=q.id, asset_id=q.asset_id, currency=q.currency, net_price=q.net_price, deposit=q.deposit,
                 principal=q.principal, charge_total=q.charge_total, terms=terms, digest=digest(terms), allocation_order=q.plan_version.allocation_order, created_by=user.id)
    db.add(c)
    await db.flush()
    hold = await reserve(db, q.asset_id, q.id, user.id)
    hold.contract_id, hold.expires_at = c.id, None
    (await db.get(Asset, q.asset_id)).status = "CONTRACTED"
    a.status = "CONTRACTED"
    a.row_version += 1
    await audit(db, request, user, "ISSUE", c, new={"contract_no": number, "digest": c.digest})
    await db.commit()
    return ok(await _detail(db, await load(db, scope, c.id)))


@router.get("/contracts/{contract_id}")
async def get_contract(contract_id: uuid.UUID, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return ok(await _detail(db, await load(db, scope, contract_id)))


@router.get("/contracts/{contract_id}/pdf")
async def contract_document(contract_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-042, FR-048: always drawn from the stored terms, never from today's master data."""
    c = await load(db, scope, contract_id)
    pdf = contract_pdf(c.terms, c.digest, [{"party": s.party, "name": s.signer_name, "date": s.created_at.date().isoformat()} for s in c.signatures], bool(await option(db, "template_approved", False)))
    await audit(db, request, user, "PRINT", c)
    await db.commit()
    return Response(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="{c.contract_no}.pdf"'})


def _assert_digest(c: Contract, sent: Optional[str] = None) -> None:
    if digest(c.terms) != c.digest or (sent and sent != c.digest):
        raise AppException(412, "DOCUMENT_CHANGED", "The document is not the one that was reviewed. Print and read it again", "ឯកសារមិនមែនជាឯកសារដែលបានពិនិត្យទេ។ សូមបោះពុម្ព និងអានម្តងទៀត")


@router.post("/contracts/{contract_id}/sign")
async def sign_contract(contract_id: uuid.UUID, body: SignIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-CTR-02, FR-043: all signatures at once, bound to the digest of the printed document."""
    c = await load(db, scope, contract_id, lock=True)
    assert_transition(STATES, c.status, "SIGNED", "Contract")
    _assert_digest(c, body.digest)
    empty = blanks(c.terms)
    if empty:
        raise unprocessable("DOCUMENT_BLANKS", "Empty required fields: " + ", ".join(empty), "មានចន្លោះចាំបាច់មិនទាន់បំពេញ", [{"field": f} for f in empty])
    needed = {p[0] for p in c.terms["parties"]}
    if {s.party for s in body.signatures} != needed or len(body.signatures) != len(needed):
        raise unprocessable("SIGNATURES_MISSING", "Signatures needed: " + ", ".join(sorted(needed)), "ខ្វះហត្ថលេខា")
    quote = await db.get(Quote, c.quote_id)
    a = await db.get(Application, c.application_id)
    if aware(quote.expires_at) <= now() or aware(a.approval_expires_at) <= now():
        raise conflict("QUOTE_EXPIRED", "The quote or its approval has expired. Cancel this agreement and make a new quote", "សម្រង់តម្លៃ ឬការអនុម័តបានផុតកំណត់")
    db.add_all([Signature(contract_id=c.id, digest=c.digest, created_by=user.id, **s.model_dump()) for s in body.signatures])
    c.status, c.signed_at = "SIGNED", now()
    await audit(db, request, user, "SIGN", c, new={"digest": c.digest, "parties": sorted(needed)})
    await db.commit()
    return ok(await _detail(db, await load(db, scope, c.id)))


# ------------------------------------------------------------------------------------------------ handover and delivery
@router.post("/deliveries", status_code=201)
async def prepare_delivery(body: HandoverIn, request: Request, user: CurrentUser = Depends(require_permission("deliveries", "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-024: the inventory officer reads the serial number from the unit itself."""
    c = await load(db, scope, body.contract_id, lock=True)
    if c.status != "SIGNED":
        raise conflict("CONTRACT_NOT_SIGNED", "Handover starts after the agreement is signed", "ការប្រគល់ទំនិញចាប់ផ្តើមក្រោយចុះហត្ថលេខា")
    asset = await locked(db, Asset, c.asset_id)
    if serial_key(body.serial) != asset.serial_norm or asset.serial != c.terms["goods"]["serial"]:
        raise unprocessable("SERIAL_MISMATCH", "This is not the unit of the agreement", "ទំនិញនេះមិនមែនជាទំនិញក្នុងកិច្ចសន្យា")
    delivery = (await db.execute(select(Delivery).where(Delivery.contract_id == c.id))).scalar_one_or_none()
    if delivery is None:
        delivery = Delivery(contract_id=c.id, asset_id=asset.id, branch_id=c.branch_id, created_by=user.id)
        db.add(delivery)
    delivery.serial, delivery.condition, delivery.note, delivery.created_by = asset.serial, body.condition, body.note, user.id
    await db.flush()
    await audit(db, request, user, "HANDOVER", delivery, new={"serial": asset.serial, "condition": body.condition})
    await db.commit()
    return ok(await _detail(db, await load(db, scope, c.id)))


@router.post("/deliveries/{delivery_id}/confirm")
async def confirm_delivery(delivery_id: uuid.UUID, body: DeliverIn, request: Request, user: CurrentUser = Depends(require_permission("deliveries", "process")), scope: Scope = Depends(get_scope),
                           db: AsyncSession = Depends(get_db)):
    """FR-045, FR-046: checks everything, then unit, schedule and receivable change together or not at all."""
    found = await db.get(Delivery, delivery_id)
    scope.check(found.branch_id if found else None, "Delivery")
    c = await load(db, scope, found.contract_id, lock=True)
    delivery = await locked(db, Delivery, delivery_id)
    if delivery.status == "DELIVERED":
        return ok(await _detail(db, c))  # a replay changes nothing
    assert_transition(STATES, c.status, "ACTIVE", "Contract")
    _assert_digest(c)
    if any(s.digest != c.digest for s in c.signatures) or not c.signatures:
        raise conflict("SIGNATURE_INVALID", "The signatures belong to another document", "ហត្ថលេខាមិនមែនជារបស់ឯកសារនេះទេ")
    a = await db.get(Application, c.application_id)
    if a.status != "CONTRACTED" or not a.approved_digest:
        raise conflict("APPROVAL_INVALID", "There is no valid approval", "មិនមានការអនុម័តត្រឹមត្រូវ")
    deposit = (await db.execute(select(Deposit).where(Deposit.contract_id == c.id).with_for_update())).scalar_one_or_none()
    if c.deposit and (not deposit or deposit.status != "HELD" or deposit.amount != c.deposit):
        raise conflict("DEPOSIT_REQUIRED", "The deposit is not confirmed. A waiting KHQR payment does not count", "ប្រាក់កក់មិនទាន់បានបញ្ជាក់។ KHQR ដែលកំពុងរង់ចាំមិនរាប់បញ្ចូលទេ")
    if await db.scalar(select(Intent.id).where(Intent.contract_id == c.id, Intent.status.in_(("ACTIVE", "UNKNOWN")))):
        raise conflict("PAYMENT_PENDING", "A KHQR payment is still open. Check it first", "ការបង់ប្រាក់ KHQR នៅមិនទាន់បញ្ចប់")
    asset = await locked(db, Asset, c.asset_id)
    hold = await active_hold(db, asset.id)
    if asset.status != "CONTRACTED" or not hold or hold.contract_id != c.id or delivery.serial != asset.serial:
        raise conflict("ASSET_UNAVAILABLE", "The unit is not reserved for this agreement", "ទំនិញនេះមិនត្រូវបានកក់ទុកសម្រាប់កិច្ចសន្យានេះ")
    rows = c.terms["rows"]
    if date.fromisoformat(rows[0]["effective_date"]) < today():
        raise conflict("SCHEDULE_STALE", "The first due date has passed. Cancel and sign a new agreement", "ថ្ងៃបង់ដំបូងបានកន្លងផុតហើយ")
    schedule = Schedule(contract_id=c.id, version=1, principal=c.principal, charge_total=c.charge_total, created_by=user.id)
    db.add(schedule)
    await db.flush()
    dues = [Due(schedule_id=schedule.id, contract_id=c.id, ordinal=r["ordinal"], due_date=date.fromisoformat(r["due_date"]), effective_date=date.fromisoformat(r["effective_date"]),
                opening=Decimal(r["opening"]), principal=Decimal(r["principal"]), charge=Decimal(r["charge"]), closing=Decimal(r["closing"]), principal_paid=ZERO, charge_paid=ZERO,
                created_by=user.id) for r in rows]
    check_integrity(dues, c.principal)
    if sum((d.charge for d in dues), ZERO) != c.charge_total or c.principal + c.deposit != c.net_price:
        raise unprocessable("INVALID_SCHEDULE", "The schedule does not match the agreement", "កាលវិភាគមិនត្រូវនឹងកិច្ចសន្យា")
    db.add_all(dues)
    await end_hold(db, asset, hold, "CONSUMED", "Delivered")
    asset.status, asset.condition = "DELIVERED", delivery.condition
    if deposit and c.deposit:
        deposit.status = "APPLIED"
    delivery.status, delivery.recipient_name, delivery.acknowledgement_ref = "DELIVERED", body.recipient_name, body.acknowledgement_ref
    delivery.confirmed_by, delivery.confirmed_at = user.id, now()
    c.status, c.activated_at = "ACTIVE", now()
    c.ledger_seq += 1
    await db.flush()
    await ledger.post_journal(db, branch_id=c.branch_id, currency=c.currency, source_type="DELIVERY", source_id=c.id, contract_id=c.id, memo=f"Delivery {c.contract_no}", user_id=user.id,
                              lines=[(ledger.DEPOSITS, c.deposit, ZERO), (ledger.PRINCIPAL, c.principal, ZERO), (ledger.CHARGE, c.charge_total, ZERO), (ledger.SALES, ZERO, c.net_price),
                                     (ledger.UNEARNED, ZERO, c.charge_total)])
    await arrears.recompute(db, [c.id])
    await audit(db, request, user, "DELIVER", c, new={"serial": asset.serial, "recipient": body.recipient_name})
    await db.commit()
    return ok(await _detail(db, await load(db, scope, c.id)))


# ------------------------------------------------------------------------------------------------ cancellation and deposit cases
@router.post("/contracts/{contract_id}/cancel")
async def cancel_contract(contract_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "cancel")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-047: before delivery only. A paid deposit stays open until its disposition is documented."""
    c = await load(db, scope, contract_id, lock=True)
    assert_transition(STATES, c.status, "CANCELLED", "Contract")
    if await db.scalar(select(Intent.id).where(Intent.contract_id == c.id, Intent.status.in_(("ACTIVE", "UNKNOWN")))):
        raise conflict("PAYMENT_PENDING", "A KHQR payment is still open. Check it first", "ការបង់ប្រាក់ KHQR នៅមិនទាន់បញ្ចប់")
    asset = await locked(db, Asset, c.asset_id)
    hold = await active_hold(db, asset.id)
    if hold and hold.contract_id == c.id:
        await end_hold(db, asset, hold, "RELEASED", "Agreement cancelled")
    deposit = (await db.execute(select(Deposit).where(Deposit.contract_id == c.id).with_for_update())).scalar_one_or_none()
    if deposit and deposit.status == "HELD":
        deposit.status = "RESOLUTION"
    c.status, c.cancelled_at, c.cancel_reason = "CANCELLED", now(), body.reason
    await audit(db, request, user, "CANCEL", c, reason=body.reason)
    await db.commit()
    return ok(await _detail(db, await load(db, scope, c.id)))


@router.get("/deposits")
async def list_deposits(status: Optional[str] = "RESOLUTION", _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-CTR-03"""
    stmt = scope.where(select(Deposit, Contract, Customer).join(Contract, Contract.id == Deposit.contract_id).join(Customer, Customer.id == Contract.customer_id).order_by(Deposit.created_at.desc()).limit(200),
                       Contract.branch_id)
    if status:
        stmt = stmt.where(Deposit.status.in_(("RESOLUTION", "PROPOSED", "REFUND_APPROVED") if status == "RESOLUTION" else (status,)))
    return ok([{"id": str(d.id), "contract_id": str(c.id), "contract_no": c.contract_no, "customer_name_en": k.name_en, "customer_name_km": k.name_km, "currency": c.currency, "amount": text(d.amount, c.currency),
                "status": d.status, "disposition": d.disposition, "reason": d.disposition_reason, "cancel_reason": c.cancel_reason} for d, c, k in (await db.execute(stmt)).all()])


async def _case(db, scope, deposit_id):
    found = await db.get(Deposit, deposit_id)
    c = await load(db, scope, found.contract_id if found else deposit_id, lock=True)
    return c, await locked(db, Deposit, deposit_id)


@router.post("/deposits/{deposit_id}/propose")
async def propose_disposition(deposit_id: uuid.UUID, body: DispositionIn, request: Request, user: CurrentUser = Depends(require_permission("adjustments", "create")), scope: Scope = Depends(get_scope),
                              db: AsyncSession = Depends(get_db)):
    c, deposit = await _case(db, scope, deposit_id)
    if deposit.status not in ("RESOLUTION", "PROPOSED"):
        raise conflict("INVALID_STATUS_TRANSITION", f"The deposit is {deposit.status}", "ស្ថានភាពប្រាក់កក់មិនអនុញ្ញាត")
    deposit.status, deposit.disposition, deposit.disposition_reason, deposit.proposed_by = "PROPOSED", body.disposition, body.reason, user.id
    await audit(db, request, user, "PROPOSE_DISPOSITION", deposit, new={"disposition": body.disposition}, reason=body.reason)
    await db.commit()
    return ok({"id": str(deposit.id), "status": deposit.status})


@router.post("/deposits/{deposit_id}/approve")
async def approve_disposition(deposit_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_approver("adjustments")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    c, deposit = await _case(db, scope, deposit_id)
    if deposit.status != "PROPOSED":
        raise conflict("INVALID_STATUS_TRANSITION", f"The deposit is {deposit.status}", "ស្ថានភាពប្រាក់កក់មិនអនុញ្ញាត")
    await assert_independent(db, user, deposit.proposed_by)
    deposit.approved_by = user.id
    if deposit.disposition == "REFUND":
        deposit.status = "REFUND_APPROVED"
        db.add(Refund(refund_no=await branch_number(db, c.branch_id, "RFD"), contract_id=c.id, branch_id=c.branch_id, deposit_id=deposit.id, currency=c.currency, amount=deposit.amount,
                      reason=deposit.disposition_reason, status="APPROVED", approved_by=user.id, approved_at=now(), created_by=deposit.proposed_by))
    else:
        deposit.status, deposit.resolved_at = "RETAINED", now()
        c.ledger_seq += 1
        await ledger.post_journal(db, branch_id=c.branch_id, currency=c.currency, source_type="DEPOSIT_RETAINED", source_id=deposit.id, contract_id=c.id, memo=f"Deposit retained {c.contract_no}",
                                  lines=[(ledger.DEPOSITS, deposit.amount, ZERO), (ledger.RETAINED, ZERO, deposit.amount)], user_id=user.id)
    await audit(db, request, user, "APPROVE_DISPOSITION", deposit, new={"status": deposit.status})
    await db.commit()
    return ok({"id": str(deposit.id), "status": deposit.status})


# ------------------------------------------------------------------------------------------------ schedules and calendar
@router.get("/dues")
async def due_calendar(start: Optional[date] = None, end: Optional[date] = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                       _: CurrentUser = Depends(require_permission("schedules", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-SCH-02: open installments by effective date."""
    stmt = scope.where(select(Due.id).join(Schedule, Schedule.id == Due.schedule_id).join(Contract, Contract.id == Due.contract_id)
                       .where(Schedule.status == "ACTIVE", Contract.status == "ACTIVE", Due.status != "PAID"), Contract.branch_id)
    if start:
        stmt = stmt.where(Due.effective_date >= start)
    if end:
        stmt = stmt.where(Due.effective_date < end)
    ids, total, page, page_size = await paginate(db, stmt.order_by(Due.effective_date, Due.id), page, page_size)
    rows = (await db.execute(select(Due, Contract, Customer).join(Contract, Contract.id == Due.contract_id).join(Customer, Customer.id == Contract.customer_id).where(Due.id.in_(ids))
                             .order_by(Due.effective_date, Due.id))).all()
    return ok([{**due_view(d, c.currency), "contract_id": str(c.id), "contract_no": c.contract_no, "currency": c.currency, "customer_name_en": k.name_en, "customer_name_km": k.name_km} for d, c, k in rows],
              page=page, page_size=page_size, total=total)


class DayIn(Body):
    local_date: date
    name_en: str = Field(..., min_length=2, max_length=120)
    name_km: Optional[str] = Field(None, max_length=120)


@router.get("/calendar-days")
async def list_days(_: CurrentUser = Depends(require_permission("schedules", "view")), db: AsyncSession = Depends(get_db)):
    """API-SCH-04"""
    rows = (await db.execute(select(CalendarDay).order_by(CalendarDay.local_date.desc()))).scalars()
    return ok([{"id": str(d.id), "local_date": d.local_date.isoformat(), "name_en": d.name_en, "name_km": d.name_km, "status": d.status} for d in rows])


@router.post("/calendar-days", status_code=201)
async def add_day(body: DayIn, request: Request, user: CurrentUser = Depends(require_permission("schedules", "create")), db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(CalendarDay.id).where(CalendarDay.local_date == body.local_date)):
        raise conflict("DUPLICATE_DAY", "This day is already in the calendar", "ថ្ងៃនេះមានក្នុងប្រតិទិនរួចហើយ")
    day = CalendarDay(**body.model_dump(), created_by=user.id)
    db.add(day)
    await db.flush()
    await audit(db, request, user, "CREATE", day, new=body.model_dump())
    await db.commit()
    return ok({"id": str(day.id), "status": day.status})


@router.post("/calendar-days/{day_id}/publish")
async def publish_day(day_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission("schedules", "approve")), db: AsyncSession = Depends(get_db)):
    """FR-054: for quotes made from now on. Signed schedules keep their dates."""
    day = await locked(db, CalendarDay, day_id, "Day")
    day.status, day.published_by = "PUBLISHED", user.id
    await audit(db, request, user, "PUBLISH", day)
    await db.commit()
    return ok({"id": str(day.id), "status": day.status})


@router.get("/contracts/{contract_id}/allocations")
async def list_allocations(contract_id: uuid.UUID, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-ALC-01: which payment paid which row."""
    c = await load(db, scope, contract_id)
    rows = (await db.execute(select(Allocation, Due.ordinal, Payment.reference).join(Due, Due.id == Allocation.due_id).join(Payment, Payment.id == Allocation.payment_id)
                             .where(Allocation.contract_id == c.id).order_by(Allocation.seq, Due.ordinal, Allocation.kind.desc()))).all()
    return ok([{"id": str(a.id), "seq": a.seq, "row": n, "kind": a.kind, "amount": text(a.amount, c.currency), "payment": ref, "source": "REVERSAL" if a.reversal_id else "CREDIT" if a.credit_id else "PAYMENT",
                "created_at": a.created_at.isoformat()} for a, n, ref in rows])
