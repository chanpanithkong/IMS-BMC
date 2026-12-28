"""APP: applications, guarantors and decisions (SRS 7.5)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
import uuid
from sqlalchemy import Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, user_ref


class Application(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "applications"

    application_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    quote_id: Mapped[uuid.UUID] = fk("quotes.id")
    status: Mapped[str] = mapped_column(String(25), default="DRAFT", nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # FR-034: three separate figures, each with the date of its source
    income: Mapped[Optional[Decimal]] = money(None, nullable=True)
    income_source: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    income_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    commitments: Mapped[Optional[Decimal]] = money(None, nullable=True)
    commitments_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_id: Mapped[OptUUID] = user_ref()
    # FR-039: the approval is bound to this digest
    approved_digest: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    invalid_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    customer = relationship("Customer")
    quote = relationship("Quote")
    guarantors: Mapped[list["Guarantor"]] = relationship()
    decisions: Mapped[list["ApplicationDecision"]] = relationship(order_by="ApplicationDecision.created_at")


class Guarantor(Base, UUIDMixin, TimestampMixin):
    """FR-014: a separately verified person with an explicit scope."""

    __tablename__ = "guarantors"
    __table_args__ = (UniqueConstraint("application_id", "person_id", name="uq_guarantor"),)

    application_id: Mapped[uuid.UUID] = fk("applications.id")
    person_id: Mapped[uuid.UUID] = fk("customers.id")
    scope: Mapped[str] = mapped_column(Text, nullable=False)

    person = relationship("Customer")


class ApplicationDecision(Base, UUIDMixin, TimestampMixin):
    """Append-only (FR-040, FR-124). An appeal adds a row that points to the first one."""

    __tablename__ = "decisions"

    application_id: Mapped[uuid.UUID] = fk("applications.id")
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(String(25), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)  # internal
    customer_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    principal: Mapped[Decimal] = money()
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    limit_applied: Mapped[Optional[Decimal]] = money(None, nullable=True)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    appeal_of_id: Mapped[OptUUID] = fk("decisions.id", nullable=True)
