"""FIN and OPS: drawers, bank match, journal, period close, exports (SRS 7.14, 7.16)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
import uuid
from sqlalchemy import CheckConstraint, Date, DateTime, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, user_ref


class Shift(Base, UUIDMixin, TimestampMixin):
    """OPEN -> CLOSED when the count fits, or OPEN -> VARIANCE -> EXPLAINED -> CLOSED."""

    __tablename__ = "shifts"
    __table_args__ = (
        Index("one_open_drawer", "terminal_id", "currency", unique=True, postgresql_where=text("status = 'OPEN'"), sqlite_where=text("status = 'OPEN'")),
    )

    shift_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    terminal_id: Mapped[uuid.UUID] = fk("terminals.id")
    cashier_id: Mapped[uuid.UUID] = fk("users.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    opening_float: Mapped[Decimal] = money()
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False, index=True)
    denominations: Mapped[Optional[dict[str, int]]] = mapped_column(JSONType, nullable=True)
    counted: Mapped[Optional[Decimal]] = money(None, nullable=True)
    expected: Mapped[Optional[Decimal]] = money(None, nullable=True)
    variance: Mapped[Optional[Decimal]] = money(None, nullable=True)
    counted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[OptUUID] = user_ref()
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    terminal = relationship("Terminal")
    cashier = relationship("User", foreign_keys=[cashier_id])


class CashMove(Base, UUIDMixin, TimestampMixin):
    """Drop to the safe, paid-out or float added. Counts only after another person confirmed it (FR-106)."""

    __tablename__ = "cash_moves"

    shift_id: Mapped[uuid.UUID] = fk("shifts.id")
    kind: Mapped[str] = mapped_column(String(15), nullable=False)  # DROP, PAID_OUT, FLOAT_IN, REFUND
    amount: Mapped[Decimal] = money()
    evidence_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    refund_id: Mapped[OptUUID] = fk("refunds.id", nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="PENDING", nullable=False, index=True)
    confirmed_by: Mapped[OptUUID] = user_ref()
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    shift: Mapped["Shift"] = relationship()


class BankBatch(Base, UUIDMixin, TimestampMixin):
    """FR-109: confirmed electronic payments less fees and refunds, against what the bank paid in."""

    __tablename__ = "bank_batches"
    __table_args__ = (UniqueConstraint("receiving_account_id", "batch_no", name="uq_bank_batch"),)

    receiving_account_id: Mapped[uuid.UUID] = fk("receiving_accounts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    batch_no: Mapped[str] = mapped_column(String(60), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    value_date: Mapped[date] = mapped_column(Date, nullable=False)
    gross: Mapped[Decimal] = money()
    fees: Mapped[Decimal] = money()
    refunds: Mapped[Decimal] = money()
    expected: Mapped[Decimal] = money()
    deposited: Mapped[Decimal] = money()
    variance: Mapped[Decimal] = money()
    status: Mapped[str] = mapped_column(String(25), nullable=False, index=True)  # MATCHED, VARIANCE, RECONCILED
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[OptUUID] = user_ref()

    account = relationship("ReceivingAccount")


class Journal(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "journal_headers"
    __table_args__ = (UniqueConstraint("source_type", "source_id", name="uq_journal_source"),)

    journal_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    source_type: Mapped[str] = mapped_column(String(25), nullable=False)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    corrects_id: Mapped[OptUUID] = fk("journal_headers.id", nullable=True)
    memo: Mapped[str] = mapped_column(String(200), nullable=False)

    entries: Mapped[list["LedgerEntry"]] = relationship(back_populates="journal")


class LedgerEntry(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "ledger_entries"
    __table_args__ = (CheckConstraint("debit >= 0 AND credit >= 0", name="ck_ledger_sign"),)

    journal_id: Mapped[uuid.UUID] = fk("journal_headers.id")
    account: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    contract_id: Mapped[OptUUID] = fk("contracts.id", nullable=True)
    debit: Mapped[Decimal] = money()
    credit: Mapped[Decimal] = money()

    journal: Mapped["Journal"] = relationship(back_populates="entries")


class PeriodClose(Base, UUIDMixin, TimestampMixin):
    """FR-111: a signed day. The report is stored, so it can always be shown again as it was."""

    __tablename__ = "period_closes"
    __table_args__ = (UniqueConstraint("branch_id", "business_date", name="uq_period_close"),)

    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class ReportJob(Base, UUIDMixin, TimestampMixin):
    """FR-123: every download checks again whether this person may still see it."""

    __tablename__ = "report_jobs"

    report: Mapped[str] = mapped_column(String(30), nullable=False)
    format: Mapped[str] = mapped_column(String(5), nullable=False)
    requester_id: Mapped[uuid.UUID] = fk("users.id")
    branch_ids: Mapped[Optional[list[str]]] = mapped_column(JSONType, nullable=True)  # none = every branch
    filters: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    row_count: Mapped[int] = mapped_column(nullable=False)
    object_key: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(20), nullable=False)
