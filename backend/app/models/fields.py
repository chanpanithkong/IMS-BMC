"""Short column helpers for the IMS models."""
from decimal import Decimal
import uuid
from sqlalchemy import ForeignKey, Numeric, Uuid
from sqlalchemy.orm import mapped_column


def money(default: str | None = "0", nullable: bool = False):
    """SRS 10: NUMERIC(18,4), validated to the currency's precision by services/money.py."""
    if default is None:
        return mapped_column(Numeric(18, 4), nullable=nullable)
    return mapped_column(Numeric(18, 4), default=Decimal(default), nullable=nullable)


def rate():
    return mapped_column(Numeric(18, 10), default=Decimal("0"), nullable=False)


def fk(target: str, nullable: bool = False, unique: bool = False, ondelete: str = "RESTRICT"):
    return mapped_column(Uuid(as_uuid=True), ForeignKey(target, ondelete=ondelete), nullable=nullable, unique=unique, index=not unique)


def user_ref():
    """Who did it. Kept without a foreign key action: people are deactivated, never deleted."""
    return mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)


OptUUID = uuid.UUID | None
