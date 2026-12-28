"""Phase 3 (SRS Section 24): Data-sharing approval governance, external accounting connectors, and pluggable payment providers."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
import uuid
from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin
from app.models.fields import OptUUID, fk, money, user_ref


class DataSharingApproval(Base, UUIDMixin, TimestampMixin):
    """SRS 24: Separate dual-control data-sharing approval required before any external connector or provider can transmit data."""

    __tablename__ = "data_sharing_approvals"

    approval_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    partner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(30), nullable=False)  # ACCOUNTING, PAYMENT_PROVIDER
    data_scope: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)  # e.g. ["AGGREGATE_JOURNALS", "PAYMENT_REFS"]
    pii_included: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    legal_basis: Mapped[str] = mapped_column(String(200), nullable=False)
    expires_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="PROPOSED", nullable=False, index=True)  # PROPOSED, APPROVED, REVOKED, REJECTED
    approved_by: Mapped[OptUUID] = user_ref()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    revoked_by: Mapped[OptUUID] = user_ref()
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoke_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class AccountingConnector(Base, UUIDMixin, TimestampMixin):
    """SRS 24: External accounting system connector (QuickBooks, Xero, SAP, Generic CSV/IIF/JSON) gated by DataSharingApproval."""

    __tablename__ = "accounting_connectors"

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    vendor: Mapped[str] = mapped_column(String(30), nullable=False)  # QUICKBOOKS, XERO, SAP_B1, GENERIC_JSON, GENERIC_CSV
    export_format: Mapped[str] = mapped_column(String(20), default="JSON", nullable=False)  # JSON, CSV, IIF
    endpoint_url: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    account_mapping: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict, nullable=False)  # internal code -> external GL code
    data_sharing_approval_id: Mapped[OptUUID] = fk("data_sharing_approvals.id", nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="DISABLED", nullable=False, index=True)  # DISABLED, ACTIVE, SUSPENDED
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    approval: Mapped[Optional["DataSharingApproval"]] = relationship()


class AccountingSyncBatch(Base, UUIDMixin, TimestampMixin):
    """Idempotent journal export/sync batch sent to an external accounting connector."""

    __tablename__ = "accounting_sync_batches"
    __table_args__ = (
        UniqueConstraint("connector_id", "period_start", "period_end", "currency", name="uq_sync_batch_period"),
    )

    batch_no: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    connector_id: Mapped[uuid.UUID] = fk("accounting_connectors.id")
    branch_id: Mapped[OptUUID] = fk("branches.id", nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    journal_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_debit: Mapped[Decimal] = money()
    total_credit: Mapped[Decimal] = money()
    payload_preview: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="EXPORTED", nullable=False, index=True)  # EXPORTED, CONFIRMED, FAILED
    synced_by: Mapped[OptUUID] = user_ref()
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PaymentProviderConfig(Base, UUIDMixin, TimestampMixin):
    """SRS 24: Pluggable payment provider registry (Bakong KHQR, ABA PayWay, Wing, ACLEDA, Sandbox) gated by DataSharingApproval."""

    __tablename__ = "payment_providers"

    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    adapter_type: Mapped[str] = mapped_column(String(30), nullable=False)  # BAKONG_KHQR, ABA_PAYWAY, WING_MONEY, ACLEDA_XCHANGE, SANDBOX
    currencies: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)  # ["USD", "KHR"]
    webhook_url: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    data_sharing_approval_id: Mapped[OptUUID] = fk("data_sharing_approvals.id", nullable=True)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(25), default="DISABLED", nullable=False, index=True)  # DISABLED, ACTIVE, SUSPENDED
    last_tested_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_result: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    approval: Mapped[Optional["DataSharingApproval"]] = relationship()
