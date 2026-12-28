"""Phase 3: External accounting connectors, pluggable payment providers, and data-sharing approval governance.

Revision ID: 0003_phase3_integrations
Revises: 0002_phase2_modules
Create Date: 2026-12-28
"""
from alembic import op
from app.core.database import Base
import app.models  # noqa: F401

revision = "0003_phase3_integrations"
down_revision = "0002_phase2_modules"
branch_labels = None
depends_on = None

PHASE3_TABLES = [
    "data_sharing_approvals",
    "accounting_connectors",
    "accounting_sync_batches",
    "payment_providers",
]


def upgrade() -> None:
    bind = op.get_bind()
    tables = [Base.metadata.tables[t] for t in PHASE3_TABLES if t in Base.metadata.tables]
    Base.metadata.create_all(bind=bind, tables=tables, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    tables = [Base.metadata.tables[t] for t in reversed(PHASE3_TABLES) if t in Base.metadata.tables]
    Base.metadata.drop_all(bind=bind, tables=tables, checkfirst=True)
