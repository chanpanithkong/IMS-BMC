"""PLN: plans, reviewed versions, quotes and comparison (FR-025 to FR-032)."""
from datetime import date, timedelta
from decimal import Decimal
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.customers import DOCUMENT_KINDS
from app.api.v1.org import Body, Reason
from app.api.v1.products import current_price
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, not_found, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver, selling_branch
from app.models.applications import Application
from app.models.contracts import CalendarDay
from app.models.customers import Customer
from app.models.plans import Plan, PlanVersion, Quote
from app.models.products import Asset, Product
from app.schemas.common import ok
from app.services.applications import PENDING, reopen
from app.services.clock import aware, now, today
from app.services.common import apply_sort, get_system_settings, paginate
from app.services.digest import digest
from app.services.documents import quote_pdf
from app.services.holds import option, release_for_quote, reserve
from app.services.money import check_currency, exact, round_money, text
from app.services.schedule import METHODS, build
from app.services.store import audit, branch_number, locked

router = APIRouter(tags=["Plans"])


class PlanIn(Body):
    code: str = Field(..., pattern=r"^[A-Z0-9][A-Z0-9-]{1,24}$")
    name_en: str = Field(..., min_length=2, max_length=120)
    name_km: Optional[str] = Field(None, max_length=120)
    currency: str


class VersionIn(Body):
    plan_id: uuid.UUID
    method: str = Field(..., pattern="^(ZERO|FLAT|REDUCING)$")
    rate: Decimal = Field(Decimal("0"), ge=0, lt=1, max_digits=18, decimal_places=10)  # 0.06 = 6 percent
    rate_unit: str = Field(..., pattern="^(NONE|TOTAL_TERM|PER_PERIOD)$")
    frequency: str = Field("MONTHLY", pattern="^(MONTHLY|WEEKLY)$")
    tenors: List[int] = Field(..., min_length=1, max_length=20)
    min_deposit_pct: Decimal = Field(Decimal("0"), ge=0, lt=100, decimal_places=4)
    requires_guarantor: bool = False
    required_documents: List[str] = Field(default_factory=list)
    allocation_order: str = Field("PRINCIPAL_FIRST", pattern="^(PRINCIPAL_FIRST|CHARGE_FIRST)$")
    holiday_policy: str = Field("NEXT_BUSINESS_DAY", pattern="^(NONE|NEXT_BUSINESS_DAY)$")
    grace_days: int = Field(0, ge=0, le=60)
    quote_valid_hours: int = Field(72, ge=1, le=720)
    effective_from: date
    effective_to: Optional[date] = None


def _version(v: PlanVersion) -> dict:
    return {"id": str(v.id), "plan_id": str(v.plan_id), "version": v.version, "status": v.status, "method": v.method, "rate": f"{v.rate.normalize():f}", "rate_unit": v.rate_unit,
            "frequency": v.frequency, "tenors": v.tenors, "min_deposit_pct": f"{v.min_deposit_pct.normalize():f}", "requires_guarantor": v.requires_guarantor,
            "required_documents": v.required_documents, "allocation_order": v.allocation_order, "holiday_policy": v.holiday_policy, "grace_days": v.grace_days,
            "quote_valid_hours": v.quote_valid_hours, "effective_from": v.effective_from.isoformat(), "effective_to": v.effective_to.isoformat() if v.effective_to else None,
            "review_note": v.review_note}


def sellable(v: PlanVersion) -> bool:
    return v.status == "ACTIVE" and v.effective_from <= today() and (v.effective_to is None or v.effective_to > today())


@router.get("/plans")
async def list_plans(_: CurrentUser = Depends(require_permission("plans", "view")), db: AsyncSession = Depends(get_db)):
    """API-PLN-01"""
    plans = (await db.execute(select(Plan).options(selectinload(Plan.versions)).order_by(Plan.code))).scalars().all()
    return ok([{"id": str(p.id), "code": p.code, "name_en": p.name_en, "name_km": p.name_km, "currency": p.currency,
                "versions": [{**_version(v), "sellable": sellable(v)} for v in reversed(p.versions)]} for p in plans])


@router.post("/plans", status_code=201)
async def create_plan(body: PlanIn, request: Request, user: CurrentUser = Depends(require_permission("plans", "create")), db: AsyncSession = Depends(get_db)):
    check_currency(body.currency)
    if await db.scalar(select(Plan.id).where(Plan.code == body.code)):
        raise conflict("DUPLICATE_PLAN", "This plan code already exists", "លេខកូដគម្រោងនេះមានរួចហើយ")
    plan = Plan(**body.model_dump(), created_by=user.id)
    db.add(plan)
    await db.flush()
    await audit(db, request, user, "CREATE", plan, new=body.model_dump())
    await db.commit()
    return ok({"id": str(plan.id), "code": plan.code})


