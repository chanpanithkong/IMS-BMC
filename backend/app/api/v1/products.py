"""SKU: catalogue, prices, units and holds (FR-017 to FR-023)."""
from datetime import timedelta
from decimal import Decimal
import re
import unicodedata
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.org import Body, Reason
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver
from app.models.auth import Branch
from app.models.plans import Quote
from app.models.products import Asset, AssetHold, PriceVersion, Product
from app.schemas.common import ok
from app.services.clock import aware, now
from app.services.common import apply_sort, assert_transition, paginate
from app.services.holds import active_hold, end_hold, reserve
from app.services.money import exact, text
from app.services.store import audit, check_version, locked

router = APIRouter(tags=["Products"])
M = "products"
PRODUCT_STATES = {"DRAFT": ["ACTIVE"], "ACTIVE": ["INACTIVE"], "INACTIVE": ["ACTIVE"]}
CONDITIONS = "^(NEW|OPENED|USED|DAMAGED)$"


class ProductIn(Body):
    sku: str = Field(..., pattern=r"^[A-Z0-9][A-Z0-9._-]{1,39}$")
    name_en: str = Field(..., min_length=2, max_length=150)
    name_km: Optional[str] = Field(None, max_length=150)
    category: str = Field(..., min_length=2, max_length=60)
    unit: str = Field("UNIT", max_length=20)
    warranty_months: int = Field(0, ge=0, le=120)
    branch_ids: Optional[List[uuid.UUID]] = None


class ProductEdit(ProductIn):
    row_version: int


class PriceIn(Body):
    product_id: uuid.UUID
    currency: str
    amount: Decimal
    discount: Decimal = Decimal("0")


class AssetIn(Body):
    product_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    serial: str = Field(..., min_length=3, max_length=80)
    condition: str = Field("NEW", pattern=CONDITIONS)
    note: Optional[str] = Field(None, max_length=300)


class AssetState(Reason):
    status: str = Field(..., pattern="^(AVAILABLE|DAMAGED|BLOCKED)$")


class ReserveIn(Body):
    quote_id: uuid.UUID


class ExtendIn(Reason):
    minutes: int = Field(..., ge=10, le=7 * 24 * 60)


def serial_key(serial: str) -> str:
    """FR-018: full-width letters, spaces and dashes do not make another serial."""
    key = re.sub(r"[^0-9A-Z]", "", unicodedata.normalize("NFKC", serial).upper())
    if len(key) < 3:
        raise unprocessable("INVALID_SERIAL", "Enter the serial number", "សូមបញ្ចូលលេខស៊េរី")
    return key


def _price(p: PriceVersion) -> dict:
    c = p.currency
    return {"id": str(p.id), "product_id": str(p.product_id), "currency": c, "version": p.version, "amount": text(p.amount, c), "discount": text(p.discount, c),
            "net": text(p.amount - p.discount, c), "status": p.status, "created_at": p.created_at.isoformat()}


async def current_price(db: AsyncSession, product_id: uuid.UUID, currency: str) -> Optional[PriceVersion]:
    return (await db.execute(select(PriceVersion).where(PriceVersion.product_id == product_id, PriceVersion.currency == currency, PriceVersion.status == "APPROVED"))).scalar_one_or_none()


def _free(scope_stmt):
    """AVAILABLE units, and held ones whose hold ran out but was not swept yet."""
    lapsed = select(AssetHold.asset_id).where(AssetHold.status == "ACTIVE", AssetHold.contract_id.is_(None), AssetHold.expires_at <= now())
    return scope_stmt.where(or_(Asset.status == "AVAILABLE", (Asset.status == "HELD") & Asset.id.in_(lapsed)))


async def _products(db: AsyncSession, scope: Scope, rows: list[Product]) -> list[dict]:
    ids = [p.id for p in rows]
    free = dict((await db.execute(scope.where(_free(select(Asset.product_id, func.count()).where(Asset.product_id.in_(ids))), Asset.branch_id).group_by(Asset.product_id))).all())
    total = dict((await db.execute(scope.where(select(Asset.product_id, func.count()).where(Asset.product_id.in_(ids), Asset.status != "DELIVERED"), Asset.branch_id)
                                   .group_by(Asset.product_id))).all())
    prices: dict = {}
    for p in (await db.execute(select(PriceVersion).where(PriceVersion.product_id.in_(ids), PriceVersion.status == "APPROVED").order_by(PriceVersion.currency))).scalars():
        prices.setdefault(p.product_id, []).append(_price(p))
    return [{"id": str(p.id), "sku": p.sku, "name_en": p.name_en, "name_km": p.name_km, "category": p.category, "unit": p.unit, "warranty_months": p.warranty_months,
             "branch_ids": p.branch_ids, "status": p.status, "row_version": p.row_version, "available": free.get(p.id, 0), "in_stock": total.get(p.id, 0),
             "prices": prices.get(p.id, [])} for p in rows]


