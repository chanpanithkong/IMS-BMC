from decimal import Decimal
from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.scope import Scope, get_scope
from app.models.applications import Application
from app.models.auth import AuditLog, User
from app.models.contracts import Arrear, Contract
from app.models.payments import GatewayEvent, Payment
from app.models.products import Asset
from app.schemas.common import ok
from app.services.clock import today
from app.services.common import get_system_settings
from app.services.money import text
from app.services.periods import Period, period_report

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary")
async def dashboard_summary(period: Period = "30d", user: CurrentUser = Depends(require_permission("dashboard", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """Figures of the person's own modules and branches. Dollars and riel are separate cards, never one sum."""
    kpis: list[dict] = []

    async def number(key: str, label: str, stmt, column, href: str) -> None:
        kpis.append({"key": key, "label": label, "value": int(await db.scalar(scope.where(stmt, column)) or 0), "format": "number", "href": href})

    if user.has_permission("users", "view"):
        kpis.append({"key": "users", "label": "Active users", "value": int(await db.scalar(select(func.count()).select_from(User).where(User.is_active)) or 0), "format": "number", "href": "/users"})
    if user.has_permission("applications", "view"):
        await number("applications", "Applications to review", select(func.count()).select_from(Application).where(Application.status == "SUBMITTED"), Application.branch_id, "/app/list?status=SUBMITTED")
    if user.has_permission("contracts", "view"):
        await number("active", "Active agreements", select(func.count()).select_from(Contract).where(Contract.status == "ACTIVE"), Contract.branch_id, "/ctr/list?status=ACTIVE")
    if user.has_permission("deliveries", "view"):
        await number("deliver", "Signed, not delivered", select(func.count()).select_from(Contract).where(Contract.status == "SIGNED"), Contract.branch_id, "/ctr/list?status=SIGNED")
    if user.has_permission("products", "view"):
        await number("units", "Units available", select(func.count()).select_from(Asset).where(Asset.status == "AVAILABLE"), Asset.branch_id, "/sku/list?tab=units")
    if user.has_permission("arrears", "view"):
        for currency, late, overdue, principal in (await db.execute(scope.where(select(Arrear.currency, func.count(case((Arrear.days_past_due > 0, 1))), func.sum(Arrear.overdue_amount), func.sum(Arrear.principal_outstanding)),
                                                                                Arrear.branch_id).group_by(Arrear.currency).order_by(Arrear.currency.desc()))).all():
            kpis.append({"key": f"principal_{currency}", "label": f"Principal outstanding ({currency})", "value": text(Decimal(principal), currency), "format": "money", "currency": currency, "href": "/ops/list"})
            kpis.append({"key": f"overdue_{currency}", "label": f"Overdue ({currency})", "value": text(Decimal(overdue), currency), "format": "money", "currency": currency, "count": late, "href": "/arr/list"})
    if user.has_permission("payments", "process"):
        await number("review", "Transfers to review", select(func.count()).select_from(GatewayEvent).where(GatewayEvent.status == "REVIEW"), GatewayEvent.branch_id, "/pay/review")

    performance = None
    if user.has_permission("payments", "view"):
        performance = await period_report(db, period=period, timezone_name=(await get_system_settings(db)).timezone, stamp=Payment.created_at, where=[scope.where(select(Payment.id).where(Payment.status == "POSTED"), Payment.branch_id).whereclause],
                                          measures={"usd": func.sum(case((Payment.currency == "USD", Payment.amount), else_=0)), "khr": func.sum(case((Payment.currency == "KHR", Payment.amount), else_=0))})
    recent = (await db.execute(select(AuditLog).where(AuditLog.user_id == user.id).order_by(AuditLog.created_at.desc()).limit(8))).scalars().all()
    return ok({"kpis": kpis, "performance": performance, "as_of": today().isoformat(),
               "recent_activity": [{"action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id, "created_at": a.created_at.isoformat()} for a in recent]})
