"""Phase 2 modules: SET, AMD, COL, WEB, ARR late charges, OPS recovery & retention.

Revision ID: 0002_phase2_modules
Revises: 0001_baseline
Create Date: 2026-12-28
"""
from alembic import op
from app.core.database import Base
import app.models  # noqa: F401

revision = "0002_phase2_modules"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

PHASE2_TABLES = [
    "charge_rules", "late_assessments", "charge_waivers", "charge_pauses",
    "payoff_quotes", "payoff_rebates", "contract_closures", "clearance_certificates", "document_releases",
    "amendments", "asset_returns", "loss_cases",
    "collection_cases", "contacts_log", "promises", "dispute_cases", "hardship_requests", "reminder_messages",
    "portal_enrollments", "portal_links", "bot_links", "portal_downloads", "support_requests",
    "recovery_cases", "retention_policies", "preservation_holds",
]


def upgrade() -> None:
    bind = op.get_bind()
    tables = [Base.metadata.tables[t] for t in PHASE2_TABLES if t in Base.metadata.tables]
    Base.metadata.create_all(bind=bind, tables=tables, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    tables = [Base.metadata.tables[t] for t in reversed(PHASE2_TABLES) if t in Base.metadata.tables]
    Base.metadata.drop_all(bind=bind, tables=tables, checkfirst=True)
