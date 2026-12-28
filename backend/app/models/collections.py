"""COL: Collections work queue, respectful communication, promises, disputes, hardship (FR-081 to FR-088)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Optional
import uuid
from sqlalchemy import Date, DateTime, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, user_ref


class CollectionCase(Base, UUIDMixin, TimestampMixin):
    """FR-081, FR-088: Branch-scoped collection case; closes automatically upon verified settlement."""

    __tablename__ = "collection_cases"
    __table_args__ = (
        Index("one_open_collection_case", "contract_id", unique=True,
              postgresql_where=text("status <> 'CLOSED'"), sqlite_where=text("status <> 'CLOSED'")),
    )

    case_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    assignee_id: Mapped[OptUUID] = user_ref()
    priority: Mapped[str] = mapped_column(String(15), default="NORMAL", nullable=False)  # LOW, NORMAL, HIGH, URGENT
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False, index=True)
    next_action_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    next_action_note: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    last_contact_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    close_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    contract = relationship("Contract")
    customer = relationship("Customer")


class ContactLog(Base, UUIDMixin, TimestampMixin):
    """FR-081, FR-088: Immutable contact history preserved even after case closure."""

    __tablename__ = "contacts_log"

    case_id: Mapped[uuid.UUID] = fk("collection_cases.id")
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # PHONE, SMS, TELEGRAM, VISIT, EMAIL
    outcome: Mapped[str] = mapped_column(String(25), nullable=False)  # REACHED, NO_ANSWER, PROMISED, DISPUTED, HARDSHIP, WRONG_NUMBER
    note: Mapped[str] = mapped_column(Text, nullable=False)
    contacted_by: Mapped[OptUUID] = user_ref()
    contacted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PaymentPromise(Base, UUIDMixin, TimestampMixin):
    """FR-085, FR-122: Recorded promise without altering contract due dates; unfulfilled creates review work."""

    __tablename__ = "promises"

    promise_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    case_id: Mapped[uuid.UUID] = fk("collection_cases.id")
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    promised_amount: Mapped[Decimal] = money()
    promised_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False, index=True)  # OPEN, KEPT, BROKEN, CANCELLED
    actual_collected: Mapped[Decimal] = money()
    checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    contract = relationship("Contract")


class DisputeCase(Base, UUIDMixin, TimestampMixin):
    """FR-086, FR-080: Contested amount routed to independent reviewer; pauses late fees & suppresses reminders."""

    __tablename__ = "dispute_cases"

    dispute_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    case_id: Mapped[OptUUID] = fk("collection_cases.id", nullable=True)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    due_id: Mapped[OptUUID] = fk("dues.id", nullable=True)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    disputed_amount: Mapped[Decimal] = money()
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False, index=True)
    reviewer_id: Mapped[OptUUID] = user_ref()
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    contract = relationship("Contract")


class HardshipRequest(Base, UUIDMixin, TimestampMixin):
    """FR-087: Voluntary assistance request; never edits existing dues until approved."""

    __tablename__ = "hardship_requests"

    request_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    case_id: Mapped[OptUUID] = fk("collection_cases.id", nullable=True)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    requested_accommodation: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="SUBMITTED", nullable=False, index=True)
    reviewed_by: Mapped[OptUUID] = user_ref()
    review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    contract = relationship("Contract")


class ReminderMessage(Base, UUIDMixin, TimestampMixin):
    """FR-082 to FR-084, FR-086, FR-088: Respectful, privacy-safe reminders (1/day cap, local hours, dispute suppression)."""

    __tablename__ = "reminder_messages"

    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    due_id: Mapped[OptUUID] = fk("dues.id", nullable=True)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # SMS, TELEGRAM, APP
    cadence_stage: Mapped[str] = mapped_column(String(20), nullable=False)  # PRE_DUE_3D, DUE_DAY, OVERDUE
    local_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # FR-084: Generic private notice ONLY (never contains debt figures or guarantor info)
    body_public: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="QUEUED", nullable=False, index=True)
    suppress_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    contract = relationship("Contract")
