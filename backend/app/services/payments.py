"""SRS 7.8, 7.9 and 12: one transaction locks the agreement, allocates, writes the journal and makes the receipt."""
from datetime import datetime
from decimal import Decimal
import uuid
from typing import Any, Optional
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import conflict, unprocessable
from app.models.contracts import Contract, Deposit, Due, Schedule
from app.models.payments import Allocation, Credit, Payment, Receipt, Reversal
from app.models.finance import Journal, LedgerEntry, Shift
from app.services import arrears, ledger
from app.services.clock import now, today
from app.services.money import ZERO, round_money, text
from app.services.store import branch_number, locked

FUNDS = {"CASH": ledger.CASH, "KHQR": ledger.KHQR, "MANUAL": ledger.SAFE}
ACCOUNT = {"PRINCIPAL": ledger.PRINCIPAL, "CHARGE": ledger.CHARGE}


async def active_schedule(db: AsyncSession, contract_id: uuid.UUID) -> Optional[Schedule]:
    return (await db.execute(select(Schedule).where(Schedule.contract_id == contract_id, Schedule.status == "ACTIVE"))).scalar_one_or_none()


async def active_dues(db: AsyncSession, contract_id: uuid.UUID, lock: bool = False) -> list[Due]:
    stmt = select(Due).join(Schedule, Schedule.id == Due.schedule_id).where(Due.contract_id == contract_id, Schedule.status == "ACTIVE") \
        .order_by(Due.effective_date, Due.ordinal).execution_options(populate_existing=True)
    return list((await db.execute(stmt.with_for_update(of=Due) if lock else stmt)).scalars())


def payable(dues: list[Due], advance: bool = False) -> list[Due]:
    """Rows that money may go to: everything due by today, otherwise the next open row. More only when the customer asks to pay in advance."""
    open_rows = [d for d in dues if d.open_amount > 0]
    if advance:
        return open_rows
    due_now = [d for d in open_rows if d.effective_date <= today()]
    return due_now or open_rows[:1]


def plan_allocation(dues: list[Due], amount: Decimal, order: str) -> tuple[list[tuple[Due, str, Decimal]], Decimal]:
    """FR-065 to FR-067. Returns the parts and what is left over."""
    parts = []
    for due in dues:
        kinds = [("PRINCIPAL", due.open_principal), ("CHARGE", due.open_charge)]
        for kind, open_amount in kinds if order == "PRINCIPAL_FIRST" else reversed(kinds):
            part = min(amount, open_amount)
            if part > 0:
                parts.append((due, kind, part))
                amount -= part
    return parts, amount


def _book(due: Due, kind: str, amount: Decimal) -> None:
    if kind == "PRINCIPAL":
        due.principal_paid += amount
    else:
        due.charge_paid += amount
    due.status = "PAID" if due.open_amount == 0 else "PARTIAL" if due.principal_paid + due.charge_paid > 0 else "OPEN"


def _total(parts: list[tuple[Due, str, Decimal]], kind: str) -> Decimal:
    return sum((p[2] for p in parts if p[1] == kind), ZERO)


def _touch(contract: Contract, dues: list[Due]) -> None:
    contract.ledger_seq += 1
    if contract.status == "ACTIVE" and all(d.open_amount == 0 for d in dues):
        contract.status, contract.settled_at = "SETTLED", now()
    elif contract.status == "SETTLED" and any(d.open_amount > 0 for d in dues):
        contract.status, contract.settled_at = "ACTIVE", None


def position(contract: Contract, dues: list[Due]) -> dict[str, Any]:
    c = contract.currency
    return {"principal_remaining": text(sum((d.open_principal for d in dues), ZERO), c), "scheduled_remaining": text(sum((d.open_amount for d in dues), ZERO), c),
            "rows_remaining": sum(1 for d in dues if d.open_amount > 0), "contract_status": contract.status, "ledger_seq": contract.ledger_seq}


