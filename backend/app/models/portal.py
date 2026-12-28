"""WEB (Customer Portal & Telegram) and OPS Phase 2 (Recovery Cases, Retention & Preservation Holds)."""
from datetime import datetime
from typing import Any, Optional
import uuid
from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, user_ref


class PortalEnrollment(Base, UUIDMixin, TimestampMixin):
    """FR-113: Single-use enrollment challenge linking a verified adult customer to a portal account."""

    __tablename__ = "portal_enrollments"

    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class PortalLink(Base, UUIDMixin, TimestampMixin):
    """FR-113, FR-119: Verified customer <-> portal user link and communication preferences."""

    __tablename__ = "portal_links"

    user_id: Mapped[uuid.UUID] = fk("users.id", unique=True)
    customer_id: Mapped[uuid.UUID] = fk("customers.id", unique=True)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    language: Mapped[str] = mapped_column(String(5), default="en", nullable=False)  # en, km
    allow_reminders: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_telegram: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="ACTIVE", nullable=False, index=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    customer = relationship("Customer")


class TelegramBotLink(Base, UUIDMixin, TimestampMixin):
    """FR-118, FR-119: Verified Telegram binding; unlinking immediately blocks Telegram delivery."""

    __tablename__ = "bot_links"

    portal_link_id: Mapped[uuid.UUID] = fk("portal_links.id")
    user_id: Mapped[uuid.UUID] = fk("users.id")
    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    telegram_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    chat_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    username: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="ACTIVE", nullable=False, index=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    unlinked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class PortalDownloadToken(Base, UUIDMixin, TimestampMixin):
    """FR-117: Short-lived, session-bound authorized download token (fails in a different household's session)."""

    __tablename__ = "portal_downloads"

    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    user_id: Mapped[uuid.UUID] = fk("users.id")
    doc_type: Mapped[str] = mapped_column(String(25), nullable=False)  # CONTRACT, RECEIPT, CLEARANCE
    doc_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    download_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class SupportRequest(Base, UUIDMixin, TimestampMixin):
    """FR-120: Customer payment inquiry, correction or payoff request with trackable case ID."""

    __tablename__ = "support_requests"

    ticket_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    contract_id: Mapped[OptUUID] = fk("contracts.id", nullable=True)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    request_type: Mapped[str] = mapped_column(String(30), nullable=False)  # PAYMENT_INQUIRY, CORRECTION, PAYOFF_REQUEST, OTHER
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False, index=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[OptUUID] = user_ref()
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    customer = relationship("Customer")


class RecoveryCase(Base, UUIDMixin, TimestampMixin):
    """FR-127, AT-08: Post-restoration provider/ledger reconciliation; holds write_lock until investigated."""

    __tablename__ = "recovery_cases"

    incident_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    branch_id: Mapped[OptUUID] = fk("branches.id", nullable=True)  # None = all branches
    owner_id: Mapped[OptUUID] = user_ref()
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    write_lock: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    missing_transfers: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False, index=True)  # OPEN, RECONCILED, CLOSED
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[OptUUID] = user_ref()
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class RetentionPolicy(Base, UUIDMixin, TimestampMixin):
    """FR-128: Approved retention period by record class."""

    __tablename__ = "retention_policies"

    record_class: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)  # CONTRACTS, PAYMENTS, AUDIT_LOGS, CUSTOMER_DOCS
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False)
    legal_basis: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="ACTIVE", nullable=False)
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class PreservationHold(Base, UUIDMixin, TimestampMixin):
    """FR-128: Legal or audit preservation hold blocking archival/exit."""

    __tablename__ = "preservation_holds"

    hold_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    record_class: Mapped[str] = mapped_column(String(40), nullable=False)
    contract_id: Mapped[OptUUID] = fk("contracts.id", nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    released_by: Mapped[OptUUID] = user_ref()
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    release_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
