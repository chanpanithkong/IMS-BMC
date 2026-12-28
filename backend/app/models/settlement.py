"""ARR Phase 2 (late charges, waivers, pauses) and SET (early payoff, closure, clearance, release)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
import uuid
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, rate, user_ref


class ChargeRule(Base, UUIDMixin, TimestampMixin):
    """FR-076, FR-077: Authorized late-charge rule per branch/currency or plan. Disabled unless ACTIVE & approved."""

    __tablename__ = "charge_rules"

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    branch_id: Mapped[OptUUID] = fk("branches.id", nullable=True)  # None = company-wide
    plan_id: Mapped[OptUUID] = fk("plans.id", nullable=True)       # None = all plans
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(15), nullable=False)  # FIXED, PERCENT
    amount_or_rate: Mapped[Decimal] = rate()
    cap_amount: Mapped[Decimal] = money()           # max total late charge per due
    grace_days: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="DRAFT", nullable=False, index=True)
    review_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class LateAssessment(Base, UUIDMixin, TimestampMixin):
    """FR-077: Non-compounding assessment, unique per (due_id, period_key). No fee on fee."""

    __tablename__ = "late_assessments"
    __table_args__ = (
        UniqueConstraint("due_id", "period_key", name="uq_assessment_due_period"),
        CheckConstraint("amount > 0", name="ck_assessment_amount_pos"),
        CheckConstraint("waived_amount >= 0 AND waived_amount <= amount", name="ck_assessment_waived"),
        CheckConstraint("paid_amount >= 0 AND paid_amount <= amount - waived_amount", name="ck_assessment_paid"),
    )

    assessment_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    due_id: Mapped[uuid.UUID] = fk("dues.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    rule_id: Mapped[uuid.UUID] = fk("charge_rules.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    period_key: Mapped[str] = mapped_column(String(30), nullable=False)  # e.g. "ONCE" or "2026-12"
    assessed_on: Mapped[date] = mapped_column(Date, nullable=False)
    base_amount: Mapped[Decimal] = money()  # principal/due amount excluding prior fees
    amount: Mapped[Decimal] = money()
    waived_amount: Mapped[Decimal] = money()
    paid_amount: Mapped[Decimal] = money()
    status: Mapped[str] = mapped_column(String(25), default="ASSESSED", nullable=False, index=True)

    contract = relationship("Contract")
    due = relationship("Due")

    @property
    def open_amount(self) -> Decimal:
        return self.amount - self.waived_amount - self.paid_amount


class ChargeWaiver(Base, UUIDMixin, TimestampMixin):
    """FR-078: Requires reason and an independent approver. Never alters principal or historical due dates."""

    __tablename__ = "charge_waivers"

    waiver_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    assessment_id: Mapped[uuid.UUID] = fk("late_assessments.id")
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = money()
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="REQUESTED", nullable=False, index=True)
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    assessment: Mapped["LateAssessment"] = relationship()


class ChargePause(Base, UUIDMixin, TimestampMixin):
    """FR-080: Suspends automated charge processing on disputed amounts pending case review."""

    __tablename__ = "charge_pauses"

    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    due_id: Mapped[OptUUID] = fk("dues.id", nullable=True)  # None = entire contract paused
    dispute_id: Mapped[OptUUID] = fk("dispute_cases.id", nullable=True)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    paused_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resumed_by: Mapped[OptUUID] = user_ref()


class PayoffQuote(Base, UUIDMixin, TimestampMixin):
    """FR-089 to FR-091: Early payoff quote bound to as_of, schedule version, and contract ledger_seq watermark."""

    __tablename__ = "payoff_quotes"

    quote_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    schedule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    ledger_seq: Mapped[int] = mapped_column(Integer, nullable=False)  # FR-091 watermark
    outstanding_principal: Mapped[Decimal] = money()
    earned_unpaid_charges: Mapped[Decimal] = money()
    unearned_charges: Mapped[Decimal] = money()
    rebate_amount: Mapped[Decimal] = money()          # FR-090 unearned charge rebate (never double subtracted)
    late_charges: Mapped[Decimal] = money()
    approved_adjustments: Mapped[Decimal] = money()   # net adjustments (negative reduces total)
    available_credits: Mapped[Decimal] = money()      # free customer credits
    total_payable: Mapped[Decimal] = money()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="ACTIVE", nullable=False, index=True)

    contract = relationship("Contract")


class PayoffRebate(Base, UUIDMixin, TimestampMixin):
    """API-SET-02: Approved early-settlement rebate attached to a payoff quote."""

    __tablename__ = "payoff_rebates"

    quote_id: Mapped[uuid.UUID] = fk("payoff_quotes.id")
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = money()
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="REQUESTED", nullable=False, index=True)
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    quote: Mapped["PayoffQuote"] = relationship()


class ContractClosure(Base, UUIDMixin, TimestampMixin):
    """FR-092, FR-093, FR-096: Controlled closure after verified payoff and zero pending disputes/credits/intents."""

    __tablename__ = "contract_closures"

    closure_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    quote_id: Mapped[OptUUID] = fk("payoff_quotes.id", nullable=True)
    payment_id: Mapped[OptUUID] = fk("payments.id", nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="PENDING_REVIEW", nullable=False, index=True)
    closed_by: Mapped[OptUUID] = user_ref()
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reopen_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reopen_requested_by: Mapped[OptUUID] = user_ref()
    reopen_approved_by: Mapped[OptUUID] = user_ref()
    reopened_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    contract = relationship("Contract")


class ClearanceCertificate(Base, UUIDMixin, TimestampMixin):
    """FR-094: Immutable paid clearance certificate; reprints retain the original certificate_no."""

    __tablename__ = "clearance_certificates"

    certificate_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    closure_id: Mapped[uuid.UUID] = fk("contract_closures.id", unique=True)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    agreement_no: Mapped[str] = mapped_column(String(30), nullable=False)
    paid_date: Mapped[date] = mapped_column(Date, nullable=False)
    verified_balance: Mapped[Decimal] = money()
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    issued_by: Mapped[OptUUID] = user_ref()
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DocumentRelease(Base, UUIDMixin, TimestampMixin):
    """FR-095: Separate controlled document/title release with recipient acknowledgment."""

    __tablename__ = "document_releases"

    release_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    closure_id: Mapped[uuid.UUID] = fk("contract_closures.id")
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    document_type: Mapped[str] = mapped_column(String(40), nullable=False)  # TITLE_DEED, WARRANTY, REGISTRATION_CARD, OTHER
    document_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="PENDING", nullable=False, index=True)
    recipient_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    recipient_id_ref: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    acknowledgment_ref: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    released_by: Mapped[OptUUID] = user_ref()
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
