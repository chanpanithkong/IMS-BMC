"""SKU: products, price versions, serialised units and holds (SRS 7.3)."""
from datetime import datetime
from decimal import Decimal
from typing import Optional
import uuid
from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, user_ref


class Product(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "products"

    sku: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    name_km: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    category: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    unit: Mapped[str] = mapped_column(String(20), default="UNIT", nullable=False)
    warranty_months: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    branch_ids: Mapped[Optional[list[str]]] = mapped_column(JSONType, nullable=True)  # none = sold in every branch
    status: Mapped[str] = mapped_column(String(25), default="DRAFT", nullable=False, index=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class PriceVersion(Base, UUIDMixin, TimestampMixin):
    """FR-019: cash selling price and approved discount are kept apart."""

    __tablename__ = "price_versions"
    __table_args__ = (UniqueConstraint("product_id", "currency", "version", name="uq_price_version"),)

    product_id: Mapped[uuid.UUID] = fk("products.id")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = money()
    discount: Mapped[Decimal] = money()
    status: Mapped[str] = mapped_column(String(25), default="PENDING", nullable=False, index=True)
    reviewed_by: Mapped[OptUUID] = user_ref()
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    product: Mapped["Product"] = relationship()


class Asset(Base, UUIDMixin, TimestampMixin):
    """One physical unit. AVAILABLE -> HELD -> CONTRACTED -> DELIVERED; DAMAGED and BLOCKED are out of sale."""

    __tablename__ = "assets"

    product_id: Mapped[uuid.UUID] = fk("products.id")
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    serial: Mapped[str] = mapped_column(String(80), nullable=False)
    serial_norm: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    condition: Mapped[str] = mapped_column(String(25), default="NEW", nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="AVAILABLE", nullable=False, index=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    product: Mapped["Product"] = relationship()


class AssetHold(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "asset_holds"
    __table_args__ = (
        Index("one_active_hold", "asset_id", unique=True, postgresql_where=text("status = 'ACTIVE'"), sqlite_where=text("status = 'ACTIVE'")),
    )

    asset_id: Mapped[uuid.UUID] = fk("assets.id")
    quote_id: Mapped[OptUUID] = fk("quotes.id", nullable=True)
    contract_id: Mapped[OptUUID] = fk("contracts.id", nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="ACTIVE", nullable=False, index=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)  # none = contracted
    extended_by: Mapped[OptUUID] = user_ref()
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    end_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
