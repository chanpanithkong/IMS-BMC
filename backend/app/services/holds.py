"""FR-020 to FR-022: exclusive holds on units."""
from datetime import timedelta
import uuid
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import conflict
from app.models.products import Asset, AssetHold
from app.services.clock import aware, now
from app.services.common import get_system_settings
from app.services.store import locked


async def option(db: AsyncSession, name: str, default):
    return ((await get_system_settings(db)).extra or {}).get(name, default)


async def active_hold(db: AsyncSession, asset_id: uuid.UUID) -> Optional[AssetHold]:
    return (await db.execute(select(AssetHold).where(AssetHold.asset_id == asset_id, AssetHold.status == "ACTIVE")
                             .execution_options(populate_existing=True))).scalar_one_or_none()


def _expired(hold: AssetHold) -> bool:
    return hold.contract_id is None and hold.expires_at is not None and aware(hold.expires_at) <= now()


async def end_hold(db: AsyncSession, asset: Asset, hold: AssetHold, status: str, reason: str) -> None:
    hold.status, hold.ended_at, hold.end_reason = status, now(), reason
    if status != "CONSUMED" and asset.status in ("HELD", "CONTRACTED"):
        asset.status = "AVAILABLE"
    await db.flush()


async def reserve(db: AsyncSession, asset_id: uuid.UUID, quote_id: uuid.UUID, user_id: Optional[uuid.UUID], minutes: Optional[int] = None) -> AssetHold:
    asset = await locked(db, Asset, asset_id, "Unit")
    hold = await active_hold(db, asset.id)
    if hold and hold.quote_id == quote_id and not _expired(hold):
        return hold
    if hold and _expired(hold):
        await end_hold(db, asset, hold, "EXPIRED", "Not used in time")
        hold = None
    if hold or asset.status != "AVAILABLE":
        raise conflict("ASSET_UNAVAILABLE", "This unit is no longer available", "ទំនិញនេះលែងមានសម្រាប់លក់ហើយ", {"status": asset.status})
    minutes = minutes or int(await option(db, "hold_minutes", 30))
    hold = AssetHold(asset_id=asset.id, quote_id=quote_id, expires_at=now() + timedelta(minutes=minutes), created_by=user_id)
    asset.status = "HELD"
    db.add(hold)
    await db.flush()
    return hold


async def release_for_quote(db: AsyncSession, quote_id: uuid.UUID, reason: str) -> None:
    for asset_id in (await db.execute(select(AssetHold.asset_id).where(AssetHold.quote_id == quote_id, AssetHold.status == "ACTIVE",
                                                                       AssetHold.contract_id.is_(None)))).scalars().all():
        asset = await locked(db, Asset, asset_id)
        hold = await active_hold(db, asset_id)
        if hold and hold.quote_id == quote_id and hold.contract_id is None:
            await end_hold(db, asset, hold, "RELEASED", reason)


async def sweep_expired(db: AsyncSession) -> int:
    """Background job. It looks again under the lock, so a unit that got its agreement in the meantime stays reserved."""
    ids = (await db.execute(select(AssetHold.asset_id).where(AssetHold.status == "ACTIVE", AssetHold.contract_id.is_(None),
                                                             AssetHold.expires_at <= now()))).scalars().all()
    count = 0
    for asset_id in ids:
        asset = await locked(db, Asset, asset_id)
        hold = await active_hold(db, asset_id)
        if hold and _expired(hold):
            await end_hold(db, asset, hold, "EXPIRED", "Not used in time")
            count += 1
        await db.commit()
    return count
