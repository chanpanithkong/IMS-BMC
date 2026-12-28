"""CTR and SCH: agreements, signatures, deposits, delivery, schedules (SRS 7.6, 7.7)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
import uuid
from sqlalchemy import CheckConstraint, Date, DateTime, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, user_ref


class Contract(Base, UUIDMixin, TimestampMixin):
    """ISSUED -> SIGNED -> ACTIVE -> SETTLED; ISSUED or SIGNED -> CANCELLED. Overdue is derived, not a status."""

    __tablename__ = "contracts"

    contract_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    application_id: Mapped[uuid.UUID] = fk("applications.id", unique=True)
    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    quote_id: Mapped[uuid.UUID] = fk("quotes.id")
    asset_id: Mapped[uuid.UUID] = fk("assets.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    net_price: Mapped[Decimal] = money()
    deposit: Mapped[Decimal] = money()
    principal: Mapped[Decimal] = money()
    charge_total: Mapped[Decimal] = money()
    status: Mapped[str] = mapped_column(String(25), default="ISSUED", nullable=False, index=True)
    # The agreement as it was rendered. The digest of these terms is what people sign.
    terms: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    allocation_order: Mapped[str] = mapped_column(String(20), nullable=False)
    signed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    settled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ledger_seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # watermark: one more for each money event

    customer = relationship("Customer")
    asset = relationship("Asset")
    signatures: Mapped[list["Signature"]] = relationship(order_by="Signature.created_at")


class Signature(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "signatures"
    __table_args__ = (UniqueConstraint("contract_id", "party", name="uq_signature_party"),)

    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    party: Mapped[str] = mapped_column(String(15), nullable=False)  # CUSTOMER, GUARANTOR, MERCHANT
    signer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    method: Mapped[str] = mapped_column(String(25), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)


class Deposit(Base, UUIDMixin, TimestampMixin):
    """HELD -> APPLIED at delivery, or RESOLUTION -> REFUND_APPROVED -> REFUNDED / RETAINED after a cancellation."""

    __tablename__ = "deposits"

    contract_id: Mapped[uuid.UUID] = fk("contracts.id", unique=True)
    payment_id: Mapped[uuid.UUID] = fk("payments.id")
    amount: Mapped[Decimal] = money()
    status: Mapped[str] = mapped_column(String(25), default="HELD", nullable=False, index=True)
    disposition: Mapped[Optional[str]] = mapped_column(String(25), nullable=True)
    disposition_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    proposed_by: Mapped[OptUUID] = user_ref()
    approved_by: Mapped[OptUUID] = user_ref()
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Delivery(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "deliveries"

    contract_id: Mapped[uuid.UUID] = fk("contracts.id", unique=True)
    asset_id: Mapped[uuid.UUID] = fk("assets.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    serial: Mapped[str] = mapped_column(String(80), nullable=False)
    condition: Mapped[str] = mapped_column(String(25), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="PREPARED", nullable=False)
    recipient_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    acknowledgement_ref: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    confirmed_by: Mapped[OptUUID] = user_ref()
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Schedule(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "schedules"
    __table_args__ = (
        UniqueConstraint("contract_id", "version", name="uq_schedule_version"),
        Index("one_active_schedule", "contract_id", unique=True, postgresql_where=text("status = 'ACTIVE'"), sqlite_where=text("status = 'ACTIVE'")),
    )

    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="ACTIVE", nullable=False)
    principal: Mapped[Decimal] = money()
    charge_total: Mapped[Decimal] = money()

    dues: Mapped[list["Due"]] = relationship(order_by="Due.ordinal")


class Due(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "dues"
    __table_args__ = (
        UniqueConstraint("schedule_id", "ordinal", name="one_due"),
        Index("ix_dues_open", "status", "effective_date"),
        CheckConstraint("principal_paid >= 0 AND principal_paid <= principal", name="ck_due_principal_paid"),
        CheckConstraint("charge_paid >= 0 AND charge_paid <= charge", name="ck_due_charge_paid"),
    )

    schedule_id: Mapped[uuid.UUID] = fk("schedules.id")
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    opening: Mapped[Decimal] = money()
    principal: Mapped[Decimal] = money()
    charge: Mapped[Decimal] = money()
    closing: Mapped[Decimal] = money()
    principal_paid: Mapped[Decimal] = money()
    charge_paid: Mapped[Decimal] = money()
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False)

    @property
    def open_principal(self) -> Decimal:
        return self.principal - self.principal_paid

    @property
    def open_charge(self) -> Decimal:
        return self.charge - self.charge_paid

    @property
    def open_amount(self) -> Decimal:
        return self.open_principal + self.open_charge


class CalendarDay(Base, UUIDMixin, TimestampMixin):
    """FR-054: a published non-business day. Signed schedules keep the dates they were signed with."""

    __tablename__ = "calendar_days"

    local_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_km: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="DRAFT", nullable=False)
    published_by: Mapped[OptUUID] = user_ref()


class Arrear(Base, UUIDMixin, TimestampMixin):
    """FR-073, FR-074: one row and one bucket per agreement."""

    __tablename__ = "arrears"

    contract_id: Mapped[uuid.UUID] = fk("contracts.id", unique=True)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    oldest_due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    days_past_due: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True)
    bucket: Mapped[str] = mapped_column(String(10), default="CURRENT", nullable=False, index=True)
    in_grace: Mapped[bool] = mapped_column(default=False, nullable=False)
    overdue_amount: Mapped[Decimal] = money()
    principal_outstanding: Mapped[Decimal] = money()
    total_outstanding: Mapped[Decimal] = money()

    contract: Mapped["Contract"] = relationship()