@router.get("/products")
async def list_products(q: Optional[str] = None, status: Optional[str] = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), sort: Optional[str] = None,
                        _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-SKU-01"""
    stmt = select(Product)
    if status:
        stmt = stmt.where(Product.status == status.upper())
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Product.sku.ilike(like), Product.name_en.ilike(like), Product.name_km.ilike(like), Product.category.ilike(like)))
    rows, total, page, page_size = await paginate(db, apply_sort(stmt, Product, sort, ("sku", "name_en", "category", "status", "created_at"), "sku"), page, page_size)
    return ok(await _products(db, scope, rows), page=page, page_size=page_size, total=total)


async def _check_branches(db: AsyncSession, ids: Optional[List[uuid.UUID]]) -> Optional[list[str]]:
    if not ids:
        return None
    if await db.scalar(select(func.count()).select_from(Branch).where(Branch.id.in_(ids))) != len(set(ids)):
        raise unprocessable("UNKNOWN_BRANCH", "Unknown branch", "សាខាមិនស្គាល់")
    return [str(i) for i in ids]


@router.post("/products", status_code=201)
async def create_product(body: ProductIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Product.id).where(Product.sku == body.sku)):
        raise conflict("DUPLICATE_SKU", "This SKU already exists", "លេខកូដទំនិញនេះមានរួចហើយ")
    product = Product(**{**body.model_dump(), "branch_ids": await _check_branches(db, body.branch_ids)}, created_by=user.id)
    db.add(product)
    await db.flush()
    await audit(db, request, user, "CREATE", product, new={"sku": product.sku})
    await db.commit()
    return ok((await _products(db, scope, [product]))[0])


@router.patch("/products/{product_id}")
async def update_product(product_id: uuid.UUID, body: ProductEdit, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope),
                         db: AsyncSession = Depends(get_db)):
    product = await locked(db, Product, product_id, "Product")
    check_version(body.row_version, product.row_version)
    if body.sku != product.sku:
        raise conflict("SKU_FIXED", "The SKU cannot change", "លេខកូដទំនិញមិនអាចប្តូរបានទេ")
    for name, value in body.model_dump(exclude={"row_version", "sku", "branch_ids"}).items():
        setattr(product, name, value)
    product.branch_ids = await _check_branches(db, body.branch_ids)
    product.row_version += 1
    await audit(db, request, user, "UPDATE", product)
    await db.commit()
    return ok((await _products(db, scope, [product]))[0])


async def _set_state(product_id, target, request, user, scope, db):
    product = await locked(db, Product, product_id, "Product")
    assert_transition(PRODUCT_STATES, product.status, target, "Product")
    product.status = target
    product.row_version += 1
    await audit(db, request, user, f"STATUS_{target}", product)
    await db.commit()
    return ok((await _products(db, scope, [product]))[0])


@router.post("/products/{product_id}/publish")
async def publish_product(product_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return await _set_state(product_id, "ACTIVE", request, user, scope, db)


@router.post("/products/{product_id}/retire")
async def retire_product(product_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return await _set_state(product_id, "INACTIVE", request, user, scope, db)


# ------------------------------------------------------------------------------------------------ prices
@router.get("/price-versions")
async def list_prices(product_id: Optional[uuid.UUID] = None, status: Optional[str] = None, _: CurrentUser = Depends(require_permission(M, "view")), db: AsyncSession = Depends(get_db)):
    stmt = select(PriceVersion).options(selectinload(PriceVersion.product)).order_by(PriceVersion.created_at.desc()).limit(200)
    if product_id:
        stmt = stmt.where(PriceVersion.product_id == product_id)
    if status:
        stmt = stmt.where(PriceVersion.status == status.upper())
    return ok([{**_price(p), "sku": p.product.sku, "name_en": p.product.name_en, "name_km": p.product.name_km} for p in (await db.execute(stmt)).scalars()])


@router.post("/price-versions", status_code=201)
async def propose_price(body: PriceIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), db: AsyncSession = Depends(get_db)):
    """FR-019: price and discount are separate, and both are approved by somebody else."""
    product = await locked(db, Product, body.product_id, "Product")
    amount, discount = exact(body.amount, body.currency, "amount", positive=True), exact(body.discount, body.currency, "discount")
    if discount >= amount:
        raise unprocessable("INVALID_DISCOUNT", "The discount must be smaller than the price", "ការបញ្ចុះតម្លៃត្រូវតែតិចជាងតម្លៃ")
    version = (await db.scalar(select(func.max(PriceVersion.version)).where(PriceVersion.product_id == product.id, PriceVersion.currency == body.currency)) or 0) + 1
    price = PriceVersion(product_id=product.id, currency=body.currency, version=version, amount=amount, discount=discount, created_by=user.id)
    db.add(price)
    await db.flush()
    await audit(db, request, user, "PROPOSE", price, new=_price(price))
    await db.commit()
    return ok(_price(price))


@router.post("/price-versions/{price_id}/approve")
async def approve_price(price_id: uuid.UUID, request: Request, accept: bool = True, user: CurrentUser = Depends(require_approver(M)), db: AsyncSession = Depends(get_db)):
    """API-SKU-03. Open quotes keep their old figures; they can no longer be used (FR-023)."""
    price = await db.get(PriceVersion, price_id)
    if price:
        await locked(db, Product, price.product_id)
    price = await locked(db, PriceVersion, price_id, "Price")
    if price.status != "PENDING":
        raise conflict("ALREADY_REVIEWED", "Already reviewed", "បានពិនិត្យរួចហើយ")
    await assert_independent(db, user, price.created_by)
    if accept:
        old = await current_price(db, price.product_id, price.currency)
        if old:
            old.status = "SUPERSEDED"
    price.status, price.reviewed_by, price.reviewed_at = "APPROVED" if accept else "REJECTED", user.id, now()
    await audit(db, request, user, price.status, price, new=_price(price))
    await db.commit()
    return ok(_price(price))


# ------------------------------------------------------------------------------------------------ units
def _asset(a: Asset, hold: Optional[AssetHold], codes: dict) -> dict:
    return {"id": str(a.id), "product_id": str(a.product_id), "sku": a.product.sku, "product_name_en": a.product.name_en, "product_name_km": a.product.name_km,
            "branch_id": str(a.branch_id), "branch_code": codes.get(a.branch_id), "serial": a.serial, "condition": a.condition, "status": a.status, "note": a.note,
            "hold": {"id": str(hold.id), "expires_at": aware(hold.expires_at).isoformat() if hold.expires_at else None, "contracted": hold.contract_id is not None} if hold else None}


async def _assets(db: AsyncSession, rows: list[Asset]) -> list[dict]:
    holds = {h.asset_id: h for h in (await db.execute(select(AssetHold).where(AssetHold.asset_id.in_([a.id for a in rows]), AssetHold.status == "ACTIVE"))).scalars()}
    codes = dict((await db.execute(select(Branch.id, Branch.code))).all())
    return [_asset(a, holds.get(a.id), codes) for a in rows]


@router.get("/assets")
async def list_assets(q: Optional[str] = None, status: Optional[str] = None, product_id: Optional[uuid.UUID] = None, free: bool = False, page: int = Query(1, ge=1),
                      page_size: int = Query(25, ge=1, le=100), sort: Optional[str] = None, _: CurrentUser = Depends(require_permission(M, "view")),
                      scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-SKU-02"""
    stmt = scope.where(select(Asset).options(selectinload(Asset.product)), Asset.branch_id)
    if status:
        stmt = stmt.where(Asset.status == status.upper())
    if product_id:
        stmt = stmt.where(Asset.product_id == product_id)
    if free:
        stmt = _free(stmt)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Asset.serial.ilike(like), Asset.product_id.in_(select(Product.id).where(or_(Product.sku.ilike(like), Product.name_en.ilike(like), Product.name_km.ilike(like))))))
    rows, total, page, page_size = await paginate(db, apply_sort(stmt, Asset, sort, ("serial", "status", "created_at")), page, page_size)
    return ok(await _assets(db, rows), page=page, page_size=page_size, total=total)


