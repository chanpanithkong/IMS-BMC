"""PAY and ALC: payments, KHQR intents, provider events, receipts, allocations, credits (SRS 7.8, 7.9)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
import uuid
from sqlalchemy import CheckConstraint, Date, DateTime, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, user_ref


class Payment(Base, UUIDMixin, TimestampMixin):
    """Confirmed funds. `amount` is what counts for the customer; tendered and change are only on cash."""

    __tablename__ = "payments"
    __table_args__ = (
        Index("one_provider_transfer", "receiving_account_id", "provider_tx", unique=True,
              postgresql_where=text("provider_tx IS NOT NULL"), sqlite_where=text("provider_tx IS NOT NULL")),
        Index("one_paper_receipt", "branch_id", "paper_no", unique=True,
              postgresql_where=text("paper_no IS NOT NULL"), sqlite_where=text("paper_no IS NOT NULL")),
    )

    reference: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    purpose: Mapped[str] = mapped_column(String(15), nullable=False)  # DEPOSIT, INSTALLMENT
    method: Mapped[str] = mapped_column(String(15), nullable=False)   # CASH, KHQR, MANUAL
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = money()
    tendered: Mapped[Optional[Decimal]] = money(None, nullable=True)
    change_given: Mapped[Optional[Decimal]] = money(None, nullable=True)
    shift_id: Mapped[OptUUID] = fk("shifts.id", nullable=True)
    receiving_account_id: Mapped[OptUUID] = fk("receiving_accounts.id", nullable=True)
    intent_id: Mapped[OptUUID] = fk("intents.id", nullable=True)
    provider_tx: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    paper_no: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)  # when the money moved
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)          # when it was posted
    advance: Mapped[bool] = mapped_column(default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="POSTED", nullable=False, index=True)
    bank_batch_id: Mapped[OptUUID] = fk("bank_batches.id", nullable=True)

    contract = relationship("Contract")
    receipt: Mapped[Optional["Receipt"]] = relationship(back_populates="payment", uselist=False)


class Intent(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "intents"
    __table_args__ = (
        Index("one_active_intent", "contract_id", unique=True, postgresql_where=text("status IN ('ACTIVE','UNKNOWN')"),
              sqlite_where=text("status IN ('ACTIVE','UNKNOWN')")),
    )

    reference: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    receiving_account_id: Mapped[uuid.UUID] = fk("receiving_accounts.id")
    purpose: Mapped[str] = mapped_column(String(15), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = money()
    advance: Mapped[bool] = mapped_column(default=False, nullable=False)
    qr_payload: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="ACTIVE", nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class GatewayEvent(Base, UUIDMixin, TimestampMixin):
    """Authenticated provider messages. POSTED, DUPLICATE, REVIEW, RESOLVED."""

    __tablename__ = "gateway_events"
    __table_args__ = (UniqueConstraint("provider", "event_id", name="one_gateway_event"),)

    provider: Mapped[str] = mapped_column(String(25), nullable=False)
    event_id: Mapped[str] = mapped_column(String(80), nullable=False)
    source: Mapped[str] = mapped_column(String(15), nullable=False)  # CALLBACK, POLL
    reference: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    provider_tx: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    payee: Mapped[str] = mapped_column(String(60), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = money()
    settled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(25), nullable=False, index=True)
    review_reason: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    branch_id: Mapped[OptUUID] = fk("branches.id", nullable=True)
    contract_id: Mapped[OptUUID] = fk("contracts.id", nullable=True)
    payment_id: Mapped[OptUUID] = fk("payments.id", nullable=True)
    resolution: Mapped[Optional[str]] = mapped_column(String(25), nullable=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[OptUUID] = user_ref()


class SandboxTransfer(Base, UUIDMixin, TimestampMixin):
    """The books of the simulated bank. Used only with KHQR_PROVIDER=sandbox."""

    __tablename__ = "sandbox_transfers"

    reference: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    provider_tx: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    payee: Mapped[str] = mapped_column(String(60), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = money()
    settled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Receipt(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "receipts"

    payment_id: Mapped[uuid.UUID] = fk("payments.id", unique=True)
    receipt_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    print_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    payment: Mapped["Payment"] = relationship(back_populates="receipt")


class Allocation(Base, UUIDMixin, TimestampMixin):
    """Append-only. A correction adds the same amounts with a minus sign."""

    __tablename__ = "allocations"

    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    payment_id: Mapped[uuid.UUID] = fk("payments.id")
    due_id: Mapped[uuid.UUID] = fk("dues.id")
    credit_id: Mapped[OptUUID] = fk("credits.id", nullable=True)
    reversal_id: Mapped[OptUUID] = fk("reversals.id", nullable=True)
    kind: Mapped[str] = mapped_column(String(15), nullable=False)  # PRINCIPAL, CHARGE
    amount: Mapped[Decimal] = money()
    seq: Mapped[int] = mapped_column(Integer, nullable=False)


class Credit(Base, UUIDMixin, TimestampMixin):
    """FR-068: money above the payable amount, waiting for a decision."""

    __tablename__ = "credits"
    __table_args__ = (CheckConstraint("remaining >= 0 AND reserved >= 0 AND reserved <= remaining", name="ck_credit_balance"),)

    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    payment_id: Mapped[uuid.UUID] = fk("payments.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = money()
    remaining: Mapped[Decimal] = money()
    reserved: Mapped[Decimal] = money()

    contract = relationship("Contract")


class Refund(Base, UUIDMixin, TimestampMixin):
    """REQUESTED -> APPROVED -> PAID, or REJECTED. Paid once (AT-07)."""

    __tablename__ = "refunds"

    refund_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    credit_id: Mapped[OptUUID] = fk("credits.id", nullable=True)
    deposit_id: Mapped[OptUUID] = fk("deposits.id", nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = money()
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="REQUESTED", nullable=False, index=True)
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_method: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    paid_reference: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    paid_by: Mapped[OptUUID] = user_ref()
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    business_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    contract = relationship("Contract")


class Reversal(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "reversals"
    __table_args__ = (
        Index("one_open_reversal", "payment_id", unique=True, postgresql_where=text("status <> 'REJECTED'"), sqlite_where=text("status <> 'REJECTED'")),
    )

    payment_id: Mapped[uuid.UUID] = fk("payments.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="REQUESTED", nullable=False, index=True)
    decided_by: Mapped[OptUUID] = user_ref()
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    shift_id: Mapped[OptUUID] = fk("shifts.id", nullable=True)  # set when the drawer was still open
    business_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    payment: Mapped["Payment"] = relationship()


class RequestKey(Base, UUIDMixin, TimestampMixin):
    """SRS 15.5: Idempotency-Key, stored with the answer in the same transaction as the work."""

    __tablename__ = "request_keys"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_request_key"),)

    user_id: Mapped[uuid.UUID] = fk("users.id")
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    operation: Mapped[str] = mapped_column(String(60), nullable=False)
    target: Mapped[str] = mapped_column(String(80), nullable=False)
    body_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    response: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONType, nullable=True)