@router.post("/plan-versions", status_code=201)
async def draft_version(body: VersionIn, request: Request, user: CurrentUser = Depends(require_permission("plans", "create")), db: AsyncSession = Depends(get_db)):
    """FR-029: the rate says itself whether it counts for the whole term or for one period."""
    plan = await locked(db, Plan, body.plan_id, "Plan")
    if body.rate_unit != METHODS[body.method] or (body.method == "ZERO") != (body.rate == 0):
        raise unprocessable("RATE_UNIT", "Zero-charge has no rate, a flat plan needs a total-term rate, a reducing balance plan needs a rate per period",
                            "ឯកតាអត្រាមិនត្រូវនឹងវិធីគណនា", [{"field": "rate_unit", "expected": METHODS[body.method]}])
    tenors = sorted(set(body.tenors))
    if tenors[0] < 1 or tenors[-1] > 260:
        raise unprocessable("INVALID_TENOR", "Terms are between 1 and 260 periods", "រយៈពេលត្រូវនៅចន្លោះ 1 និង 260")
    if any(k not in DOCUMENT_KINDS for k in body.required_documents):
        raise unprocessable("DOCUMENT_KIND", "Unknown document type", "ប្រភេទឯកសារមិនស្គាល់")
    if body.effective_to and body.effective_to <= body.effective_from:
        raise unprocessable("INVALID_DATES", "The end must be after the start", "ថ្ងៃបញ្ចប់ត្រូវតែក្រោយថ្ងៃចាប់ផ្តើម")
    number = (await db.scalar(select(func.max(PlanVersion.version)).where(PlanVersion.plan_id == plan.id)) or 0) + 1
    version = PlanVersion(**{**body.model_dump(), "tenors": tenors}, version=number, created_by=user.id)
    db.add(version)
    await db.flush()
    await audit(db, request, user, "DRAFT", version, new=_version(version))
    await db.commit()
    return ok(_version(version))


@router.post("/plan-versions/{version_id}/approve")
async def approve_version(version_id: uuid.UUID, body: Reason, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver("plans")), db: AsyncSession = Depends(get_db)):
    """API-PLN-02, FR-025. A plan with a charge also needs the owner's switch, which stays off until the legal review (SRS 5, 24)."""
    version = await db.get(PlanVersion, version_id)
    if version:
        await locked(db, Plan, version.plan_id)
    version = await locked(db, PlanVersion, version_id, "Plan version")
    if version.status != "DRAFT":
        raise conflict("ALREADY_REVIEWED", "Already reviewed", "បានពិនិត្យរួចហើយ")
    await assert_independent(db, user, version.created_by)
    if accept:
        if version.method != "ZERO" and not await option(db, "charge_plans_enabled", False):
            raise conflict("CHARGE_PLANS_DISABLED", "Plans with a charge stay disabled until their legal and finance review is recorded in Settings",
                           "គម្រោងដែលមានការប្រាក់ត្រូវបានបិទ រហូតដល់មានការពិនិត្យផ្នែកច្បាប់ និងហិរញ្ញវត្ថុ")
        for old in (await db.execute(select(PlanVersion).where(PlanVersion.plan_id == version.plan_id, PlanVersion.status == "ACTIVE"))).scalars():
            # The current version stays in use until the new one starts
            if version.effective_from <= today() or old.effective_from >= version.effective_from:
                old.status = "SUPERSEDED"
            elif old.effective_to is None or old.effective_to > version.effective_from:
                old.effective_to = version.effective_from
    version.status, version.reviewed_by, version.reviewed_at, version.review_note = "ACTIVE" if accept else "REJECTED", user.id, now(), body.reason
    await audit(db, request, user, f"PLAN_{version.status}", version, reason=body.reason)
    await db.commit()
    return ok(_version(version))


# ------------------------------------------------------------------------------------------------ quotes
class PriceBasis(Body):
    product_id: uuid.UUID
    currency: str
    deposit: Decimal
    term_count: int = Field(..., ge=1, le=260)
    first_due_date: date


class QuoteIn(PriceBasis):
    plan_version_id: uuid.UUID
    customer_id: Optional[uuid.UUID] = None
    asset_id: Optional[uuid.UUID] = None
    replaces_id: Optional[uuid.UUID] = None


class CompareIn(PriceBasis):
    plan_version_ids: List[uuid.UUID] = Field(..., min_length=1, max_length=3)


