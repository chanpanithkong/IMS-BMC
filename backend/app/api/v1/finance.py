"""FIN: drawers, cash movements, bank match, journal, tie-out, period close (FR-105 to FR-112)."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import uuid
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.notifications import notify
from app.api.v1.org import Body, Reason
from app.api.v1.payments import assert_paired
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, not_found, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver
from app.models.auth import Branch
from app.models.contracts import Contract, Due, Schedule
from app.models.finance import BankBatch, CashMove, Journal, LedgerEntry, PeriodClose, Shift
from app.models.org import ReceivingAccount, Terminal
from app.models.payments import GatewayEvent, Payment, Refund, Reversal
from app.schemas.common import ok
from app.services import ledger
from app.services.clock import ZONE, aware, now, today
from app.services.common import paginate
from app.services.digest import digest
from app.services.money import DENOMINATIONS, ZERO, check_currency, exact, round_money, text
from app.services.store import audit, branch_number, locked

router = APIRouter(tags=["Finance"])
MOVE_SIGN = {"DROP": -1, "PAID_OUT": -1, "REFUND": -1, "FLOAT_IN": 1}


class OpenIn(Body):
    terminal_id: uuid.UUID
    currency: str
    opening_float: Decimal


class CountIn(Body):
    denominations: Dict[str, int]


class ExplainIn(Body):
    explanation: str = Field(..., min_length=5, max_length=500)


class MoveIn(Body):
    shift_id: uuid.UUID
    kind: str = Field(..., pattern="^(DROP|PAID_OUT|FLOAT_IN)$")
    amount: Decimal
    evidence_ref: str = Field(..., min_length=3, max_length=200)


async def receipts_of(db: AsyncSession, shift: Shift) -> tuple[Decimal, Decimal]:
    taken = await db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.shift_id == shift.id))
    returned = await db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).join(Reversal, Reversal.payment_id == Payment.id).where(Reversal.shift_id == shift.id, Reversal.status == "APPROVED"))
    return round_money(Decimal(taken), shift.currency), round_money(Decimal(returned), shift.currency)


async def moves_of(db: AsyncSession, shift: Shift) -> dict[str, Decimal]:
    rows = (await db.execute(select(CashMove.kind, func.sum(CashMove.amount)).where(CashMove.shift_id == shift.id, CashMove.status == "CONFIRMED").group_by(CashMove.kind))).all()
    return {k: round_money(Decimal(v), shift.currency) for k, v in rows}


async def expected_cash(db: AsyncSession, shift: Shift) -> Decimal:
    """FR-107: float plus net receipts, less what left the drawer."""
    taken, returned = await receipts_of(db, shift)
    return shift.opening_float + taken - returned + sum((MOVE_SIGN[k] * v for k, v in (await moves_of(db, shift)).items()), ZERO)


async def _shift(db: AsyncSession, s: Shift) -> dict:
    c = s.currency
    data = {"id": str(s.id), "shift_no": s.shift_no, "branch_id": str(s.branch_id), "terminal_id": str(s.terminal_id), "terminal_code": s.terminal.code, "terminal_name": s.terminal.name, "cashier_id": str(s.cashier_id),
            "cashier_name_en": s.cashier.full_name_en, "cashier_name_km": s.cashier.full_name_km, "currency": c, "opening_float": text(s.opening_float, c), "status": s.status, "business_date": s.business_date.isoformat(),
            "opened_at": aware(s.created_at).isoformat(), "counted": text(s.counted, c), "explanation": s.explanation, "denominations": s.denominations, "expected": None, "variance": None}
    if s.status == "OPEN":
        data["expected_hidden"] = True  # FR-107: nobody learns the expected cash before the count, not even from the API
        pending = (await db.execute(select(CashMove).where(CashMove.shift_id == s.id, CashMove.status == "PENDING"))).scalars().all()
        data["pending_moves"] = len(pending)
    else:
        data.update(expected=text(s.expected, c), variance=text(s.variance, c))
    return data


async def _load_shift(db: AsyncSession, scope: Scope, user: CurrentUser, shift_id: uuid.UUID, lock: bool = False) -> Shift:
    if lock:
        await locked(db, Shift, shift_id, "Drawer")
    s = (await db.execute(select(Shift).options(selectinload(Shift.terminal), selectinload(Shift.cashier)).where(Shift.id == shift_id).execution_options(populate_existing=True))).scalar_one_or_none()
    scope.check(s.branch_id if s else None, "Drawer")
    if s.cashier_id != user.id and not user.has_permission("drawers", "approve"):
        raise not_found("Drawer")
    return s


@router.get("/shifts")
async def list_shifts(status: Optional[str] = None, mine: bool = False, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), user: CurrentUser = Depends(require_permission("drawers", "view")),
                      scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-FIN-01. A cashier sees the own drawers only."""
    stmt = scope.where(select(Shift).options(selectinload(Shift.terminal), selectinload(Shift.cashier)).order_by(Shift.created_at.desc()), Shift.branch_id)
    if mine or not user.has_permission("drawers", "approve"):
        stmt = stmt.where(Shift.cashier_id == user.id)
    if status:
        stmt = stmt.where(Shift.status.in_(status.upper().split(",")))
    rows, total, page, page_size = await paginate(db, stmt, page, page_size)
    return ok([await _shift(db, s) for s in rows], page=page, page_size=page_size, total=total)


