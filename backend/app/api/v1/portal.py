"""WEB: Customer portal activation, dashboard, schedule, self-service KHQR, statements, Telegram, preferences, support (FR-113 to FR-120)."""
from datetime import timedelta
from decimal import Decimal
import hashlib
import hmac
import secrets
from typing import Optional
import urllib.parse
import uuid
from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.org import Body, Reason
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import CurrentUser, get_current_user, require_permission
from app.core.exceptions import AppException, conflict, forbidden, not_found, unprocessable
from app.core.rbac import DEFAULT_RBAC_MATRIX, parse_flags
from app.core.scope import Scope, get_scope
from app.core.security import create_access_token, create_refresh_token, hash_password, validate_password_strength
from app.models.auth import RefreshToken, Role, User
from app.models.contracts import Contract, Due, Schedule
from app.models.customers import Customer
from app.models.org import ReceivingAccount
from app.models.payments import Credit, Intent, Payment, Receipt
from app.models.portal import (
    PortalDownloadToken, PortalEnrollment, PortalLink, SupportRequest, TelegramBotLink,
)
from app.models.settlement import ClearanceCertificate
from app.schemas.common import ok
from app.services.clock import aware, now, today
from app.services.common import get_system_settings
from app.services.documents import clearance_pdf, contract_pdf, receipt_pdf
from app.services.khqr import qr_payload as build_khqr_payload
from app.services.money import ZERO, exact, round_money, text
from app.services.payments import active_dues, payable
from app.services.store import audit, branch_number, locked

router = APIRouter(tags=["Customer Portal & Telegram"])
M = "portal"


def _sha256(val: str) -> str:
    return hashlib.sha256(val.encode("utf-8")).hexdigest()


def _verify_telegram_init_data(init_data: str, bot_token: str) -> dict[str, str]:
    """FR-118: Official Telegram WebApp HMAC-SHA256 validation. Rejects any modified launch parameters."""
    if not bot_token:
        raise AppException(503, "TELEGRAM_NOT_CONFIGURED", "Telegram bot token is not configured on this server")
    parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise AppException(401, "ERR_INVALID_TELEGRAM_SIGNATURE", "Missing Telegram signature hash")
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash, received_hash):
        raise AppException(401, "ERR_INVALID_TELEGRAM_SIGNATURE", "Modified or invalid Telegram Mini App launch data")
    return parsed


async def _require_portal_link(db: AsyncSession, user: CurrentUser) -> PortalLink:
    link = (await db.execute(select(PortalLink).where(PortalLink.user_id == user.id, PortalLink.status == "ACTIVE"))).scalar_one_or_none()
    if not link:
        raise forbidden("This endpoint requires an activated customer portal account")
    return link


# ================================================================================================
# STAFF MANAGEMENT OF PORTAL ENROLLMENTS & SUPPORT REQUESTS
# ================================================================================================

class ChallengeIn(Body):
    customer_id: uuid.UUID
    phone: str = Field(..., min_length=6, max_length=30)
    expires_hours: int = Field(24, ge=1, le=168)


class ActivateIn(Body):
    phone: str = Field(..., min_length=6, max_length=30)
    challenge_code: str = Field(..., min_length=6, max_length=40)
    password: str = Field(..., min_length=8, max_length=120)
    language: str = Field("en", pattern="^(en|km)$")


class PortalPayIn(Body):
    amount: Optional[Decimal] = None
    advance: bool = False


class DownloadIn(Body):
    doc_type: str = Field(..., pattern="^(CONTRACT|RECEIPT|CLEARANCE)$")
    doc_id: uuid.UUID


class TelegramVerifyIn(Body):
    init_data: str = Field(..., min_length=10, max_length=4000)
    chat_ref: Optional[str] = Field(None, max_length=80)


class PreferencesIn(Body):
    language: Optional[str] = Field(None, pattern="^(en|km)$")
    allow_reminders: Optional[bool] = None
    allow_telegram: Optional[bool] = None


