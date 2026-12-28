"""KHQR collection (FR-058 to FR-064, SRS 21).

A gateway knows how to make a QR, how to look a payment up, and how its callbacks are signed. Only the sandbox exists:
a real bank needs its own class here, tested with that bank. No image or screenshot is ever accepted as proof.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import hmac
import time
import uuid
from typing import Any, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.notifications import notify
from app.core.config import get_settings
from app.core.exceptions import AppException, conflict
from app.models.contracts import Contract
from app.models.finance import PeriodClose
from app.models.org import ReceivingAccount
from app.models.payments import GatewayEvent, Intent, SandboxTransfer
from app.services.clock import aware, now, today
from app.services.holds import option
from app.services.money import text
from app.services.payments import post_payment
from app.services.store import branch_number, insert_first, locked

CURRENCY_CODE = {"USD": "840", "KHR": "116"}
CALLBACK_FRESH_SECONDS = 300


@dataclass(frozen=True)
class Transfer:
    event_id: str
    provider_tx: str
    reference: str
    payee: str
    currency: str
    amount: Decimal
    settled_at: datetime


def unavailable(message: str = "The payment provider does not answer. The outcome is unknown: check again before collecting a second time") -> AppException:
    return AppException(503, "PROVIDER_UNAVAILABLE", message, "ធនាគារមិនឆ្លើយតប។ មិនទាន់ដឹងលទ្ធផល សូមពិនិត្យម្តងទៀតមុនទទួលប្រាក់ជាលើកទីពីរ")


def _secret() -> str:
    s = get_settings()
    return s.KHQR_CALLBACK_SECRET or hashlib.sha256(f"khqr:{s.JWT_SECRET_KEY}".encode()).hexdigest()


def sign(body: bytes, timestamp: str) -> str:
    return hmac.new(_secret().encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def signature_fits(body: bytes, timestamp: str, signature: str) -> bool:
    try:
        fresh = abs(time.time() - int(timestamp)) <= CALLBACK_FRESH_SECONDS
    except ValueError:
        return False
    return fresh and hmac.compare_digest(sign(body, timestamp).encode(), signature.encode())


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def qr_payload(account: ReceivingAccount, amount: Decimal, reference: str) -> str:
    """EMV merchant QR with the fields KHQR uses, closed by CRC-16/CCITT."""
    body = "".join((
        _tlv("00", "01"), _tlv("01", "12"), _tlv("29", _tlv("00", account.khqr_id[:32])), _tlv("52", "5999"), _tlv("53", CURRENCY_CODE[account.currency]),
        _tlv("54", text(amount, account.currency)), _tlv("58", "KH"), _tlv("59", account.account_name[:25]), _tlv("60", "Phnom Penh"),
        _tlv("62", _tlv("01", reference[:25])), "6304"))
    crc = 0xFFFF
    for byte in body.encode():
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{body}{crc:04X}"


class SandboxGateway:
    name = "sandbox"

    async def _online(self, db: AsyncSession) -> None:
        if await option(db, "sandbox_outage", False):
            raise unavailable()

    async def create(self, db: AsyncSession, account: ReceivingAccount, amount: Decimal, reference: str) -> str:
        await self._online(db)
        return qr_payload(account, amount, reference)

    async def lookup(self, db: AsyncSession, reference: str) -> list[Transfer]:
        await self._online(db)
        rows = (await db.execute(select(SandboxTransfer).where(SandboxTransfer.reference == reference).order_by(SandboxTransfer.settled_at))).scalars()
        return [Transfer(f"poll:{r.provider_tx}", r.provider_tx, r.reference, r.payee, r.currency, r.amount, aware(r.settled_at)) for r in rows]


def gateway() -> SandboxGateway:
    if get_settings().KHQR_PROVIDER == "sandbox":
        return SandboxGateway()
    raise AppException(503, "KHQR_DISABLED", "KHQR is not connected to a bank yet", "KHQR មិនទាន់បានភ្ជាប់ជាមួយធនាគារនៅឡើយទេ")


async def approved_account(db: AsyncSession, branch_id: uuid.UUID, currency: str) -> ReceivingAccount:
    """FR-003: while a new beneficiary waits for review, nobody can be asked to pay."""
    rows = (await db.execute(select(ReceivingAccount).where(ReceivingAccount.branch_id == branch_id, ReceivingAccount.currency == currency,
                                                            ReceivingAccount.status.in_(("APPROVED", "PENDING"))))).scalars().all()
    if any(r.status == "PENDING" for r in rows):
        raise conflict("BENEFICIARY_UNDER_REVIEW", "The receiving account of this branch is being reviewed", "គណនីទទួលប្រាក់របស់សាខានេះកំពុងត្រូវបានពិនិត្យ")
    if not rows:
        raise conflict("NO_BENEFICIARY", f"This branch has no approved {currency} account", "សាខានេះមិនមានគណនីទទួលប្រាក់ដែលបានអនុម័ត")
    return rows[0]


async def check(db: AsyncSession, intent: Intent) -> list[GatewayEvent]:
    """Asks the bank and posts what it confirms. During an outage the intent is UNKNOWN, never paid and never free (FR-064)."""
    try:
        transfers = await gateway().lookup(db, intent.reference)
    except AppException:
        if intent.status == "ACTIVE":
            intent.status = "UNKNOWN"
        await db.commit()
        raise
    events = [await settle(db, t, "POLL") for t in transfers]
    intent = await locked(db, Intent, intent.id)
    intent.checked_at = now()
    if intent.status in ("ACTIVE", "UNKNOWN"):
        intent.status = "EXPIRED" if aware(intent.expires_at) <= now() else "ACTIVE"
    await db.commit()
    return events


async def request_payment(db: AsyncSession, contract: Contract, purpose: str, amount: Decimal, advance: bool, user_id: Optional[uuid.UUID]) -> Intent:
    """FR-058: refreshing gives the same reference. A new one is made only after the bank was asked about the old one."""
    stmt = select(Intent).where(Intent.contract_id == contract.id, Intent.status.in_(("ACTIVE", "UNKNOWN")))
    current = (await db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()
    if current:
        same = (current.purpose, current.amount, current.advance) == (purpose, amount, advance)
        if same and current.status == "ACTIVE" and aware(current.expires_at) > now():
            return current
        await check(db, current)
        contract = await locked(db, Contract, contract.id, "Contract")
        current = await locked(db, Intent, current.id)
        if current.status == "PAID":
            raise conflict("ALREADY_PAID", "The earlier QR was paid in the meantime. Load the agreement again", "QR មុនត្រូវបានបង់រួចហើយ។ សូមផ្ទុកកិច្ចសន្យាឡើងវិញ")
        if current.status == "ACTIVE":
            current.status = "CANCELLED"
        await db.flush()
    account = await approved_account(db, contract.branch_id, contract.currency)
    reference = await branch_number(db, contract.branch_id, "QR")
    intent = Intent(reference=reference, contract_id=contract.id, branch_id=contract.branch_id, receiving_account_id=account.id, purpose=purpose, currency=contract.currency,
                    amount=amount, advance=advance, qr_payload=await gateway().create(db, account, amount, reference),
                    expires_at=now() + timedelta(minutes=get_settings().KHQR_INTENT_MINUTES), created_by=user_id)
    db.add(intent)
    await db.flush()
    return intent


async def settle(db: AsyncSession, t: Transfer, source: str) -> GatewayEvent:
    """The only way for a provider message to become money. Callback and polling both come here (FR-061)."""
    provider = get_settings().KHQR_PROVIDER
    first = await insert_first(db, GatewayEvent, id=uuid.uuid4(), provider=provider, event_id=t.event_id, source=source, reference=t.reference, provider_tx=t.provider_tx,
                               payee=t.payee, currency=t.currency, amount=t.amount, settled_at=t.settled_at, status="RECEIVED")
    event = (await db.execute(select(GatewayEvent).where(GatewayEvent.provider == provider, GatewayEvent.event_id == t.event_id)
                              .execution_options(populate_existing=True))).scalar_one()
    if not first:
        return event
    found = await db.scalar(select(Intent.id).where(Intent.reference == t.reference))
    intent, reason = None, None
    if found:
        contract = await locked(db, Contract, await db.scalar(select(Intent.contract_id).where(Intent.id == found)), "Contract")
        intent = await locked(db, Intent, found, "Intent")
        account = await db.get(ReceivingAccount, intent.receiving_account_id)
        event.branch_id, event.contract_id = intent.branch_id, intent.contract_id
        known = (await db.execute(select(GatewayEvent).where(GatewayEvent.provider == provider, GatewayEvent.provider_tx == t.provider_tx, GatewayEvent.id != event.id,
                                                             GatewayEvent.status != "DUPLICATE").limit(1))).scalar_one_or_none()
        if known:
            event.status, event.payment_id = "DUPLICATE", known.payment_id
            await db.commit()
            return event
        if t.payee != account.khqr_id:
            reason = "PAYEE_MISMATCH"
        elif t.currency != intent.currency:
            reason = "CURRENCY_MISMATCH"
        elif t.amount != intent.amount:
            reason = "AMOUNT_MISMATCH"
        elif intent.status == "PAID":
            reason = "SECOND_PAYMENT"
        elif t.settled_at > aware(intent.expires_at):
            reason = "LATE_TRANSFER"
        elif contract.status != ("SIGNED" if intent.purpose == "DEPOSIT" else "ACTIVE"):
            reason = "CONTRACT_STATE"
        elif await db.scalar(select(PeriodClose.id).where(PeriodClose.branch_id == intent.branch_id, PeriodClose.business_date == today())):
            reason = "PERIOD_CLOSED"  # the money is real, so it is kept for review and posted on the next day
    else:
        reason = "UNKNOWN_REFERENCE"
        account = (await db.execute(select(ReceivingAccount).where(ReceivingAccount.khqr_id == t.payee).limit(1))).scalar_one_or_none()
        event.branch_id = account.branch_id if account else None
    if reason:
        event.status, event.review_reason = "REVIEW", reason
        await notify(db, title="A bank transfer needs review", message="Open the payment review list", severity="WARNING", href="/pay/review", role_code="ACCOUNTANT", category="payments")
    else:
        payment, _ = await post_payment(db, contract, purpose=intent.purpose, method="KHQR", amount=t.amount, user_id=intent.created_by, event_at=t.settled_at,
                                        advance=intent.advance, receiving_account_id=account.id, intent_id=intent.id, provider_tx=t.provider_tx)
        intent.status = "PAID"
        event.status, event.payment_id = "POSTED", payment.id
    await db.commit()
    return event


def describe(intent: Intent) -> dict[str, Any]:
    status = intent.status
    if status == "ACTIVE" and aware(intent.expires_at) <= now():
        status = "UNKNOWN"  # expired here, but the bank was not asked yet
    return {"id": str(intent.id), "reference": intent.reference, "contract_id": str(intent.contract_id), "purpose": intent.purpose, "currency": intent.currency,
            "amount": text(intent.amount, intent.currency), "status": status, "expires_at": aware(intent.expires_at).isoformat(), "qr_payload": intent.qr_payload,
            "sandbox": get_settings().KHQR_PROVIDER == "sandbox"}