async def post_payment(db: AsyncSession, contract: Contract, *, purpose: str, method: str, amount: Decimal, user_id: Optional[uuid.UUID],
                       event_at: Optional[datetime] = None, advance: bool = False, **details: Any) -> tuple[Payment, dict[str, Any]]:
    """`contract` must be locked by the caller. Nothing is saved until the caller commits."""
    c = contract.currency
    payment = Payment(reference=await branch_number(db, contract.branch_id, "PAY"), contract_id=contract.id, branch_id=contract.branch_id, purpose=purpose,
                      method=method, currency=c, amount=amount, event_at=event_at or now(), business_date=today(), advance=advance, created_by=user_id, **details)
    db.add(payment)
    await db.flush()
    result: dict[str, Any] = {"status": "POSTED", "payment_id": str(payment.id), "reference": payment.reference, "currency": c, "amount": text(amount, c),
                              "tendered": text(payment.tendered, c), "change": text(payment.change_given, c)}
    if purpose == "DEPOSIT":
        if contract.status != "SIGNED":
            raise conflict("CONTRACT_NOT_SIGNED", "A deposit is collected after signing and before delivery", "ប្រាក់កក់ត្រូវទទួលក្រោយចុះហត្ថលេខា និងមុនប្រគល់ទំនិញ")
        if amount != contract.deposit:
            raise unprocessable("DEPOSIT_AMOUNT", f"The agreed deposit is {text(contract.deposit, c)} {c}", "ចំនួនប្រាក់កក់មិនត្រូវនឹងកិច្ចសន្យា")
        existing = (await db.execute(select(Deposit).where(Deposit.contract_id == contract.id))).scalar_one_or_none()
        if existing and existing.status != "REVERSED":
            raise conflict("DEPOSIT_PAID", "The deposit of this agreement is already paid", "ប្រាក់កក់នៃកិច្ចសន្យានេះបានបង់រួចហើយ")
        if existing:  # a reversed deposit is collected again
            existing.payment_id, existing.status = payment.id, "HELD"
        else:
            db.add(Deposit(contract_id=contract.id, payment_id=payment.id, amount=amount, created_by=user_id))
        contract.ledger_seq += 1
        lines = [(FUNDS[method], amount, ZERO), (ledger.DEPOSITS, ZERO, amount)]
        result.update(deposit_applied=text(amount, c))
        parts, dues = [], []
    else:
        if contract.status != "ACTIVE":
            raise conflict("CONTRACT_NOT_ACTIVE", "Installments are collected on active agreements only", "អាចទទួលប្រាក់រំលស់បានតែលើកិច្ចសន្យាសកម្មប៉ុណ្ណោះ", {"status": contract.status})
        dues = await active_dues(db, contract.id, lock=True)
        parts, left = plan_allocation(payable(dues, advance), amount, contract.allocation_order)
        first = parts[0][0] if parts else None
        for due, kind, part in parts:
            _book(due, kind, part)
        _touch(contract, dues)
        db.add_all([Allocation(contract_id=contract.id, payment_id=payment.id, due_id=d.id, kind=k, amount=a, seq=contract.ledger_seq, created_by=user_id)
                    for d, k, a in parts])
        if left:
            db.add(Credit(contract_id=contract.id, branch_id=contract.branch_id, payment_id=payment.id, currency=c, amount=left, remaining=left, created_by=user_id))
        lines = [(FUNDS[method], amount, ZERO), (ledger.PRINCIPAL, ZERO, _total(parts, "PRINCIPAL")), (ledger.CHARGE, ZERO, _total(parts, "CHARGE")),
                 (ledger.CREDITS, ZERO, left)]
        result.update(principal_applied=text(_total(parts, "PRINCIPAL"), c), charge_applied=text(_total(parts, "CHARGE"), c), credit_created=text(left, c),
                      row=first.ordinal if first else None, row_remaining=text(first.open_amount, c) if first else None, **position(contract, dues),
                      allocations=[{"row": d.ordinal, "due_date": d.due_date.isoformat(), "kind": k, "amount": text(a, c)} for d, k, a in parts])
    await db.flush()
    await ledger.post_journal(db, branch_id=contract.branch_id, currency=c, source_type="PAYMENT", source_id=payment.id, contract_id=contract.id,
                              memo=f"{purpose.title()} {payment.reference} for {contract.contract_no}", lines=lines, user_id=user_id)
    receipt = Receipt(payment_id=payment.id, receipt_no=await branch_number(db, contract.branch_id, "RCT"), created_by=user_id,
                      snapshot={**result, "contract_no": contract.contract_no, "customer": contract.terms["customer"], "purpose": purpose, "method": method,
                                "paper_no": payment.paper_no, "event_at": payment.event_at.isoformat(), "posted_at": now().isoformat()})
    db.add(receipt)
    await db.flush()
    if purpose != "DEPOSIT":
        await arrears.recompute(db, [contract.id])
    result.update(receipt_id=str(receipt.id), receipt_no=receipt.receipt_no)
    return payment, result


async def apply_credit(db: AsyncSession, contract: Contract, credit: Credit, amount: Decimal, advance: bool, user_id: uuid.UUID) -> dict[str, Any]:
    c = contract.currency
    if amount > credit.remaining - credit.reserved:
        raise conflict("CREDIT_EXCEEDED", "More than the free credit", "លើសពីឥណទានដែលនៅសល់")
    dues = await active_dues(db, contract.id, lock=True)
    parts, left = plan_allocation(payable(dues, advance), amount, contract.allocation_order)
    if left or not parts:
        raise conflict("NOTHING_PAYABLE", "The payable rows are smaller than this amount", "ចំនួនត្រូវបង់តិចជាងចំនួននេះ")
    for due, kind, part in parts:
        _book(due, kind, part)
    credit.remaining -= amount
    _touch(contract, dues)
    db.add_all([Allocation(contract_id=contract.id, payment_id=credit.payment_id, credit_id=credit.id, due_id=d.id, kind=k, amount=a, seq=contract.ledger_seq,
                           created_by=user_id) for d, k, a in parts])
    await db.flush()
    await ledger.post_journal(db, branch_id=contract.branch_id, currency=c, source_type="CREDIT", source_id=f"{credit.id}:{contract.ledger_seq}", contract_id=contract.id,
                              memo=f"Credit applied to {contract.contract_no}", user_id=user_id,
                              lines=[(ledger.CREDITS, amount, ZERO), (ledger.PRINCIPAL, ZERO, _total(parts, "PRINCIPAL")), (ledger.CHARGE, ZERO, _total(parts, "CHARGE"))])
    await arrears.recompute(db, [contract.id])
    return {"applied": text(amount, c), **position(contract, dues)}


