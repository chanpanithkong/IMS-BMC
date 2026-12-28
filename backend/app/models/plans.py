"""PLN: plans, reviewed versions and quotes (SRS 7.4)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
import uuid
from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, rate, user_ref


class Plan(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "plans"

    code: Mapped[str] = mapped_column(String(25), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_km: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)

    versions: Mapped[list["PlanVersion"]] = relationship(back_populates="plan", order_by="PlanVersion.version")


class PlanVersion(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "plan_versions"
    __table_args__ = (UniqueConstraint("plan_id", "version", name="uq_plan_version"),)

    plan_id: Mapped[uuid.UUID] = fk("plans.id")
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="DRAFT", nullable=False, index=True)
    # FR-029: ZERO, FLAT (rate for the whole term) or REDUCING (rate per period). The unit is stored with the rate.
    method: Mapped[str] = mapped_column(String(15), nullable=False)
    rate: Mapped[Decimal] = rate()
    rate_unit: Mapped[str] = mapped_column(String(15), default="NONE", nullable=False)
    frequency: Mapped[str] = mapped_column(String(10), default="MONTHLY", nullable=False)
    tenors: Mapped[list[int]] = mapped_column(JSONType, nullable=False)
    min_deposit_pct: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal("0"), nullable=False)
    requires_guarantor: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    required_documents: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    allocation_order: Mapped[str] = mapped_column(String(20), default="PRINCIPAL_FIRST", nullable=False)
    holiday_policy: Mapped[str] = mapped_column(String(20), default="NEXT_BUSINESS_DAY", nullable=False)
    grace_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quote_valid_hours: Mapped[int] = mapped_column(Integer, default=72, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)  # exclusive
    reviewed_by: Mapped[OptUUID] = user_ref()
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    plan: Mapped["Plan"] = relationship(back_populates="versions")


class Quote(Base, UUIDMixin, TimestampMixin):
    """A priced offer. Its figures never change; another model, price or term means another quote."""

    __tablename__ = "quotes"

    quote_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    customer_id: Mapped[OptUUID] = fk("customers.id", nullable=True)
    product_id: Mapped[uuid.UUID] = fk("products.id")
    price_version_id: Mapped[uuid.UUID] = fk("price_versions.id")
    plan_version_id: Mapped[uuid.UUID] = fk("plan_versions.id")
    asset_id: Mapped[OptUUID] = fk("assets.id", nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    cash_price: Mapped[Decimal] = money()
    discount: Mapped[Decimal] = money()
    net_price: Mapped[Decimal] = money()
    deposit: Mapped[Decimal] = money()
    principal: Mapped[Decimal] = money()
    charge_total: Mapped[Decimal] = money()
    fees: Mapped[Decimal] = money()
    total_payable: Mapped[Decimal] = money()
    term_count: Mapped[int] = mapped_column(Integer, nullable=False)
    first_due_date: Mapped[date] = mapped_column(Date, nullable=False)
    rows: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    replaces_id: Mapped[OptUUID] = fk("quotes.id", nullable=True)

    customer = relationship("Customer")
    product = relationship("Product")
    asset = relationship("Asset")
    plan_version: Mapped["PlanVersion"] = relationship()