async def _calculate(db: AsyncSession, body: PriceBasis, version_id: uuid.UUID, branch_id: uuid.UUID) -> dict:
    version = (await db.execute(select(PlanVersion).options(selectinload(PlanVersion.plan)).where(PlanVersion.id == version_id))).scalar_one_or_none()
    if not version or not sellable(version):
        raise unprocessable("PLAN_NOT_ACTIVE", "This plan is not approved for sale today", "គម្រោងនេះមិនទាន់បានអនុម័តសម្រាប់លក់ទេ")
    if version.plan.currency != check_currency(body.currency):
        raise unprocessable("CURRENCY_MISMATCH", f"This plan is in {version.plan.currency}", "រូបិយប័ណ្ណមិនត្រូវនឹងគម្រោង")
    if body.term_count not in version.tenors:
        raise unprocessable("INVALID_TENOR", f"This plan offers {', '.join(map(str, version.tenors))} installments", "រយៈពេលនេះមិនមាននៅក្នុងគម្រោងទេ", [{"field": "term_count", "allowed": version.tenors}])
    product = await db.get(Product, body.product_id)
    if not product or product.status != "ACTIVE" or (product.branch_ids and str(branch_id) not in product.branch_ids):
        raise unprocessable("PRODUCT_NOT_ACTIVE", "This product is not sold in this branch", "ទំនិញនេះមិនមានលក់នៅសាខានេះទេ")
    price = await current_price(db, product.id, body.currency)
    if not price:
        raise unprocessable("NO_PRICE", f"This product has no approved {body.currency} price", "ទំនិញនេះមិនទាន់មានតម្លៃដែលបានអនុម័ត")
    c, net = body.currency, price.amount - price.discount
    deposit = exact(body.deposit, c, "deposit")
    if deposit > net:
        raise unprocessable("DEPOSIT_TOO_HIGH", "The deposit is higher than the price", "ប្រាក់កក់លើសពីតម្លៃ")
    minimum = round_money(net * version.min_deposit_pct / 100, c)
    if deposit < minimum:
        raise unprocessable("DEPOSIT_TOO_LOW", f"The minimum deposit is {text(minimum, c)} {c}. Missing: {text(minimum - deposit, c)}", f"ប្រាក់កក់អប្បបរមា {text(minimum, c)} {c}។ ខ្វះ {text(minimum - deposit, c)}",
                            [{"field": "deposit", "minimum": text(minimum, c), "shortfall": text(minimum - deposit, c)}])
    if not today() <= body.first_due_date <= today() + timedelta(days=62):
        raise unprocessable("INVALID_ANCHOR", "The first due date must be within the next two months", "ថ្ងៃបង់ដំបូងត្រូវនៅក្នុងរយៈពេលពីរខែខាងមុខ")
    holidays = set((await db.execute(select(CalendarDay.local_date).where(CalendarDay.status == "PUBLISHED"))).scalars())
    rows = build(net - deposit, body.term_count, version.method, version.rate, c, body.first_due_date, version.frequency, holidays, version.holiday_policy)
    charge = sum((r.charge for r in rows), Decimal("0"))
    return {"version": version, "product": product, "price": price, "net": net, "deposit": deposit, "principal": net - deposit, "charge": charge, "total": net + charge,
            "rows": [{"ordinal": r.ordinal, "due_date": r.due_date.isoformat(), "effective_date": r.effective_date.isoformat(), "opening": text(r.opening, c), "principal": text(r.principal, c),
                      "charge": text(r.charge, c), "payment": text(r.payment, c), "closing": text(r.closing, c)} for r in rows]}


def _disclosure(x: dict, c: str) -> dict:
    """FR-030: everything together. Deposit plus all installments is the total."""
    return {"currency": c, "cash_price": text(x["price"].amount, c), "discount": text(x["price"].discount, c), "net_price": text(x["net"], c), "deposit": text(x["deposit"], c),
            "principal": text(x["principal"], c), "charge_total": text(x["charge"], c), "fees": text(Decimal("0"), c), "total_payable": text(x["total"], c), "term_count": len(x["rows"]),
            "installment": x["rows"][0]["payment"], "rows": x["rows"], "method": x["version"].method, "frequency": x["version"].frequency,
            "plan_code": x["version"].plan.code, "plan_name_en": x["version"].plan.name_en, "plan_name_km": x["version"].plan.name_km, "plan_version_id": str(x["version"].id)}