async def reverse_payment(db: AsyncSession, reversal: Reversal, user_id: uuid.UUID) -> dict[str, Any]:
    """FR-070: every linked effect goes back in one transaction. The payment and its receipt stay readable."""
    payment = await db.get(Payment, reversal.payment_id)
    contract = await locked(db, Contract, payment.contract_id, "Contract")
    payment = await locked(db, Payment, reversal.payment_id, "Payment")
    if payment.status != "POSTED":
        raise conflict("ALREADY_REVERSED", "This payment is already reversed", "ការបង់ប្រាក់នេះត្រូវបានបញ្ច្រាសរួចហើយ")
    if payment.purpose == "DEPOSIT":
        deposit = (await db.execute(select(Deposit).where(Deposit.payment_id == payment.id).with_for_update())).scalar_one()
        if deposit.status != "HELD":
            raise conflict("DEPOSIT_USED", "The deposit is already applied or in resolution", "ប្រាក់កក់ត្រូវបានប្រើ ឬកំពុងដោះស្រាយ")
        deposit.status = "REVERSED"
        contract.ledger_seq += 1
        dues = []
    else:
        credits = (await db.execute(select(Credit).where(Credit.payment_id == payment.id).with_for_update().execution_options(populate_existing=True))).scalars().all()
        applied = await db.scalar(select(func.coalesce(func.sum(Allocation.amount), 0)).where(Allocation.payment_id == payment.id, Allocation.credit_id.is_not(None)))
        if any(cr.reserved or cr.remaining + round_money(Decimal(applied), payment.currency) != cr.amount for cr in credits):
            raise conflict("CREDIT_USED", "Credit from this payment was refunded or is waiting for a refund. Settle that first",
                           "ឥណទានពីការបង់ប្រាក់នេះត្រូវបានសង ឬកំពុងរង់ចាំការសង")
        dues = await active_dues(db, contract.id, lock=True)
        by_id = {d.id: d for d in dues}
        for due_id, kind, amount in (await db.execute(select(Allocation.due_id, Allocation.kind, func.sum(Allocation.amount))
                                                      .where(Allocation.payment_id == payment.id).group_by(Allocation.due_id, Allocation.kind))).all():
            amount = round_money(Decimal(amount), payment.currency)
            if amount:
                _book(by_id[due_id], kind, -amount)
                db.add(Allocation(contract_id=contract.id, payment_id=payment.id, due_id=due_id, kind=kind, amount=-amount, reversal_id=reversal.id,
                                  seq=contract.ledger_seq + 1, created_by=user_id))
        for credit in credits:
            credit.remaining = ZERO
        _touch(contract, dues)
    payment.status = "REVERSED"
    shift = await db.get(Shift, payment.shift_id) if payment.shift_id else None
    funds = FUNDS[payment.method]
    if shift and shift.status == "OPEN":
        reversal.shift_id = shift.id  # the drawer is still open, so its expected cash goes down
    elif payment.method == "CASH" or payment.bank_batch_id:
        funds = ledger.CLEARING       # the count or the bank match is signed already; finance settles the difference
    # Mirror of everything that was booked: the payment itself and later uses of its credit, net per account
    original = (await db.execute(select(Journal).where(Journal.source_type == "PAYMENT", Journal.source_id == str(payment.id)))).scalar_one()
    linked = [Journal.id == original.id]
    if payment.purpose != "DEPOSIT":
        linked += [Journal.source_id.like(f"{credit.id}:%") for credit in credits]
    booked: dict[str, Decimal] = {}
    for account, value in (await db.execute(select(LedgerEntry.account, func.sum(LedgerEntry.debit - LedgerEntry.credit)).join(Journal, Journal.id == LedgerEntry.journal_id)
                                            .where(or_(*linked)).group_by(LedgerEntry.account))).all():
        booked[funds if account == FUNDS[payment.method] else account] = round_money(Decimal(value), payment.currency)
    await db.flush()
    await ledger.post_journal(db, branch_id=payment.branch_id, currency=payment.currency, source_type="REVERSAL", source_id=reversal.id, contract_id=contract.id,
                              memo=f"Reversal of {payment.reference}", corrects_id=original.id, user_id=user_id,
                              lines=[(a, -v if v < 0 else ZERO, v if v > 0 else ZERO) for a, v in booked.items()])
    reversal.business_date = today()
    if payment.purpose != "DEPOSIT":
        await arrears.recompute(db, [contract.id])
    return {"payment_id": str(payment.id), "reversed": text(payment.amount, payment.currency), **position(contract, dues)}