@router.post("/assets", status_code=201)
async def create_asset(body: AssetIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    branch_id = body.branch_id or scope.working_branch()
    scope.check(branch_id, "Branch")
    await locked(db, Product, body.product_id, "Product")
    key = serial_key(body.serial)
    if await db.scalar(select(Asset.id).where(Asset.serial_norm == key)):
        raise conflict("DUPLICATE_SERIAL", "This serial number is already registered", "លេខស៊េរីនេះបានចុះបញ្ជីរួចហើយ")
    asset = Asset(product_id=body.product_id, branch_id=branch_id, serial=body.serial, serial_norm=key, condition=body.condition, note=body.note,
                  status="DAMAGED" if body.condition == "DAMAGED" else "AVAILABLE", created_by=user.id)
    db.add(asset)
    await db.flush()
    await audit(db, request, user, "CREATE", asset, new={"serial": asset.serial})
    await db.commit()
    asset = (await db.execute(select(Asset).options(selectinload(Asset.product)).where(Asset.id == asset.id))).scalar_one()
    return ok((await _assets(db, [asset]))[0])


@router.post("/assets/{asset_id}/state")
async def set_asset_state(asset_id: uuid.UUID, body: AssetState, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope),
                          db: AsyncSession = Depends(get_db)):
    """FR-020: out of sale and back. A held, contracted or delivered unit is changed by its own process only."""
    asset = await locked(db, Asset, asset_id, "Unit")
    scope.check(asset.branch_id, "Unit")
    if asset.status not in ("AVAILABLE", "DAMAGED", "BLOCKED"):
        raise conflict("ASSET_IN_USE", f"The unit is {asset.status}", "ទំនិញនេះកំពុងប្រើប្រាស់")
    old, asset.status = asset.status, body.status
    asset.row_version += 1
    await audit(db, request, user, f"STATUS_{body.status}", asset, old={"status": old}, reason=body.reason)
    await db.commit()
    return ok({"id": str(asset.id), "status": asset.status})


