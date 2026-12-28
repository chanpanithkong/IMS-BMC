"""Small database helpers: row locks, first-writer-wins inserts, audit, numbers."""
import uuid
from typing import Any, Optional
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_client_ip
from app.core.exceptions import AppException, conflict, not_found
from app.models.auth import Branch
from app.models.payments import RequestKey
from app.services.common import next_document_number, record_audit_log
from app.services.digest import digest


async def locked(db: AsyncSession, model, record_id: uuid.UUID, what: str = "Record"):
    """The row, locked and read again: without populate_existing a waiting request would go on with the old values."""
    row = (await db.execute(select(model).where(model.id == record_id).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise not_found(what)
    return row


async def insert_first(db: AsyncSession, model, **values: Any) -> bool:
    """INSERT ... ON CONFLICT DO NOTHING. False = somebody else was first (and has finished)."""
    insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    return (await db.execute(insert(model).values(**values).on_conflict_do_nothing())).rowcount == 1


async def audit(db: AsyncSession, request: Optional[Request], user: Optional[CurrentUser], action: str, record: Any,
                old: Optional[dict] = None, new: Optional[dict] = None, reason: Optional[str] = None) -> None:
    await record_audit_log(db, user_id=user.id if user else None, role_code=user.role_code if user else None,
                           client_ip=get_client_ip(request) if request else None, endpoint=str(request.url.path)[:200] if request else None,
                           action=action[:30], entity_type=type(record).__name__, entity_id=str(record.id), old_values=old, new_values=new, reason=reason)


async def branch_number(db: AsyncSession, branch_id: uuid.UUID, kind: str) -> str:
    """Appendix G: PP01-CTR-2027-000001, one sequence per branch, kind and year."""
    code = (await db.get(Branch, branch_id)).code
    return await next_document_number(db, f"{code}-{kind}"[:20], prefix=f"{code}-{kind}", pad=6)


def check_version(sent: int, current: int) -> None:
    if sent != current:
        raise stale()


def stale(message: str = "This record changed in the meantime. Load it again and compare") -> AppException:
    return AppException(412, "STALE_VERSION", message, "កំណត់ត្រានេះបានផ្លាស់ប្តូរ។ សូមផ្ទុកឡើងវិញ ហើយប្រៀបធៀប")


async def claim_key(db: AsyncSession, user: CurrentUser, key: Optional[str], operation: str, target: Any, body: Any) -> RequestKey:
    """Idempotency-Key. `response` is set when the same request was already done; answer with it and do nothing."""
    if not key or not 8 <= len(key) <= 80:
        raise AppException(400, "IDEMPOTENCY_KEY_REQUIRED", "Send an Idempotency-Key header of 8 to 80 characters", "ត្រូវការ Idempotency-Key")
    body_digest = digest(body)
    await insert_first(db, RequestKey, id=uuid.uuid4(), user_id=user.id, key=key, operation=operation, target=str(target), body_digest=body_digest)
    row = (await db.execute(select(RequestKey).where(RequestKey.user_id == user.id, RequestKey.key == key))).scalar_one()
    if (row.operation, row.target, row.body_digest) != (operation, str(target), body_digest):
        raise conflict("IDEMPOTENCY_CONFLICT", "This key was already used for another request", "លេខសម្គាល់នេះត្រូវបានប្រើសម្រាប់សំណើផ្សេងរួចហើយ")
    return row