def quote_view(q: Quote) -> dict:
    c = q.currency
    status = "EXPIRED" if q.status == "OPEN" and aware(q.expires_at) <= now() else q.status
    return {"id": str(q.id), "quote_no": q.quote_no, "branch_id": str(q.branch_id), "customer_id": str(q.customer_id) if q.customer_id else None,
            "customer_no": q.customer.customer_no if q.customer else None, "customer_name_en": q.customer.name_en if q.customer else None, "customer_name_km": q.customer.name_km if q.customer else None,
            "product_id": str(q.product_id), "sku": q.product.sku, "product_name_en": q.product.name_en, "product_name_km": q.product.name_km, "asset_id": str(q.asset_id) if q.asset_id else None,
            "serial": q.asset.serial if q.asset else None, "plan_version_id": str(q.plan_version_id), "plan_code": q.plan_version.plan.code, "plan_name_en": q.plan_version.plan.name_en,
            "plan_name_km": q.plan_version.plan.name_km, "method": q.plan_version.method, "frequency": q.plan_version.frequency, "currency": c, "cash_price": text(q.cash_price, c),
            "discount": text(q.discount, c), "net_price": text(q.net_price, c), "deposit": text(q.deposit, c), "principal": text(q.principal, c), "charge_total": text(q.charge_total, c),
            "fees": text(q.fees, c), "total_payable": text(q.total_payable, c), "term_count": q.term_count, "first_due_date": q.first_due_date.isoformat(), "rows": q.rows,
            "installment": q.rows[0]["payment"], "digest": q.digest, "status": status, "expires_at": aware(q.expires_at).isoformat(),
            "confirmed_at": aware(q.confirmed_at).isoformat() if q.confirmed_at else None, "created_at": q.created_at.isoformat()}


QUOTE_JOINS = (selectinload(Quote.customer), selectinload(Quote.product), selectinload(Quote.asset), selectinload(Quote.plan_version).selectinload(PlanVersion.plan))


async def load_quote(db: AsyncSession, scope: Scope, quote_id: uuid.UUID, lock: bool = False) -> Quote:
    if lock:
        await locked(db, Quote, quote_id, "Quote")
    q = (await db.execute(select(Quote).options(*QUOTE_JOINS).where(Quote.id == quote_id).execution_options(populate_existing=True))).scalar_one_or_none()
    scope.check(q.branch_id if q else None, "Quote")
    return q


async def assert_current(db: AsyncSession, q: Quote) -> None:
    """FR-023, FR-031: still open, in time, and at today's approved price and product."""
    price = await current_price(db, q.product_id, q.currency)
    if q.status not in ("OPEN", "USED") or aware(q.expires_at) <= now():
        raise conflict("QUOTE_EXPIRED", "The quote has expired. Make a new one and compare it with the customer", "សម្រង់តម្លៃបានផុតកំណត់។ សូមបង្កើតថ្មី")
    if not price or price.id != q.price_version_id or q.product.status != "ACTIVE":
        raise conflict("QUOTE_OUTDATED", "The price or product changed. The customer must confirm a new quote", "តម្លៃ ឬទំនិញបានផ្លាស់ប្តូរ។ អតិថិជនត្រូវបញ្ជាក់សម្រង់តម្លៃថ្មី")


