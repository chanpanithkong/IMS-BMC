"""SRS 7.16 FR-124: the database itself refuses to change history, also for somebody with a database console."""
from sqlalchemy import DDL, event

from app.core.database import Base

APPEND_ONLY = (
    "audit_logs", "decisions", "allocations", "ledger_entries", "journal_headers",
    "signatures", "period_closes", "consent_history", "clearance_certificates", "contacts_log",
)

_PG_FUNCTION = DDL("""
CREATE OR REPLACE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'append-only table %%: rows are corrected with a new row', TG_TABLE_NAME; END $$
""")

for _name in APPEND_ONLY:
    _table = Base.metadata.tables[_name]
    event.listen(_table, "after_create", _PG_FUNCTION.execute_if(dialect="postgresql"))
    event.listen(_table, "after_create", DDL(
        f"CREATE TRIGGER {_name}_append_only BEFORE UPDATE OR DELETE ON {_name} FOR EACH ROW EXECUTE FUNCTION refuse_change()"
    ).execute_if(dialect="postgresql"))
    for _verb in ("UPDATE", "DELETE"):
        event.listen(_table, "after_create", DDL(
            f"CREATE TRIGGER {_name}_no_{_verb.lower()} BEFORE {_verb} ON {_name} BEGIN SELECT RAISE(ABORT, 'append-only table {_name}'); END"
        ).execute_if(dialect="sqlite"))