@router.post("/shifts", status_code=201)
async def open_shift(body: OpenIn, request: Request, user: CurrentUser = Depends(require_permission("drawers", "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-105: one drawer, one cashier, one currency."""
    terminal = await locked(db, Terminal, body.terminal_id, "Desk")
    scope.check(terminal.branch_id, "Desk")
    await assert_paired(db, request, terminal.id)
    amount = exact(body.opening_float, body.currency, "opening_float")
    if await db.scalar(select(Shift.id).where(Shift.terminal_id == terminal.id, Shift.currency == body.currency, Shift.status == "OPEN")):
        raise conflict("DRAWER_ASSIGNED", "This drawer is already open", "ថតប្រាក់នេះកំពុងបើករួចហើយ")
    if await db.scalar(select(Shift.id).where(Shift.cashier_id == user.id, Shift.currency == body.currency, Shift.status == "OPEN")):
        raise conflict("DRAWER_OPEN", f"You already have an open {body.currency} drawer", "អ្នកមានថតប្រាក់កំពុងបើករួចហើយ")
    await ledger.assert_open_day(db, terminal.branch_id, today())
    shift = Shift(shift_no=await branch_number(db, terminal.branch_id, "SHF"), branch_id=terminal.branch_id, terminal_id=terminal.id, cashier_id=user.id, currency=body.currency, opening_float=amount,
                  business_date=today(), created_by=user.id)
    db.add(shift)
    await db.flush()
    if amount:
        await ledger.post_journal(db, branch_id=shift.branch_id, currency=shift.currency, source_type="FLOAT", source_id=shift.id, memo=f"Float {shift.shift_no}", user_id=user.id,
                                  lines=[(ledger.CASH, amount, ZERO), (ledger.SAFE, ZERO, amount)])
    await audit(db, request, user, "OPEN_DRAWER", shift, new={"float": amount})
    await db.commit()
    return ok(await _shift(db, await _load_shift(db, scope, user, shift.id)))


@router.post("/shifts/{shift_id}/close")
async def count_shift(shift_id: uuid.UUID, body: CountIn, request: Request, user: CurrentUser = Depends(require_permission("drawers", "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-107: the count is final; the expected amount appears only afterwards."""
    s = await _load_shift(db, scope, user, shift_id, lock=True)
    if s.cashier_id != user.id:
        raise conflict("NOT_YOUR_DRAWER", "The cashier of this drawer counts it", "មានតែបេឡាកររបស់ថតនេះទេដែលរាប់ប្រាក់")
    if s.status != "OPEN":
        raise conflict("ALREADY_COUNTED", "This drawer is already counted", "ថតប្រាក់នេះត្រូវបានរាប់រួចហើយ")
    if any(k not in DENOMINATIONS[s.currency] or not 0 <= n <= 100_000 for k, n in body.denominations.items()):
        raise unprocessable("DENOMINATION", "Unknown note or a wrong number of notes", "ក្រដាសប្រាក់មិនត្រឹមត្រូវ")
    if await db.scalar(select(CashMove.id).where(CashMove.shift_id == s.id, CashMove.status == "PENDING").limit(1)):
        raise conflict("MOVE_PENDING", "A cash movement of this drawer still waits for confirmation", "ចលនាសាច់ប្រាក់នៅរង់ចាំការបញ្ជាក់")
    s.denominations = {k: n for k, n in body.denominations.items() if n}
    s.counted = exact(sum((Decimal(k) * n for k, n in s.denominations.items()), ZERO), s.currency, "count")
    s.expected, s.counted_at = await expected_cash(db, s), now()
    s.variance = s.counted - s.expected
    s.status = "CLOSED" if s.variance == 0 else "VARIANCE"
    if s.status == "CLOSED":
        await _book_close(db, s, user)
    await audit(db, request, user, "COUNT_DRAWER", s, new={"counted": s.counted, "variance": s.variance})
    await db.commit()
    return ok(await _shift(db, await _load_shift(db, scope, user, s.id)))


async def _book_close(db: AsyncSession, s: Shift, user: CurrentUser) -> None:
    """The counted cash goes back to the safe; the difference is visible on its own account."""
    if s.counted or s.expected:
        short = s.expected - s.counted
        await ledger.post_journal(db, branch_id=s.branch_id, currency=s.currency, source_type="SHIFT_CLOSE", source_id=s.id, memo=f"Close {s.shift_no}", user_id=user.id,
                                  lines=[(ledger.SAFE, s.counted, ZERO), (ledger.OVER_SHORT, max(short, ZERO), max(-short, ZERO)), (ledger.CASH, max(-s.expected, ZERO), max(s.expected, ZERO))])


@router.post("/shifts/{shift_id}/explain")
async def explain_variance(shift_id: uuid.UUID, body: ExplainIn, request: Request, user: CurrentUser = Depends(require_permission("drawers", "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-108"""
    s = await _load_shift(db, scope, user, shift_id, lock=True)
    if s.cashier_id != user.id or s.status not in ("VARIANCE", "EXPLAINED"):
        raise conflict("INVALID_STATUS_TRANSITION", "There is no open difference to explain", "មិនមានភាពខុសគ្នាត្រូវពន្យល់ទេ")
    s.explanation, s.status = body.explanation, "EXPLAINED"
    await notify(db, title="A drawer difference waits for approval", message=s.shift_no, href="/fin/list?tab=shifts", role_code="BRANCH_MANAGER", severity="WARNING", category="approvals")
    await audit(db, request, user, "EXPLAIN_VARIANCE", s, reason=body.explanation)
    await db.commit()
    return ok(await _shift(db, await _load_shift(db, scope, user, s.id)))


@router.post("/shifts/{shift_id}/approve")
async def approve_variance(shift_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_approver("drawers")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    s = await _load_shift(db, scope, user, shift_id, lock=True)
    if s.status != "EXPLAINED":
        raise conflict("INVALID_STATUS_TRANSITION", "The cashier has not explained a difference on this drawer", "បេឡាករមិនទាន់បានពន្យល់ពីភាពខុសគ្នា")
    await assert_independent(db, user, s.cashier_id)
    s.status, s.reviewed_by, s.reviewed_at = "CLOSED", user.id, now()
    await _book_close(db, s, user)
    await audit(db, request, user, "APPROVE_VARIANCE", s, new={"variance": s.variance}, reason=body.reason)
    await db.commit()
    return ok(await _shift(db, await _load_shift(db, scope, user, s.id)))


# ------------------------------------------------------------------------------------------------ cash movements
def _move(m: CashMove) -> dict:
    return {"id": str(m.id), "shift_id": str(m.shift_id), "shift_no": m.shift.shift_no, "kind": m.kind, "currency": m.shift.currency, "amount": text(m.amount, m.shift.currency), "evidence_ref": m.evidence_ref,
            "status": m.status, "created_at": m.created_at.isoformat()}


@router.get("/cash-moves")
async def list_moves(status: Optional[str] = None, user: CurrentUser = Depends(require_permission("drawers", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-FIN-02"""
    stmt = scope.where(select(CashMove).options(selectinload(CashMove.shift)).join(Shift, Shift.id == CashMove.shift_id).order_by(CashMove.created_at.desc()).limit(200), Shift.branch_id)
    if not user.has_permission("drawers", "approve"):
        stmt = stmt.where(Shift.cashier_id == user.id)
    if status:
        stmt = stmt.where(CashMove.status == status.upper())
    return ok([_move(m) for m in (await db.execute(stmt)).scalars()])


@router.post("/cash-moves", status_code=201)
async def request_move(body: MoveIn, request: Request, user: CurrentUser = Depends(require_permission("drawers", "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    s = await _load_shift(db, scope, user, body.shift_id, lock=True)
    if s.status != "OPEN" or s.cashier_id != user.id:
        raise conflict("NO_OPEN_DRAWER", "This is not your open drawer", "នេះមិនមែនជាថតប្រាក់កំពុងបើករបស់អ្នកទេ")
    amount = exact(body.amount, s.currency, positive=True)
    if body.kind != "FLOAT_IN":
        waiting = await db.scalar(select(func.coalesce(func.sum(CashMove.amount), 0)).where(CashMove.shift_id == s.id, CashMove.status == "PENDING", CashMove.kind != "FLOAT_IN"))
        if amount + round_money(Decimal(waiting), s.currency) > await expected_cash(db, s):
            raise conflict("NOT_ENOUGH_CASH", "The drawer does not hold this amount", "ថតប្រាក់មិនមានចំនួននេះទេ")
    move = CashMove(shift_id=s.id, kind=body.kind, amount=amount, evidence_ref=body.evidence_ref, created_by=user.id)
    move.shift = s
    db.add(move)
    await db.flush()
    await audit(db, request, user, f"MOVE_{body.kind}", move, new={"amount": amount})
    await db.commit()
    return ok(_move(move))


@router.post("/cash-moves/{move_id}/confirm")
async def confirm_move(move_id: uuid.UUID, body: Reason, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver("drawers")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-106: the person who receives the cash confirms it. Customer balances are not touched."""
    found = await db.get(CashMove, move_id)
    if not found:
        raise not_found("Movement")
    s = await _load_shift(db, scope, user, found.shift_id, lock=True)
    move = await locked(db, CashMove, move_id)
    if move.status != "PENDING":
        raise conflict("ALREADY_REVIEWED", "Already decided", "បានសម្រេចរួចហើយ")
    await assert_independent(db, user, move.created_by)
    move.status, move.confirmed_by, move.confirmed_at = "CONFIRMED" if accept else "REJECTED", user.id, now()
    if accept:
        # A paid-out is an expense; its account is chosen by the controller, so it waits on the clearing account
        other = ledger.CLEARING if move.kind == "PAID_OUT" else ledger.SAFE
        into, out = (ledger.CASH, other) if move.kind == "FLOAT_IN" else (other, ledger.CASH)
        await db.flush()
        await ledger.post_journal(db, branch_id=s.branch_id, currency=s.currency, source_type="CASH_MOVE", source_id=move.id, memo=f"{move.kind} {s.shift_no}", user_id=user.id,
                                  lines=[(into, move.amount, ZERO), (out, ZERO, move.amount)])
    await audit(db, request, user, f"MOVE_{move.status}", move, reason=body.reason)
    await db.commit()
    move.shift = s
    return ok(_move(move))


# ------------------------------------------------------------------------------------------------ bank match
class BatchIn(Body):
    receiving_account_id: uuid.UUID
    batch_no: str = Field(..., min_length=2, max_length=60)
    value_date: date
    settled_from: date
    settled_to: date
    fees: Decimal = Decimal("0")
    refunds: Decimal = Decimal("0")
    deposited: Decimal


def _batch(b: BankBatch) -> dict:
    c = b.currency
    return {"id": str(b.id), "batch_no": b.batch_no, "bank_name": b.account.bank_name, "account_no": f"****{b.account.account_no[-4:]}", "currency": c, "value_date": b.value_date.isoformat(),
            **{k: text(getattr(b, k), c) for k in ("gross", "fees", "refunds", "expected", "deposited", "variance")}, "status": b.status, "explanation": b.explanation}


@router.get("/bank-batches")
async def list_batches(_: CurrentUser = Depends(require_permission("finance", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-FIN-03"""
    rows = (await db.execute(scope.where(select(BankBatch).options(selectinload(BankBatch.account)).order_by(BankBatch.created_at.desc()).limit(200), BankBatch.branch_id))).scalars()
    return ok([_batch(b) for b in rows])


@router.get("/bank-batches/open")
async def open_transfers(_: CurrentUser = Depends(require_permission("finance", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """Confirmed electronic payments that are in no bank statement yet, per account."""
    rows = (await db.execute(scope.where(select(ReceivingAccount.id, Branch.code, ReceivingAccount.bank_name, ReceivingAccount.account_no, ReceivingAccount.currency, func.count(Payment.id), func.coalesce(func.sum(Payment.amount), 0))
                                         .join(Branch, Branch.id == ReceivingAccount.branch_id).outerjoin(Payment, (Payment.receiving_account_id == ReceivingAccount.id) & Payment.bank_batch_id.is_(None) & (Payment.status == "POSTED"))
                                         .where(ReceivingAccount.status.in_(("APPROVED", "SUPERSEDED"))), ReceivingAccount.branch_id)
                             .group_by(ReceivingAccount.id, Branch.code, ReceivingAccount.bank_name, ReceivingAccount.account_no, ReceivingAccount.currency).order_by(Branch.code, ReceivingAccount.currency.desc()))).all()
    return ok([{"receiving_account_id": str(i), "branch_code": x, "bank_name": b, "account_no": f"****{a[-4:]}", "currency": c, "count": n, "gross": text(Decimal(g), c)} for i, x, b, a, c, n, g in rows])


@router.post("/bank-batches", status_code=201)
async def create_batch(body: BatchIn, request: Request, user: CurrentUser = Depends(require_permission("finance", "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-109: gross less fees and refunds is expected; a difference is shown, never hidden."""
    account = await locked(db, ReceivingAccount, body.receiving_account_id, "Account")
    scope.check(account.branch_id, "Account")
    c = account.currency
    fees, refunds, deposited = exact(body.fees, c, "fees"), exact(body.refunds, c, "refunds"), exact(body.deposited, c, "deposited")
    if body.settled_to < body.settled_from:
        raise unprocessable("INVALID_DATES", "The end must not be before the start", "ថ្ងៃបញ្ចប់មិនអាចមុនថ្ងៃចាប់ផ្តើម")
    if await db.scalar(select(BankBatch.id).where(BankBatch.receiving_account_id == account.id, BankBatch.batch_no == body.batch_no)):
        raise conflict("DUPLICATE_BATCH", "This statement is already entered", "របាយការណ៍ធនាគារនេះបានបញ្ចូលរួចហើយ")
    begin = datetime.combine(body.settled_from, time.min, ZONE)
    end = datetime.combine(body.settled_to + timedelta(days=1), time.min, ZONE)
    payments = [p for p in (await db.execute(select(Payment).where(Payment.receiving_account_id == account.id, Payment.bank_batch_id.is_(None), Payment.status == "POSTED").with_for_update())).scalars()
                if begin <= aware(p.event_at) < end]
    gross = sum((p.amount for p in payments), ZERO)
    expected = gross - fees - refunds
    batch = BankBatch(receiving_account_id=account.id, branch_id=account.branch_id, batch_no=body.batch_no, currency=c, value_date=body.value_date, gross=gross, fees=fees, refunds=refunds, expected=expected,
                      deposited=deposited, variance=deposited - expected, status="MATCHED" if deposited == expected else "VARIANCE", created_by=user.id)
    batch.account = account
    db.add(batch)
    await db.flush()
    for p in payments:
        p.bank_batch_id = batch.id
    if batch.status == "MATCHED":
        await _book_batch(db, batch, user)
    await audit(db, request, user, "BANK_BATCH", batch, new=_batch(batch))
    await db.commit()
    return ok({**_batch(batch), "payments": len(payments)})


async def _book_batch(db: AsyncSession, b: BankBatch, user: CurrentUser) -> None:
    if b.gross or b.deposited:
        short = -b.variance
        await ledger.post_journal(db, branch_id=b.branch_id, currency=b.currency, source_type="BANK_BATCH", source_id=b.id, memo=f"Bank statement {b.batch_no}", user_id=user.id,
                                  lines=[(ledger.BANK, b.deposited, ZERO), (ledger.FEES, b.fees, ZERO), (ledger.CLEARING, b.refunds, ZERO), (ledger.CLEARING, max(short, ZERO), max(-short, ZERO)), (ledger.KHQR, ZERO, b.gross)])


@router.post("/bank-batches/{batch_id}/reconcile")
async def reconcile_batch(batch_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_approver("finance")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """A difference is accepted by somebody else, with a reason, and stays on the clearing account until it is solved."""
    b = await locked(db, BankBatch, batch_id, "Statement")
    scope.check(b.branch_id, "Statement")
    if b.status != "VARIANCE":
        raise conflict("ALREADY_REVIEWED", "There is no open difference", "មិនមានភាពខុសគ្នាទេ")
    await assert_independent(db, user, b.created_by)
    b.status, b.explanation, b.reviewed_by = "RECONCILED", body.reason, user.id
    await _book_batch(db, b, user)
    await audit(db, request, user, "RECONCILE_BATCH", b, new={"variance": b.variance}, reason=body.reason)
    await db.commit()
    return ok({"id": str(b.id), "status": b.status})


# ------------------------------------------------------------------------------------------------ journal and tie-out
class LineIn(Body):
    account: str = Field(..., pattern=r"^\d{4}$")
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")


class JournalIn(Body):
    currency: str
    memo: str = Field(..., min_length=5, max_length=200)
    corrects_id: Optional[uuid.UUID] = None
    lines: List[LineIn] = Field(..., min_length=2, max_length=20)


CONTROLLED = {ledger.PRINCIPAL, ledger.CHARGE, ledger.DEPOSITS, ledger.CREDITS, ledger.CASH, ledger.KHQR}  # these follow agreements, drawers and transfers only


@router.get("/ledger-entries")
async def list_journals(start: Optional[date] = None, end: Optional[date] = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                        _: CurrentUser = Depends(require_permission("finance", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-FIN-04"""
    stmt = scope.where(select(Journal).options(selectinload(Journal.entries)).order_by(Journal.created_at.desc()), Journal.branch_id)
    if start:
        stmt = stmt.where(Journal.business_date >= start)
    if end:
        stmt = stmt.where(Journal.business_date <= end)
    rows, total, page, page_size = await paginate(db, stmt, page, page_size)
    return ok([{"id": str(j.id), "journal_no": j.journal_no, "business_date": j.business_date.isoformat(), "currency": j.currency, "memo": j.memo, "source_type": j.source_type,
                "corrects_id": str(j.corrects_id) if j.corrects_id else None,
                "entries": [{"account": e.account, "account_name": ledger.ACCOUNTS[e.account], "debit": text(e.debit, j.currency), "credit": text(e.credit, j.currency)} for e in j.entries]} for j in rows],
              page=page, page_size=page_size, total=total)


@router.post("/ledger-entries", status_code=201)
async def post_correction(body: JournalIn, request: Request, user: CurrentUser = Depends(require_approver("finance", "process")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-110, FR-111: a manual entry, for example after a signed day. It never changes customer balances."""
    check_currency(body.currency)
    if any(line.account in CONTROLLED for line in body.lines):
        raise unprocessable("CONTROLLED_ACCOUNT", "This account changes only through payments, drawers and agreements", "គណនីនេះផ្លាស់ប្តូរបានតែតាមរយៈការបង់ប្រាក់ ថតប្រាក់ និងកិច្ចសន្យា")
    if body.corrects_id:
        old = await db.get(Journal, body.corrects_id)
        scope.check(old.branch_id if old else None, "Journal")
    journal = await ledger.post_journal(db, branch_id=scope.working_branch(), currency=body.currency, source_type="MANUAL", source_id=uuid.uuid4(), memo=body.memo, corrects_id=body.corrects_id, user_id=user.id,
                                        lines=[(x.account, exact(x.debit, body.currency, "debit"), exact(x.credit, body.currency, "credit")) for x in body.lines])
    await audit(db, request, user, "MANUAL_JOURNAL", journal, new={"memo": body.memo})
    await db.commit()
    return ok({"id": str(journal.id), "journal_no": journal.journal_no})


async def tie_out(db: AsyncSession, scope_filter, currency: str, start: date, end: date) -> dict:
    """FR-112: opening principal plus originations less reductions is the closing principal, and equals the open dues today."""
    value = LedgerEntry.debit - LedgerEntry.credit
    before = case((Journal.business_date < start, value), else_=0)
    inside = Journal.business_date >= start
    row = (await db.execute(scope_filter(select(func.sum(before), func.sum(case((inside & (Journal.source_type == "DELIVERY"), value), else_=0)), func.sum(case((inside & (Journal.source_type != "DELIVERY"), value), else_=0)))
                                         .join(Journal, Journal.id == LedgerEntry.journal_id).where(LedgerEntry.account == ledger.PRINCIPAL, Journal.currency == currency, Journal.business_date <= end), Journal.branch_id))).one()
    opening, new, change = (round_money(Decimal(v or 0), currency) for v in row)
    data = {"currency": currency, "opening": text(opening, currency), "originations": text(new, currency), "reductions": text(-change, currency), "closing": text(opening + new + change, currency), "open_dues": None, "difference": None}
    if end >= today():
        dues = await db.scalar(scope_filter(select(func.sum(Due.principal - Due.principal_paid)).join(Schedule, Schedule.id == Due.schedule_id).join(Contract, Contract.id == Due.contract_id)
                                            .where(Schedule.status == "ACTIVE", Contract.currency == currency), Contract.branch_id))
        dues = round_money(Decimal(dues or 0), currency)
        data.update(open_dues=text(dues, currency), difference=text(opening + new + change - dues, currency))
    return data


@router.get("/portfolio-tie-out")
async def portfolio_tie_out(start: date, end: date, _: CurrentUser = Depends(require_permission("finance", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return ok([await tie_out(db, scope.where, c, start, end) for c in ("USD", "KHR")])


# ------------------------------------------------------------------------------------------------ period close
class CloseIn(Body):
    branch_id: uuid.UUID
    business_date: date
    note: Optional[str] = Field(None, max_length=500)


async def day_report(db: AsyncSession, branch_id: uuid.UUID, day: date) -> dict:
    branch = await db.get(Branch, branch_id)
    here = lambda stmt, column: stmt.where(column == branch_id)  # noqa: E731
    report: dict = {"branch": branch.code, "business_date": day.isoformat(), "timezone": "Asia/Phnom_Penh", "currencies": {}}
    for c in ("USD", "KHR"):
        taken = {f"{m}_{p}": text(Decimal(a), c) for m, p, a in (await db.execute(select(Payment.method, Payment.purpose, func.sum(Payment.amount))
                 .where(Payment.branch_id == branch_id, Payment.business_date == day, Payment.currency == c).group_by(Payment.method, Payment.purpose))).all()}
        returned = await db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).join(Reversal, Reversal.payment_id == Payment.id).where(Reversal.branch_id == branch_id, Reversal.business_date == day, Payment.currency == c))
        refunds = await db.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.branch_id == branch_id, Refund.business_date == day, Refund.currency == c))
        accounts = {a: [text(Decimal(d), c), text(Decimal(k), c)] for a, d, k in (await db.execute(select(LedgerEntry.account, func.sum(LedgerEntry.debit), func.sum(LedgerEntry.credit))
                    .join(Journal, Journal.id == LedgerEntry.journal_id).where(Journal.branch_id == branch_id, Journal.business_date == day, Journal.currency == c).group_by(LedgerEntry.account)
                    .order_by(LedgerEntry.account))).all()}
        report["currencies"][c] = {"receipts": taken, "reversals": text(Decimal(returned), c), "refunds": text(Decimal(refunds), c), "accounts": accounts, "principal": await tie_out(db, here, c, day, day)}
        report["currencies"][c]["principal"].pop("open_dues"), report["currencies"][c]["principal"].pop("difference")
    shifts = (await db.execute(select(Shift).where(Shift.branch_id == branch_id, Shift.business_date == day).order_by(Shift.shift_no))).scalars().all()
    report["drawers"] = [{"shift_no": s.shift_no, "currency": s.currency, "status": s.status, "expected": text(s.expected, s.currency) if s.status != "OPEN" else None, "counted": text(s.counted, s.currency),
                          "variance": text(s.variance, s.currency), "explanation": s.explanation} for s in shifts]
    report["unresolved"] = {
        "transfers_in_review": await db.scalar(select(func.count()).select_from(GatewayEvent).where(GatewayEvent.branch_id == branch_id, GatewayEvent.status == "REVIEW")),
        "bank_differences": await db.scalar(select(func.count()).select_from(BankBatch).where(BankBatch.branch_id == branch_id, BankBatch.status == "VARIANCE")),
        "refunds_waiting": await db.scalar(select(func.count()).select_from(Refund).where(Refund.branch_id == branch_id, Refund.status.in_(("REQUESTED", "APPROVED")))),
        "reversals_waiting": await db.scalar(select(func.count()).select_from(Reversal).where(Reversal.branch_id == branch_id, Reversal.status == "REQUESTED"))}
    return report


@router.get("/period-closes")
async def list_closes(_: CurrentUser = Depends(require_permission("finance", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(scope.where(select(PeriodClose, Branch.code).join(Branch, Branch.id == PeriodClose.branch_id).order_by(PeriodClose.business_date.desc()).limit(200), PeriodClose.branch_id))).all()
    return ok([{"id": str(p.id), "branch_code": code, "business_date": p.business_date.isoformat(), "digest": p.digest, "digest_ok": digest(p.report) == p.digest, "note": p.note, "report": p.report,
                "created_at": p.created_at.isoformat()} for p, code in rows])


@router.get("/period-closes/preview")
async def preview_close(branch_id: uuid.UUID, business_date: date, _: CurrentUser = Depends(require_permission("finance", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    scope.check(branch_id, "Branch")
    return ok(await day_report(db, branch_id, business_date))


@router.post("/period-closes", status_code=201)
async def close_day(body: CloseIn, request: Request, user: CurrentUser = Depends(require_approver("finance")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-111: after this, nothing is posted on that day any more."""
    scope.check(body.branch_id, "Branch")
    await locked(db, Branch, body.branch_id, "Branch")
    if body.business_date > today():
        raise unprocessable("INVALID_DATES", "This day is not over", "ថ្ងៃនេះមិនទាន់បញ្ចប់ទេ")
    await ledger.assert_open_day(db, body.branch_id, body.business_date)
    open_drawers = (await db.execute(select(Shift.shift_no).where(Shift.branch_id == body.branch_id, Shift.business_date <= body.business_date, Shift.status != "CLOSED"))).scalars().all()
    if open_drawers:
        raise conflict("DRAWER_OPEN", "Close these drawers first: " + ", ".join(open_drawers), "សូមបិទថតប្រាក់ទាំងនេះជាមុនសិន")
    report = await day_report(db, body.branch_id, body.business_date)
    if any(report["unresolved"].values()) and not body.note:
        raise unprocessable("NOTE_REQUIRED", "Write a note about the unresolved items", "សូមសរសេរកំណត់ចំណាំអំពីចំណុចដែលមិនទាន់ដោះស្រាយ", [{"field": "note", **report["unresolved"]}])
    close = PeriodClose(branch_id=body.branch_id, business_date=body.business_date, report=report, digest=digest(report), note=body.note, created_by=user.id)
    db.add(close)
    await db.flush()
    await audit(db, request, user, "CLOSE_DAY", close, new={"date": body.business_date, "digest": close.digest})
    await db.commit()
    return ok({"id": str(close.id), "digest": close.digest})
