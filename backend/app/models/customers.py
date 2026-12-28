"""CUS: customers, contacts, identity documents, duplicate flags (SRS 7.2)."""
from datetime import date, datetime
from typing import Any, Optional
import uuid
from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, user_ref


class Customer(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "customers"

    customer_no: Mapped[str] = mapped_column(String(25), unique=True, nullable=False)
    branch_id: Mapped[uuid.UUID] = fk("branches.id")
    name_en: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    name_km: Mapped[Optional[str]] = mapped_column(String(150), nullable=True, index=True)
    date_of_birth: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    id_type: Mapped[Optional[str]] = mapped_column(String(25), nullable=True)
    # SRS 19: the identifier is encrypted, and found again only through a keyed hash
    id_number_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    id_number_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    id_number_last4: Mapped[Optional[str]] = mapped_column(String(4), nullable=True)
    # FR-014: an emergency contact is a name and a number, never a guarantor
    emergency_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    emergency_phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="UNVERIFIED", nullable=False, index=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[OptUUID] = user_ref()
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    contacts: Mapped[list["CustomerContact"]] = relationship(order_by="CustomerContact.created_at")
    documents: Mapped[list["CustomerDocument"]] = relationship(order_by="CustomerDocument.created_at")


class CustomerRevision(Base, UUIDMixin, TimestampMixin):
    """FR-015: what the reviewed profile said before a sensitive edit."""

    __tablename__ = "customer_revisions"

    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    changed_fields: Mapped[list[str]] = mapped_column(JSONType, nullable=False)


class CustomerContact(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "contacts"

    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    kind: Mapped[str] = mapped_column(String(15), default="PHONE", nullable=False)
    value: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[OptUUID] = user_ref()
    verify_method: Mapped[Optional[str]] = mapped_column(String(25), nullable=True)
    purpose: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    consent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ConsentHistory(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "consent_history"

    contact_id: Mapped[uuid.UUID] = fk("contacts.id")
    consent: Mapped[bool] = mapped_column(Boolean, nullable=False)
    purpose: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    method: Mapped[Optional[str]] = mapped_column(String(25), nullable=True)


class CustomerDocument(Base, UUIDMixin, TimestampMixin):
    """FR-012: new files wait in quarantine until a reviewer has read them."""

    __tablename__ = "documents"

    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    kind: Mapped[str] = mapped_column(String(25), nullable=False)
    object_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(20), nullable=False)
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="QUARANTINED", nullable=False, index=True)
    source_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    reviewed_by: Mapped[OptUUID] = user_ref()
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class DuplicateFlag(Base, UUIDMixin, TimestampMixin):
    """FR-011: same protected identifier. A person decides; nothing is merged."""

    __tablename__ = "duplicate_flags"
    __table_args__ = (UniqueConstraint("customer_id", "other_id", name="uq_duplicate_pair"),)

    customer_id: Mapped[uuid.UUID] = fk("customers.id")
    other_id: Mapped[uuid.UUID] = fk("customers.id")
    status: Mapped[str] = mapped_column(String(25), default="OPEN", nullable=False, index=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[OptUUID] = user_ref()
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
