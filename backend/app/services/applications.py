"""What an approval is bound to, and what ends it (FR-035, FR-039)."""
from decimal import Decimal
import uuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.applications import Application, Guarantor
from app.models.contracts import Contract, Due, Schedule
from app.models.customers import Customer
from app.models.plans import Quote
from app.services.clock import aware, now
from app.services.digest import digest
from app.services.money import ZERO, round_money

PENDING = ("SUBMITTED", "APPROVED")


async def approval_digest(db: AsyncSession, application: Application) -> str:
    """Principal, rate, term, deposit, unit and signatories. The quote digest covers all figures and the plan version."""
    quote = await db.get(Quote, application.quote_id)
    customer = await db.get(Customer, application.customer_id)
    people = (await db.execute(select(Guarantor.person_id, Guarantor.scope, Customer.row_version).join(Customer, Customer.id == Guarantor.person_id)
                               .where(Guarantor.application_id == application.id).order_by(Guarantor.person_id))).all()
    return digest({"quote": quote.digest, "asset": str(quote.asset_id), "customer": [str(customer.id), customer.name_en, customer.name_km, customer.id_number_hash],
                   "guarantors": [[str(p), s, v] for p, s, v in people], "revision": application.revision})


async def invalidate(db: AsyncSession, customer_id: uuid.UUID, reason: str) -> int:
    """Pending work of this customer goes back to sales, also where the person is the guarantor. Agreements are not touched."""
    guaranteed = select(Guarantor.application_id).where(Guarantor.person_id == customer_id)
    rows = (await db.execute(select(Application).where((Application.customer_id == customer_id) | Application.id.in_(guaranteed), Application.status.in_(PENDING))
                             .with_for_update().execution_options(populate_existing=True))).scalars().all()
    for a in rows:
        reopen(a, reason)
    await db.flush()
    return len(rows)


def reopen(a: Application, reason: str) -> None:
    a.status, a.invalid_reason = "CHANGES_REQUESTED", reason
    a.approved_digest = a.approved_at = a.approval_expires_at = None
    a.revision += 1
    a.row_version += 1


async def exposure(db: AsyncSession, customer_id: uuid.UUID, currency: str, without: uuid.UUID | None = None) -> dict[str, Decimal]:
    """Open principal plus approved commitments of the customer in the whole company, one currency at a time."""
    active = await db.scalar(select(func.sum(Due.principal - Due.principal_paid)).join(Schedule, Schedule.id == Due.schedule_id).join(Contract, Contract.id == Due.contract_id)
                             .where(Contract.customer_id == customer_id, Contract.currency == currency, Contract.status == "ACTIVE", Schedule.status == "ACTIVE"))
    waiting = await db.scalar(select(func.sum(Contract.principal)).where(Contract.customer_id == customer_id, Contract.currency == currency, Contract.status.in_(("ISSUED", "SIGNED"))))
    stmt = select(Application.id, Application.approval_expires_at, Quote.principal).join(Quote, Quote.id == Application.quote_id) \
        .where(Application.customer_id == customer_id, Application.status == "APPROVED", Quote.currency == currency)
    approved = sum((p for i, until, p in (await db.execute(stmt)).all() if i != without and until and aware(until) > now()), ZERO)
    return {"open_principal": round_money(Decimal(active or 0), currency), "pending": round_money(Decimal(waiting or 0) + approved, currency)}
