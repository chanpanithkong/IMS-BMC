"""ORG: branch grants, merchant accounts, cash desks, approval limits (SRS 7.1)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Optional
import uuid
from sqlalchemy import Boolean, Date, DateTime, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, user_ref


class BranchGrant(Base, UUIDMixin, TimestampMixin):
    """FR-004: where and from when to when a person may work. No branch = every branch."""

    __tablename__ = "grants"

    user_id: Mapped[uuid.UUID] = fk("users.id")
    branch_id: Mapped[OptUUID] = fk("branches.id", nullable=True)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)  # exclusive
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[OptUUID] = user_ref()


class ReceivingAccount(Base, UUIDMixin, TimestampMixin):
    """FR-003: approved beneficiary per branch and currency, one row per version."""

    __tablename__ = "receiving_accounts"
    __table_args__ = (UniqueConstraint("branch_id", "currency", "version", name="uq_receiving_account_version"),)

    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    bank_name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_no: Mapped[str] = mapped_column(String(40), nullable=False)
    khqr_id: Mapped[str] = mapped_column(String(60), nullable=False)  # payee in the QR and in provider events
    status: Mapped[str] = mapped_column(String(25), default="PENDING", nullable=False, index=True)
    reviewed_by: Mapped[OptUUID] = user_ref()
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Terminal(Base, UUIDMixin, TimestampMixin):
    """A cash desk."""

    __tablename__ = "terminals"
    __table_args__ = (UniqueConstraint("branch_id", "code", name="uq_terminal_code"),)

    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TerminalPairing(Base, UUIDMixin, TimestampMixin):
    """FR-006: one device belongs to one desk, one desk has one device. The device keeps a random key; we keep its hash."""

    __tablename__ = "terminal_pairings"
    __table_args__ = (
        Index("one_active_device", "device_hash", unique=True, postgresql_where=text("revoked_at IS NULL"), sqlite_where=text("revoked_at IS NULL")),
        Index("one_active_desk", "terminal_id", unique=True, postgresql_where=text("revoked_at IS NULL"), sqlite_where=text("revoked_at IS NULL")),
    )

    terminal_id: Mapped[uuid.UUID] = fk("terminals.id")
    device_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    device_label: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)


class ApprovalLimit(Base, UUIDMixin, TimestampMixin):
    """FR-037: the largest financed principal a role may approve. No row = no authority."""

    __tablename__ = "approval_limits"
    __table_args__ = (UniqueConstraint("role_code", "currency", name="uq_approval_limit"),)

    role_code: Mapped[str] = mapped_column(String(40), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    max_amount: Mapped[Decimal] = money()