class SupportIn(Body):
    contract_id: Optional[uuid.UUID] = None
    request_type: str = Field(..., pattern="^(PAYMENT_INQUIRY|CORRECTION|PAYOFF_REQUEST|OTHER)$")
    message: str = Field(..., min_length=5, max_length=1000)


@router.get("/portal-links")
async def list_portal_links(_: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(PortalLink, Customer).join(Customer, Customer.id == PortalLink.customer_id)
                       .order_by(PortalLink.linked_at.desc()).limit(200), PortalLink.branch_id)
    out = []
    for pl, k in (await db.execute(stmt)).all():
        bot = (await db.execute(select(TelegramBotLink).where(TelegramBotLink.portal_link_id == pl.id, TelegramBotLink.status == "ACTIVE"))).scalar_one_or_none()
        out.append({"id": str(pl.id), "user_id": str(pl.user_id), "customer_id": str(k.id), "customer_code": k.customer_no,
                    "customer_name_en": k.name_en, "customer_name_km": k.name_km, "language": pl.language,
                    "allow_reminders": pl.allow_reminders, "allow_telegram": pl.allow_telegram,
                    "telegram_linked": bot is not None, "status": pl.status, "linked_at": pl.linked_at.isoformat()})
    return ok(out)


@router.post("/portal-links/challenge", status_code=201)
async def issue_enrollment_challenge(body: ChallengeIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-113: Staff issues a single-use enrollment challenge ONLY for a verified adult customer."""
    cust = await db.get(Customer, body.customer_id)
    if not cust:
        raise not_found("Customer")
    scope.check(cust.branch_id, "Customer")
    if cust.status != "VERIFIED":
        raise conflict("IDENTITY_NOT_VERIFIED", "Customer identity must be verified before portal enrollment", "អត្តសញ្ញាណអតិថិជនត្រូវតែផ្ទៀងផ្ទាត់ជាមុនសិន")
    raw_code = secrets.token_urlsafe(6).upper()[:8]
    enr = PortalEnrollment(
        customer_id=cust.id, branch_id=cust.branch_id, phone=body.phone.strip(),
        code_hash=_sha256(raw_code), expires_at=now() + timedelta(hours=body.expires_hours), created_by=user.id,
    )
    db.add(enr)
    await db.flush()
    await audit(db, request, user, "ISSUE_PORTAL_CHALLENGE", enr, new={"customer_id": str(cust.id)})
    await db.commit()
    return ok({"enrollment_id": str(enr.id), "customer_id": str(cust.id), "challenge_code": raw_code, "expires_at": enr.expires_at.isoformat()})


@router.get("/requests")
async def staff_list_requests(status: Optional[str] = None, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    stmt = scope.where(select(SupportRequest, Customer).join(Customer, Customer.id == SupportRequest.customer_id)
                       .order_by(SupportRequest.created_at.desc()).limit(200), SupportRequest.branch_id)
    if status:
        stmt = stmt.where(SupportRequest.status == status.upper())
    return ok([{"id": str(r.id), "ticket_no": r.ticket_no, "customer_id": str(k.id), "customer_name_en": k.name_en,
                "customer_name_km": k.name_km, "contract_id": str(r.contract_id) if r.contract_id else None,
                "request_type": r.request_type, "message": r.message, "status": r.status,
                "resolution_note": r.resolution_note, "created_at": r.created_at.isoformat()} for r, k in (await db.execute(stmt)).all()])


@router.post("/requests/{request_id}/resolve")
async def resolve_support_request(request_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    sr = await locked(db, SupportRequest, request_id, "Support request")
    scope.check(sr.branch_id, "Support request")
    sr.status, sr.resolution_note, sr.resolved_by, sr.resolved_at = "RESOLVED", body.reason, user.id, now()
    await audit(db, request, user, "RESOLVE_SUPPORT", sr, new={"status": "RESOLVED"}, reason=body.reason)
    await db.commit()
    return ok({"id": str(sr.id), "ticket_no": sr.ticket_no, "status": sr.status})


# ================================================================================================
# CUSTOMER SELF-SERVICE PORTAL (FR-113 to FR-120)
# ================================================================================================

@router.post("/portal/activate", status_code=201)
async def activate_portal_account(body: ActivateIn, request: Request, db: AsyncSession = Depends(get_db)):
    """FR-113: Links a verified adult to a customer record through a single-use enrollment challenge."""
    pwd_err = validate_password_strength(body.password)
    if pwd_err:
        raise unprocessable("WEAK_PASSWORD", pwd_err)
    enr = (await db.execute(select(PortalEnrollment).where(
        PortalEnrollment.phone == body.phone.strip(),
        PortalEnrollment.code_hash == _sha256(body.challenge_code.strip().upper()),
        PortalEnrollment.used_at.is_(None),
    ).with_for_update())).scalar_one_or_none()
    if not enr or aware(enr.expires_at) <= now():
        raise AppException(401, "INVALID_ENROLLMENT_CHALLENGE", "Invalid or expired enrollment challenge. A contract number alone cannot activate an account")
    cust = await db.get(Customer, enr.customer_id)
    if not cust or cust.status != "VERIFIED":
        raise conflict("IDENTITY_NOT_VERIFIED", "Customer identity is not verified")
    existing_link = (await db.execute(select(PortalLink).where(PortalLink.customer_id == cust.id))).scalar_one_or_none()
    if existing_link:
        raise conflict("ALREADY_ACTIVATED", "Customer portal is already activated")
    role = (await db.execute(select(Role).where(Role.code == "CUSTOMER"))).scalar_one_or_none()
    if not role:
        role = Role(code="CUSTOMER", name_en="Customer", name_km="អតិថិជន", description="Customer portal")
        db.add(role)
        await db.flush()
    username = f"cust_{cust.customer_no.lower().replace('-', '_')}"
    user = User(
        username=username, email=f"{username}@portal.local", full_name_en=cust.name_en, full_name_km=cust.name_km,
        phone=body.phone.strip(), password_hash=hash_password(body.password), role_id=role.id,
        branch_id=cust.branch_id, is_active=True,
    )
    db.add(user)
    await db.flush()
    link = PortalLink(
        user_id=user.id, customer_id=cust.id, branch_id=cust.branch_id,
        language=body.language, allow_reminders=True, allow_telegram=True, status="ACTIVE", linked_at=now(),
    )
    enr.used_at = now()
    db.add(link)
    await db.flush()
    perms = {m: parse_flags(f) for m, f in DEFAULT_RBAC_MATRIX.get("CUSTOMER", {}).items()}
    refresh, jti, exp = create_refresh_token(str(user.id))
    access = create_access_token(str(user.id), "CUSTOMER", perms, str(cust.branch_id), session_id=jti)
    db.add(RefreshToken(user_id=user.id, jti=jti, family_id=jti, expires_at=exp))
    await db.commit()
    return ok({"user_id": str(user.id), "username": username, "customer_id": str(cust.id), "portal_link_id": str(link.id),
               "access_token": access, "refresh_token": refresh, "language": link.language})


@router.get("/portal/dashboard")
async def portal_dashboard(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """FR-114: Displays next payment, outstanding principal, contractual balance, and unapplied credit separately."""
    link = await _require_portal_link(db, user)
    cust = await db.get(Customer, link.customer_id)
    contracts = (await db.execute(select(Contract).where(Contract.customer_id == link.customer_id).order_by(Contract.created_at.desc()))).scalars().all()
    items = []
    for c in contracts:
        dues = await active_dues(db, c.id)
        pay_now = payable(dues, advance=False)
        next_due = pay_now[0] if pay_now else None
        next_payment = sum((d.open_amount for d in pay_now), ZERO)
        outstanding_principal = sum((d.open_principal for d in dues), ZERO)
        contractual_balance = sum((d.open_amount for d in dues), ZERO)
        unapplied_credit = round_money(Decimal(await db.scalar(select(func.coalesce(func.sum(Credit.remaining), 0)).where(
            Credit.contract_id == c.id, Credit.remaining > 0))), c.currency)
        items.append({
            "contract_id": str(c.id), "contract_no": c.contract_no, "status": c.status, "currency": c.currency,
            "next_payment_due": text(next_payment, c.currency),
            "next_due_date": next_due.effective_date.isoformat() if next_due else None,
            "outstanding_principal": text(outstanding_principal, c.currency),
            "contractual_balance": text(contractual_balance, c.currency),
            "unapplied_credit": text(unapplied_credit, c.currency),
            "is_payoff_quote": False,  # FR-114: amount due today is explicitly distinct from a full settlement quote
        })
    return ok({"customer_id": str(cust.id), "customer_name_en": cust.name_en, "customer_name_km": cust.name_km,
               "language": link.language, "contracts": items})


@router.get("/portal/contracts/{contract_id}/schedule")
async def portal_schedule(contract_id: uuid.UUID, user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """FR-115: Shows original due, effective date, paid amount, status, and remaining amount per installment."""
    link = await _require_portal_link(db, user)
    c = await db.get(Contract, contract_id)
    if not c or c.customer_id != link.customer_id:
        raise not_found("Contract")
    dues = await active_dues(db, c.id)
    day = today()
    rows = []
    for d in dues:
        st = "PAID" if d.status == "PAID" else "OVERDUE" if d.effective_date < day else "PARTIAL" if d.status == "PARTIAL" else "OPEN"
        rows.append({
            "ordinal": d.ordinal, "due_date": d.due_date.isoformat(), "effective_date": d.effective_date.isoformat(),
            "principal": text(d.principal, c.currency), "charge": text(d.charge, c.currency),
            "amount": text(d.principal + d.charge, c.currency),
            "paid": text(d.principal_paid + d.charge_paid, c.currency),
            "remaining": text(d.open_amount, c.currency), "status": st,
        })
    return ok({"contract_id": str(c.id), "contract_no": c.contract_no, "currency": c.currency, "rows": rows})


@router.post("/portal/contracts/{contract_id}/pay", status_code=201)
async def portal_self_service_pay(contract_id: uuid.UUID, body: PortalPayIn, request: Request, user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """FR-116: Opens a server-calculated KHQR intent strictly scoped to the authenticated customer's own contract."""
    link = await _require_portal_link(db, user)
    c = await db.get(Contract, contract_id)
    if not c or c.customer_id != link.customer_id:
        raise forbidden("You may only open a payment intent for your own agreement")
    if c.status != "ACTIVE":
        raise conflict("CONTRACT_NOT_ACTIVE", "Only active agreements accept self-service installment payments")
    dues = await active_dues(db, c.id)
    pay_rows = payable(dues, advance=body.advance)
    max_payable = sum((d.open_amount for d in pay_rows), ZERO)
    if max_payable <= 0:
        raise conflict("NOTHING_DUE", "No open balance is payable right now")
    amount = exact(body.amount, c.currency, positive=True) if body.amount is not None else max_payable
    if amount > sum((d.open_amount for d in dues), ZERO):
        raise unprocessable("EXCEEDS_BALANCE", "Payment amount exceeds total remaining balance")
    acct = (await db.execute(select(ReceivingAccount).where(
        ReceivingAccount.branch_id == c.branch_id, ReceivingAccount.currency == c.currency, ReceivingAccount.status == "APPROVED"
    ).order_by(ReceivingAccount.version.desc()).limit(1))).scalar_one_or_none()
    if not acct:
        raise conflict("NO_RECEIVING_ACCOUNT", "Electronic collection is not configured for this branch and currency")
    # Reuse or supersede existing active intent
    existing = (await db.execute(select(Intent).where(Intent.contract_id == c.id, Intent.status.in_(("ACTIVE", "UNKNOWN"))))).scalar_one_or_none()
    if existing:
        existing.status = "EXPIRED"
        await db.flush()
    ref = await branch_number(db, c.branch_id, "KHQ")
    qr_str = build_khqr_payload(acct, amount, ref)
    intent = Intent(
        reference=ref, contract_id=c.id, branch_id=c.branch_id, receiving_account_id=acct.id,
        purpose="INSTALLMENT", currency=c.currency, amount=amount, advance=body.advance,
        qr_payload=qr_str, status="ACTIVE", expires_at=now() + timedelta(minutes=get_settings().KHQR_INTENT_MINUTES),
        created_by=user.id,
    )
    db.add(intent)
    await db.flush()
    await audit(db, request, user, "PORTAL_KHQR_INTENT", intent, new={"contract_no": c.contract_no, "amount": text(amount, c.currency)})
    await db.commit()
    return ok({"intent_id": str(intent.id), "reference": intent.reference, "currency": c.currency,
               "amount": text(amount, c.currency), "qr_payload": intent.qr_payload, "expires_at": intent.expires_at.isoformat()})


@router.post("/portal/downloads", status_code=201)
async def issue_portal_download(body: DownloadIn, user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """FR-117: Issues a short-lived download token bound to this customer session."""
    link = await _require_portal_link(db, user)
    if body.doc_type == "CONTRACT":
        c = await db.get(Contract, body.doc_id)
        if not c or c.customer_id != link.customer_id:
            raise not_found("Contract")
    elif body.doc_type == "RECEIPT":
        r = await db.get(Receipt, body.doc_id)
        p = await db.get(Payment, r.payment_id) if r else None
        c = await db.get(Contract, p.contract_id) if p else None
        if not c or c.customer_id != link.customer_id:
            raise not_found("Receipt")
    elif body.doc_type == "CLEARANCE":
        cert = await db.get(ClearanceCertificate, body.doc_id)
        c = await db.get(Contract, cert.contract_id) if cert else None
        if not c or c.customer_id != link.customer_id:
            raise not_found("Clearance certificate")
    raw_token = secrets.token_urlsafe(32)
    tok = PortalDownloadToken(
        token_hash=_sha256(raw_token), customer_id=link.customer_id, user_id=user.id,
        doc_type=body.doc_type, doc_id=body.doc_id, expires_at=now() + timedelta(minutes=10), created_by=user.id,
    )
    db.add(tok)
    await db.commit()
    return ok({"token": raw_token, "expires_at": tok.expires_at.isoformat(), "download_url": f"/api/v1/portal/downloads/{raw_token}"})


@router.get("/portal/downloads/{token}")
async def fetch_portal_download(token: str, locale: str = "en", user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """FR-117: Download fails in any different household's session or after expiry."""
    link = await _require_portal_link(db, user)
    tok = (await db.execute(select(PortalDownloadToken).where(PortalDownloadToken.token_hash == _sha256(token)))).scalar_one_or_none()
    if not tok or tok.user_id != user.id or tok.customer_id != link.customer_id:
        raise forbidden("This download link is not valid for your session")
    if aware(tok.expires_at) <= now():
        raise AppException(410, "DOWNLOAD_EXPIRED", "This download link has expired")
    settings = await get_system_settings(db)
    tok.download_count += 1
    if tok.doc_type == "CONTRACT":
        c = await db.get(Contract, tok.doc_id)
        pdf = contract_pdf(c.terms, c.digest, [], True)
        filename = f"{c.contract_no}.pdf"
    elif tok.doc_type == "RECEIPT":
        r = await db.get(Receipt, tok.doc_id)
        p = await db.get(Payment, r.payment_id)
        c = await db.get(Contract, p.contract_id)
        pdf = receipt_pdf(settings, c.terms["branch"], r.receipt_no, r.snapshot, True, p.status == "REVERSED")
        filename = f"{r.receipt_no}.pdf"
    else:
        cert = await db.get(ClearanceCertificate, tok.doc_id)
        pdf = clearance_pdf(settings, cert.certificate_no, cert.snapshot, locale=locale if locale in ("en", "km", "zh") else "en")
        filename = f"{cert.certificate_no}.pdf"
    await db.commit()
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{filename}"'})


@router.post("/portal/telegram/verify")
async def verify_telegram_binding(body: TelegramVerifyIn, request: Request, user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """FR-118: Validates Telegram Mini App initData server-side and binds to verified PortalLink."""
    link = await _require_portal_link(db, user)
    bot_token = get_settings().TELEGRAM_BOT_TOKEN
    parsed = _verify_telegram_init_data(body.init_data, bot_token)
    tg_user_id = parsed.get("user_id") or parsed.get("user", "unknown")[:64]
    chat_ref = body.chat_ref or tg_user_id
    existing = (await db.execute(select(TelegramBotLink).where(TelegramBotLink.portal_link_id == link.id, TelegramBotLink.status == "ACTIVE"))).scalar_one_or_none()
    if existing:
        existing.telegram_user_id, existing.chat_ref = tg_user_id, chat_ref
        bot = existing
    else:
        bot = TelegramBotLink(
            portal_link_id=link.id, user_id=user.id, customer_id=link.customer_id,
            telegram_user_id=tg_user_id, chat_ref=chat_ref, status="ACTIVE", linked_at=now(), created_by=user.id,
        )
        db.add(bot)
    await db.flush()
    await audit(db, request, user, "BIND_TELEGRAM", bot, new={"telegram_user_id": tg_user_id})
    await db.commit()
    return ok({"bot_link_id": str(bot.id), "telegram_user_id": bot.telegram_user_id, "status": bot.status})


@router.post("/portal/telegram/unlink")
async def unlink_telegram(request: Request, user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """FR-119: Unlinks Telegram immediately; queued jobs check this before execution."""
    link = await _require_portal_link(db, user)
    bots = (await db.execute(select(TelegramBotLink).where(TelegramBotLink.portal_link_id == link.id, TelegramBotLink.status == "ACTIVE"))).scalars().all()
    for b in bots:
        b.status, b.unlinked_at = "UNLINKED", now()
    link.allow_telegram = False
    await db.commit()
    return ok({"unlinked": len(bots), "allow_telegram": False})


@router.get("/portal/preferences")
async def get_preferences(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    link = await _require_portal_link(db, user)
    bot = (await db.execute(select(TelegramBotLink).where(TelegramBotLink.portal_link_id == link.id, TelegramBotLink.status == "ACTIVE"))).scalar_one_or_none()
    return ok({"language": link.language, "allow_reminders": link.allow_reminders, "allow_telegram": link.allow_telegram, "telegram_linked": bot is not None})


@router.patch("/portal/preferences")
async def update_preferences(body: PreferencesIn, user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    link = await _require_portal_link(db, user)
    if body.language is not None:
        link.language = body.language
    if body.allow_reminders is not None:
        link.allow_reminders = body.allow_reminders
    if body.allow_telegram is not None:
        link.allow_telegram = body.allow_telegram
    await db.commit()
    return ok({"language": link.language, "allow_reminders": link.allow_reminders, "allow_telegram": link.allow_telegram})


@router.get("/portal/requests")
async def list_my_requests(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    link = await _require_portal_link(db, user)
    rows = (await db.execute(select(SupportRequest).where(SupportRequest.customer_id == link.customer_id).order_by(SupportRequest.created_at.desc()))).scalars().all()
    return ok([{"id": str(r.id), "ticket_no": r.ticket_no, "request_type": r.request_type, "message": r.message,
                "status": r.status, "resolution_note": r.resolution_note, "created_at": r.created_at.isoformat()} for r in rows])


@router.post("/portal/requests", status_code=201)
async def create_my_request(body: SupportIn, request: Request, user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """FR-120: Trackable support ticket; customer never directly edits the posted ledger."""
    link = await _require_portal_link(db, user)
    if body.contract_id:
        c = await db.get(Contract, body.contract_id)
        if not c or c.customer_id != link.customer_id:
            raise forbidden("Contract does not belong to your account")
    sr = SupportRequest(
        ticket_no=await branch_number(db, link.branch_id, "SUP"), customer_id=link.customer_id,
        contract_id=body.contract_id, branch_id=link.branch_id, request_type=body.request_type,
        message=body.message, status="OPEN", created_by=user.id,
    )
    db.add(sr)
    await db.flush()
    await audit(db, request, user, "CREATE_SUPPORT_REQUEST", sr, new={"ticket_no": sr.ticket_no, "type": sr.request_type})
    await db.commit()
    return ok({"id": str(sr.id), "ticket_no": sr.ticket_no, "status": sr.status})