@router.post("/quotes/price")
async def price_quote(body: QuoteIn, _: CurrentUser = Depends(require_permission("quotes", "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-PLN-03: calculate without saving."""
    return ok(_disclosure(await _calculate(db, body, body.plan_version_id, scope.working_branch()), body.currency))


@router.post("/quotes/compare")
async def compare_quotes(body: CompareIn, _: CurrentUser = Depends(require_permission("quotes", "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-032: "cheapest" is the lowest total, never just the lowest installment."""
    offers = [_disclosure(await _calculate(db, body, v, scope.working_branch()), body.currency) for v in dict.fromkeys(body.plan_version_ids)]
    lowest_total, lowest_row = min(Decimal(o["total_payable"]) for o in offers), min(Decimal(o["installment"]) for o in offers)
    for o in offers:
        o["lowest_total"], o["lowest_installment"] = Decimal(o["total_payable"]) == lowest_total, Decimal(o["installment"]) == lowest_row
    return ok(offers)


@router.get("/quotes")
async def list_quotes(q: Optional[str] = None, status: Optional[str] = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), sort: Optional[str] = None,
                      _: CurrentUser = Depends(require_permission("quotes", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(Quote).options(*QUOTE_JOINS).outerjoin(Customer, Customer.id == Quote.customer_id), Quote.branch_id)
    if status == "EXPIRED":
        stmt = stmt.where(Quote.status == "OPEN", Quote.expires_at <= now())
    elif status == "OPEN":
        stmt = stmt.where(Quote.status == "OPEN", Quote.expires_at > now())
    elif status:
        stmt = stmt.where(Quote.status == status.upper())
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Quote.quote_no.ilike(like), Customer.name_en.ilike(like), Customer.name_km.ilike(like), Customer.customer_no.ilike(like)))
    rows, total, page, page_size = await paginate(db, apply_sort(stmt, Quote, sort, ("quote_no", "created_at", "expires_at")), page, page_size)
    return ok([quote_view(x) for x in rows], page=page, page_size=page_size, total=total)


@router.post("/quotes", status_code=201)
async def create_quote(body: QuoteIn, request: Request, user: CurrentUser = Depends(require_permission("quotes", "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    branch = await selling_branch(db, scope)
    x = await _calculate(db, body, body.plan_version_id, branch.id)
    if body.customer_id:
        customer = await db.get(Customer, body.customer_id)
        scope.check(customer.branch_id if customer else None, "Customer")
    if body.asset_id:
        asset = await db.get(Asset, body.asset_id)
        if not asset or asset.branch_id != branch.id or asset.product_id != body.product_id:
            raise not_found("Unit")
    replaced = None
    if body.replaces_id:
        replaced = await load_quote(db, scope, body.replaces_id, lock=True)
        if replaced.status not in ("OPEN", "USED"):
            raise conflict("QUOTE_NOT_OPEN", "Only an open quote can be replaced", "អាចជំនួសបានតែសម្រង់តម្លៃដែលកំពុងបើក")
        application = (await db.execute(select(Application).where(Application.quote_id == replaced.id).with_for_update())).scalars().first()
        if application and application.status not in PENDING + ("DRAFT", "CHANGES_REQUESTED"):
            raise conflict("APPLICATION_LOCKED", "An agreement was already made from this quote", "កិច្ចសន្យាត្រូវបានបង្កើតពីសម្រង់តម្លៃនេះរួចហើយ")
        replaced.status = "SUPERSEDED"
        await release_for_quote(db, replaced.id, "Replaced by a new quote")
        if application and application.status in PENDING:
            reopen(application, "The quote was replaced")
    c = body.currency
    quote = Quote(quote_no=await branch_number(db, branch.id, "QTE"), branch_id=branch.id, customer_id=body.customer_id, product_id=body.product_id, price_version_id=x["price"].id,
                  plan_version_id=body.plan_version_id, asset_id=body.asset_id, currency=c, cash_price=x["price"].amount, discount=x["price"].discount, net_price=x["net"], deposit=x["deposit"],
                  principal=x["principal"], charge_total=x["charge"], fees=Decimal("0"), total_payable=x["total"], term_count=body.term_count, first_due_date=body.first_due_date, rows=x["rows"],
                  digest="", expires_at=now() + timedelta(hours=x["version"].quote_valid_hours), replaces_id=body.replaces_id, created_by=user.id)
    quote.digest = digest({**_disclosure(x, c), "asset": body.asset_id, "price_version": x["price"].id, "rate": f"{x['version'].rate:f}"})
    db.add(quote)
    await db.flush()
    if quote.asset_id:
        await reserve(db, quote.asset_id, quote.id, user.id)
    await audit(db, request, user, "CREATE", quote, new={"quote_no": quote.quote_no, "total": quote.total_payable})
    await db.commit()
    return ok(quote_view(await load_quote(db, scope, quote.id)))


@router.get("/quotes/{quote_id}")
async def get_quote(quote_id: uuid.UUID, _: CurrentUser = Depends(require_permission("quotes", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return ok(quote_view(await load_quote(db, scope, quote_id)))


@router.post("/quotes/{quote_id}/confirm")
async def confirm_quote(quote_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission("quotes", "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-023: the customer has seen this quote and said yes to it."""
    q = await load_quote(db, scope, quote_id, lock=True)
    await assert_current(db, q)
    if not q.customer_id or not q.asset_id:
        raise unprocessable("QUOTE_INCOMPLETE", "Choose the customer and the unit first", "សូមជ្រើសរើសអតិថិជន និងទំនិញជាមុនសិន")
    q.confirmed_at = q.confirmed_at or now()
    await audit(db, request, user, "CUSTOMER_CONFIRMED", q)
    await db.commit()
    return ok(quote_view(q))


@router.get("/quotes/{quote_id}/pdf")
async def quote_document(quote_id: uuid.UUID, _: CurrentUser = Depends(require_permission("quotes", "export")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    q = await load_quote(db, scope, quote_id)
    pdf = quote_pdf(await get_system_settings(db), quote_view(q))
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{q.quote_no}.pdf"'})