@router.post("/assets/{asset_id}/reserve")
async def reserve_asset(asset_id: uuid.UUID, body: ReserveIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope),
                        db: AsyncSession = Depends(get_db)):
    """FR-021"""
    quote = await db.get(Quote, body.quote_id)
    scope.check(quote.branch_id if quote else None, "Quote")
    if quote.asset_id != asset_id or quote.status != "OPEN" or aware(quote.expires_at) <= now():
        raise conflict("QUOTE_NOT_CURRENT", "The unit belongs to another quote, or the quote is no longer open", "សម្រង់តម្លៃនេះលែងមានសុពលភាព")
    hold = await reserve(db, asset_id, quote.id, user.id)
    await audit(db, request, user, "RESERVE", hold, new={"quote": quote.quote_no})
    await db.commit()
    return ok({"hold_id": str(hold.id), "expires_at": aware(hold.expires_at).isoformat() if hold.expires_at else None})


async def _load_hold(db, scope, hold_id):
    hold = await db.get(AssetHold, hold_id)
    asset = await locked(db, Asset, hold.asset_id if hold else hold_id, "Hold")
    scope.check(asset.branch_id, "Hold")
    current = await active_hold(db, asset.id)
    if not current or current.id != hold_id:
        raise conflict("HOLD_ENDED", "This hold has already ended", "ការកក់ទុកនេះបានបញ្ចប់រួចហើយ")
    if current.contract_id:
        raise conflict("HOLD_CONTRACTED", "The unit belongs to an agreement. Cancel the agreement instead", "ទំនិញនេះជារបស់កិច្ចសន្យា")
    return asset, current


@router.post("/asset-holds/{hold_id}/release")
async def release_hold(hold_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope),
                       db: AsyncSession = Depends(get_db)):
    """API-SKU-04"""
    asset, hold = await _load_hold(db, scope, hold_id)
    await end_hold(db, asset, hold, "RELEASED", body.reason[:120])
    await audit(db, request, user, "RELEASE", hold, reason=body.reason)
    await db.commit()
    return ok({"id": str(hold.id), "status": hold.status})


@router.post("/asset-holds/{hold_id}/extend")
async def extend_hold(hold_id: uuid.UUID, body: ExtendIn, request: Request, user: CurrentUser = Depends(require_permission("contracts", "create")), scope: Scope = Depends(get_scope),
                      db: AsyncSession = Depends(get_db)):
    """FR-022: longer than 30 minutes only by a decision of the branch manager."""
    _, hold = await _load_hold(db, scope, hold_id)
    hold.expires_at, hold.extended_by = now() + timedelta(minutes=body.minutes), user.id
    await audit(db, request, user, "EXTEND", hold, new={"minutes": body.minutes}, reason=body.reason)
    await db.commit()
    return ok({"id": str(hold.id), "expires_at": hold.expires_at.isoformat()})
