"""AMD: Rescheduling, returned assets, settlement adjustments, and loss review (FR-097 to FR-104)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
import uuid
from sqlalchemy import Date, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, rate, user_ref


class Amendment(Base, UUIDMixin, TimestampMixin):
    """FR-097 to FR-101: Reschedule request -> independent approval -> customer consent -> atomic activation."""

    __tablename__ = "amendments"

    amendment_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_doc_ref: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    new_term_count: Mapped[int] = mapped_column(Integer, nullable=False)
    new_frequency: Mapped[str] = mapped_column(String(15), default="MONTHLY", nullable=False)
    new_method: Mapped[str] = mapped_column(String(15), default="ZERO", nullable=False)
    new_rate: Mapped[Decimal] = rate()
    added_fee: Mapped[Decimal] = money()  # FR-099: shown separately, never silently capitalized
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)    # FR-098 balance snapshot
    comparison: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)  # FR-099 old vs new
    proposed_dues: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)
    terms_digest: Mapped[str] = mapped_column(String(64), nullable=False)         # FR-100 exact document digest
    status: Mapped[str] = mapped_column(String(25), default="DRAFT", nullable=False, index=True)
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    consented_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    consent_method: Mapped[Optional[str]] = mapped_column(String(25), nullable=True)
    consent_evidence_ref: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    consent_digest: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    consented_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_by: Mapped[OptUUID] = user_ref()
    activated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    new_schedule_id: Mapped[OptUUID] = fk("schedules.id", nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    contract = relationship("Contract")


class AssetReturn(Base, UUIDMixin, TimestampMixin):
    """FR-102, FR-103: Voluntary return condition, custody, valuation, and linked settlement adjustment."""

    __tablename__ = "asset_returns"

    return_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    asset_id: Mapped[uuid.UUID] = fk("assets.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    condition: Mapped[str] = mapped_column(String(25), nullable=False)  # GOOD, FAIR, DAMAGED, SALVAGE
    custody_location: Mapped[str] = mapped_column(String(120), nullable=False)
    inspection_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="RECEIVED", nullable=False, index=True)
    eligible_principal: Mapped[Decimal] = money()
    proposed_value: Mapped[Optional[Decimal]] = money(None, nullable=True)
    approved_value: Mapped[Optional[Decimal]] = money(None, nullable=True)
    remaining_after_credit: Mapped[Optional[Decimal]] = money(None, nullable=True)
    valued_by: Mapped[OptUUID] = user_ref()
    valued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    calculation_detail: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONType, nullable=True)

    contract = relationship("Contract")
    asset = relationship("Asset")


class LossCase(Base, UUIDMixin, TimestampMixin):
    """FR-104: Separates accounting write-off from contractual forgiveness; never issues a paid certificate."""

    __tablename__ = "loss_cases"

    case_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contract_id: Mapped[uuid.UUID] = fk("contracts.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    eligible_principal: Mapped[Decimal] = money()
    write_off_amount: Mapped[Decimal] = money()
    decision: Mapped[str] = mapped_column(String(30), nullable=False)  # ACCOUNTING_WRITE_OFF, CONTRACTUAL_FORGIVENESS
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="PROPOSED", nullable=False, index=True)
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[OptUUID] = user_ref()
    recorded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    contract = relationship("Contract")
