"""FR-073 to FR-079: days past due from the oldest unpaid effective date, one bucket per agreement."""
from datetime import date
from typing import Iterable, Optional
import uuid
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contracts import Arrear, Contract, Due, Schedule
from app.models.plans import PlanVersion, Quote
from app.services.clock import today
from app.services.common import in_parts
from app.services.money import ZERO

BUCKETS = ("CURRENT", "1-30", "31-60", "61-90", "90+")


def bucket_of(days: int) -> str:
    return "CURRENT" if days <= 0 else "1-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else "90+"


def measure(dues: Iterable[Due], day: date, grace_days: int = 0) -> dict:
    open_dues = [d for d in dues if d.open_amount > 0]
    late = [d for d in open_dues if d.effective_date < day]
    oldest = min((d.effective_date for d in late), default=None)
    days = (day - oldest).days if oldest else 0
    return {
        "oldest_due_date": oldest, "days_past_due": days, "bucket": bucket_of(days), "in_grace": 0 < days <= grace_days,
        "overdue_amount": sum((d.open_amount for d in late), ZERO),
        "principal_outstanding": sum((d.open_principal for d in open_dues), ZERO),
        "total_outstanding": sum((d.open_amount for d in open_dues), ZERO),
    }


async def recompute(db: AsyncSession, contract_ids: Optional[Iterable[uuid.UUID]] = None) -> int:
    """Rewrites the arrears rows of these agreements, or of all of them (every night). Safe to run at any time."""
    day = today()
    if contract_ids is None:
        contract_ids = (await db.execute(select(Contract.id).where(Contract.status == "ACTIVE"))).scalars().all()
        await db.execute(delete(Arrear).where(Arrear.contract_id.in_(select(Contract.id).where(Contract.status != "ACTIVE"))))
    count = 0
    for part in in_parts(contract_ids, 1000):
        await db.flush()
        contracts = (await db.execute(select(Contract.id, Contract.branch_id, Contract.currency, Contract.status, PlanVersion.grace_days)
                                      .join(Quote, Quote.id == Contract.quote_id).join(PlanVersion, PlanVersion.id == Quote.plan_version_id)
                                      .where(Contract.id.in_(part)))).all()
        dues: dict[uuid.UUID, list[Due]] = {}
        for due in (await db.execute(select(Due).join(Schedule, Schedule.id == Due.schedule_id)
                                     .where(Due.contract_id.in_(part), Due.status != "PAID", Schedule.status == "ACTIVE"))).scalars():
            dues.setdefault(due.contract_id, []).append(due)
        rows = {a.contract_id: a for a in (await db.execute(select(Arrear).where(Arrear.contract_id.in_(part)))).scalars()}
        for contract_id, branch_id, currency, status, grace in contracts:
            row = rows.get(contract_id)
            if status != "ACTIVE":
                if row:
                    await db.delete(row)
                continue
            if row is None:
                row = Arrear(contract_id=contract_id, branch_id=branch_id, currency=currency)
                db.add(row)
            row.as_of = day
            for name, value in measure(dues.get(contract_id, []), day, grace).items():
                setattr(row, name, value)
            count += 1
        await db.flush()
    return count


async def refresh_if_new_day(db: AsyncSession) -> int:
    """The first run after local midnight ages every agreement."""
    behind = await db.scalar(select(func.count()).select_from(Arrear).where(Arrear.as_of < today()))
    if not behind:
        return 0
    count = await recompute(db)
    await db.commit()
    return count


