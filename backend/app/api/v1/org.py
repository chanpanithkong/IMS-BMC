"""ORG: branches, merchant accounts, cash desks, staff grants, approval limits (FR-002 to FR-008)."""
from datetime import date
from decimal import Decimal
import secrets
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, not_found, unprocessable
from app.core.rbac import ROLE_DEFINITIONS
from app.core.scope import Scope, assert_independent, get_scope, granted_branches, require_approver
from app.models.applications import Application
from app.models.auth import Branch, Role, User
from app.models.finance import Shift
from app.models.org import ApprovalLimit, BranchGrant, ReceivingAccount, Terminal, TerminalPairing
from app.schemas.common import ok
from app.services.accounts import end_sessions
from app.services.clock import now, today
from app.services.common import get_system_settings
from app.services.identity import device_hash
from app.services.money import check_currency, exact, text
from app.services.store import audit, check_version, locked

router = APIRouter(tags=["Organisation"])
M = "org"


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)  # SRS 17: unknown fields are refused


class Reason(Body):
    reason: str = Field(..., min_length=3, max_length=500)


class BranchIn(Body):
    code: str = Field(..., pattern=r"^[A-Z0-9]{2,8}$")
    name_en: str = Field(..., min_length=2, max_length=120)
    name_km: str = Field(..., min_length=2, max_length=120)
    address: str = Field(..., min_length=3, max_length=300)
    address_km: Optional[str] = Field(None, max_length=300)
    phone: str = Field(..., pattern=r"^(\+855|0)[1-9][0-9]{7,8}$")
    opening_hours: Optional[str] = Field(None, max_length=120)


class BranchEdit(BranchIn):
    code: Optional[str] = None
    row_version: int


def _branch(b: Branch) -> dict:
    return {"id": str(b.id), "code": b.code, "name_en": b.name_en, "name_km": b.name_km, "address": b.address, "address_km": b.address_km, "phone": b.phone,
            "opening_hours": b.opening_hours, "timezone": b.timezone, "status": "SUSPENDED" if b.sales_suspended else "ACTIVE", "suspension_reason": b.suspension_reason,
            "row_version": b.row_version}


@router.get("/branches")
async def list_branches(_: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-ORG-01"""
    rows = (await db.execute(scope.where(select(Branch).order_by(Branch.code), Branch.id))).scalars().all()
    return ok([_branch(b) for b in rows])


@router.post("/branches", status_code=201)
async def create_branch(body: BranchIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Branch.id).where(Branch.code == body.code)):
        raise conflict("DUPLICATE_BRANCH_CODE", "This branch code is already used", "លេខកូដសាខានេះត្រូវបានប្រើរួចហើយ")
    branch = Branch(**body.model_dump(), created_by=user.id)
    db.add(branch)
    await db.flush()
    await audit(db, request, user, "CREATE", branch, new=body.model_dump())
    await db.commit()
    return ok(_branch(branch))


@router.patch("/branches/{branch_id}")
async def update_branch(branch_id: uuid.UUID, body: BranchEdit, request: Request, user: CurrentUser = Depends(require_permission(M, "update")),
                        scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    scope.check(branch_id, "Branch")
    branch = await locked(db, Branch, branch_id, "Branch")
    check_version(body.row_version, branch.row_version)
    old = _branch(branch)
    for name, value in body.model_dump(exclude={"code", "row_version"}).items():  # the code is part of issued numbers
        setattr(branch, name, value)
    branch.row_version += 1
    await audit(db, request, user, "UPDATE", branch, old=old, new=_branch(branch))
    await db.commit()
    return ok(_branch(branch))


async def _suspend(branch_id, on, reason, request, user, scope, db):
    scope.check(branch_id, "Branch")
    branch = await locked(db, Branch, branch_id, "Branch")
    branch.sales_suspended, branch.suspension_reason = on, reason if on else None
    branch.row_version += 1
    await audit(db, request, user, "SUSPEND" if on else "ACTIVATE", branch, reason=reason)
    await db.commit()
    return ok(_branch(branch))


@router.post("/branches/{branch_id}/suspend")
async def suspend_branch(branch_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "process")),
                         scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-007: no new sales; repayments and statements go on."""
    return await _suspend(branch_id, True, body.reason, request, user, scope, db)


@router.post("/branches/{branch_id}/activate")
async def activate_branch(branch_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "process")),
                          scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return await _suspend(branch_id, False, body.reason, request, user, scope, db)


# ------------------------------------------------------------------------------------------------ merchant accounts
class AccountIn(Body):
    branch_id: uuid.UUID
    currency: str
    bank_name: str = Field(..., min_length=2, max_length=120)
    account_name: str = Field(..., min_length=2, max_length=120)
    account_no: str = Field(..., pattern=r"^[0-9 -]{5,40}$")
    khqr_id: str = Field(..., pattern=r"^[a-z0-9_.]{2,30}@[a-z0-9]{2,20}$")


def _account(a: ReceivingAccount, codes: dict) -> dict:
    return {"id": str(a.id), "branch_id": str(a.branch_id), "branch_code": codes.get(a.branch_id), "currency": a.currency, "version": a.version, "bank_name": a.bank_name,
            "account_name": a.account_name, "account_no": f"****{a.account_no[-4:]}", "khqr_id": a.khqr_id, "status": a.status, "review_note": a.review_note,
            "created_by": str(a.created_by) if a.created_by else None}


async def _codes(db) -> dict:
    return dict((await db.execute(select(Branch.id, Branch.code))).all())


@router.get("/receiving-accounts")
async def list_accounts(_: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(scope.where(select(ReceivingAccount).order_by(ReceivingAccount.created_at.desc()), ReceivingAccount.branch_id))).scalars().all()
    codes = await _codes(db)
    return ok([_account(a, codes) for a in rows])


@router.post("/receiving-accounts", status_code=201)
async def propose_account(body: AccountIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope),
                          db: AsyncSession = Depends(get_db)):
    """FR-003: from this moment new KHQR requests of the branch wait until somebody else has reviewed the account."""
    check_currency(body.currency)
    scope.check(body.branch_id, "Branch")
    await locked(db, Branch, body.branch_id, "Branch")
    same = [ReceivingAccount.branch_id == body.branch_id, ReceivingAccount.currency == body.currency]
    if await db.scalar(select(ReceivingAccount.id).where(*same, ReceivingAccount.status == "PENDING")):
        raise conflict("REVIEW_PENDING", "A change of this account is already waiting for review", "ការផ្លាស់ប្តូរគណនីនេះកំពុងរង់ចាំការពិនិត្យ")
    version = (await db.scalar(select(func.max(ReceivingAccount.version)).where(*same)) or 0) + 1
    account = ReceivingAccount(**body.model_dump(), version=version, created_by=user.id)
    db.add(account)
    await db.flush()
    await audit(db, request, user, "PROPOSE", account, new=_account(account, {}))
    await db.commit()
    return ok(_account(account, await _codes(db)))


async def _review_account(account_id, approve, note, request, user, scope, db):
    account = await db.get(ReceivingAccount, account_id)
    scope.check(account.branch_id if account else None, "Account")
    await locked(db, Branch, account.branch_id)
    account = await locked(db, ReceivingAccount, account_id)
    if account.status != "PENDING":
        raise conflict("ALREADY_REVIEWED", "This account is already reviewed", "គណនីនេះត្រូវបានពិនិត្យរួចហើយ")
    await assert_independent(db, user, account.created_by)
    if approve:
        for old in (await db.execute(select(ReceivingAccount).where(ReceivingAccount.branch_id == account.branch_id, ReceivingAccount.currency == account.currency,
                                                                    ReceivingAccount.status == "APPROVED"))).scalars():
            old.status = "SUPERSEDED"
    account.status, account.reviewed_by, account.reviewed_at, account.review_note = "APPROVED" if approve else "REJECTED", user.id, now(), note
    await audit(db, request, user, account.status, account, reason=note)
    await db.commit()
    return ok(_account(account, await _codes(db)))


@router.post("/receiving-accounts/{account_id}/approve")
async def approve_account(account_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope),
                          db: AsyncSession = Depends(get_db)):
    return await _review_account(account_id, True, body.reason, request, user, scope, db)


@router.post("/receiving-accounts/{account_id}/reject")
async def reject_account(account_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_approver(M, "reject")), scope: Scope = Depends(get_scope),
                         db: AsyncSession = Depends(get_db)):
    return await _review_account(account_id, False, body.reason, request, user, scope, db)


# ------------------------------------------------------------------------------------------------ cash desks
class TerminalIn(Body):
    branch_id: uuid.UUID
    code: str = Field(..., pattern=r"^[A-Z0-9-]{1,20}$")
    name: str = Field(..., min_length=2, max_length=80)


class PairIn(Body):
    device_label: str = Field(..., min_length=2, max_length=80)
    device_ref: Optional[str] = Field(None, min_length=32, max_length=100)  # the key this device already has, when it moves to another desk


async def _open_shifts(db, terminal_id) -> bool:
    return bool(await db.scalar(select(Shift.id).where(Shift.terminal_id == terminal_id, Shift.status == "OPEN").limit(1)))


@router.get("/terminals")
async def list_terminals(request: Request, user: CurrentUser = Depends(require_permission("dashboard", "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-ORG-04. Everybody at a branch may see its desks; `this_device` is the desk this browser is paired with."""
    if not (user.has_permission(M, "view") or user.has_permission("drawers", "view")):
        raise not_found("Page")
    rows = (await db.execute(scope.where(select(Terminal).order_by(Terminal.code), Terminal.branch_id))).scalars().all()
    pairs = {p.terminal_id: p for p in (await db.execute(select(TerminalPairing).where(TerminalPairing.revoked_at.is_(None)))).scalars()}
    mine = device_hash(request.headers.get("X-Device-Ref") or "-")
    codes = await _codes(db)
    return ok([{"id": str(t.id), "code": t.code, "name": t.name, "branch_id": str(t.branch_id), "branch_code": codes.get(t.branch_id), "is_active": t.is_active,
                "device_label": pairs[t.id].device_label if t.id in pairs else None, "paired_at": pairs[t.id].created_at.isoformat() if t.id in pairs else None,
                "this_device": t.id in pairs and pairs[t.id].device_hash == mine} for t in rows])


@router.post("/terminals", status_code=201)
async def create_terminal(body: TerminalIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope),
                          db: AsyncSession = Depends(get_db)):
    scope.check(body.branch_id, "Branch")
    if await db.scalar(select(Terminal.id).where(Terminal.branch_id == body.branch_id, Terminal.code == body.code)):
        raise conflict("DUPLICATE_DESK", "This desk code is already used in the branch", "លេខកូដតុនេះត្រូវបានប្រើរួចហើយ")
    terminal = Terminal(**body.model_dump(), created_by=user.id)
    db.add(terminal)
    await db.flush()
    await audit(db, request, user, "CREATE", terminal, new={"code": body.code})
    await db.commit()
    return ok({"id": str(terminal.id), "code": terminal.code})


@router.post("/terminals/{terminal_id}/pair")
async def pair_terminal(terminal_id: uuid.UUID, body: PairIn, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope),
                        db: AsyncSession = Depends(get_db)):
    """FR-006: the device moves to this desk; its earlier desk and the earlier device of this desk lose their pairing."""
    terminal = await locked(db, Terminal, terminal_id, "Desk")
    scope.check(terminal.branch_id, "Desk")
    ref = body.device_ref or secrets.token_urlsafe(32)
    hashed = device_hash(ref)
    for old in (await db.execute(select(TerminalPairing).where(TerminalPairing.revoked_at.is_(None),
                                                               or_(TerminalPairing.device_hash == hashed, TerminalPairing.terminal_id == terminal.id)).with_for_update())).scalars():
        if await _open_shifts(db, old.terminal_id):
            raise conflict("DRAWER_OPEN", "Close the open drawer of the paired desk first", "សូមបិទថតប្រាក់ដែលកំពុងបើកជាមុនសិន")
        old.revoked_at, old.revoked_reason = now(), "Moved to another desk" if old.terminal_id != terminal.id else "Another device"
    await db.flush()
    pairing = TerminalPairing(terminal_id=terminal.id, device_hash=hashed, device_label=body.device_label, created_by=user.id)
    db.add(pairing)
    await db.flush()
    await audit(db, request, user, "PAIR", terminal, new={"device": body.device_label})
    await db.commit()
    return ok({"terminal_id": str(terminal.id), "device_ref": ref})


# ------------------------------------------------------------------------------------------------ staff and grants
class GrantIn(Body):
    user_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    starts_on: date = Field(default_factory=today)
    ends_on: Optional[date] = None


class OffboardIn(Reason):
    reassign_to: Optional[uuid.UUID] = None


def _grant(g: BranchGrant, codes: dict) -> dict:
    day = today()
    status = "REVOKED" if g.revoked_at else "ENDED" if g.ends_on and g.ends_on <= day else "PLANNED" if g.starts_on > day else "ACTIVE"
    return {"id": str(g.id), "branch_id": str(g.branch_id) if g.branch_id else None, "branch_code": codes.get(g.branch_id) if g.branch_id else "ALL",
            "starts_on": g.starts_on.isoformat(), "ends_on": g.ends_on.isoformat() if g.ends_on else None, "status": status}


@router.get("/members")
async def list_members(_: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-ORG-02: people with their branches."""
    users = (await db.execute(select(User).options(selectinload(User.role)).order_by(User.full_name_en))).scalars().all()
    grants: dict = {}
    for g in (await db.execute(select(BranchGrant).order_by(BranchGrant.created_at))).scalars():
        grants.setdefault(g.user_id, []).append(g)
    codes = await _codes(db)
    data = []
    for u in users:
        own = grants.get(u.id, [])
        if scope.branches is not None and not any(g.branch_id is None or g.branch_id in scope.branches for g in own):
            continue
        open_cases = await db.scalar(select(func.count()).select_from(Application).where(Application.reviewer_id == u.id, Application.status == "SUBMITTED"))
        data.append({"id": str(u.id), "username": u.username, "name_en": u.full_name_en, "name_km": u.full_name_km, "role_code": u.role.code, "role_name_en": u.role.name_en,
                     "is_active": u.is_active, "mfa_enabled": u.mfa_enabled, "identity_known": bool(u.identity_hash), "open_cases": open_cases, "grants": [_grant(g, codes) for g in own]})
    return ok(data)


@router.post("/grants", status_code=201)
async def add_grant(body: GrantIn, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-ORG-03. Nobody gives themselves a branch, or a branch they do not have."""
    await assert_independent(db, user, body.user_id)
    if body.branch_id is None:
        if scope.branches is not None:
            raise not_found("Branch")
    else:
        scope.check(body.branch_id, "Branch")
    if body.ends_on and body.ends_on <= body.starts_on:
        raise unprocessable("INVALID_DATES", "The last day must be after the first day", "ថ្ងៃបញ្ចប់ត្រូវតែក្រោយថ្ងៃចាប់ផ្តើម")
    if not await db.get(User, body.user_id):
        raise not_found("User")
    grant = BranchGrant(**body.model_dump(), created_by=user.id)
    db.add(grant)
    await db.flush()
    await audit(db, request, user, "GRANT", grant, new=body.model_dump())
    await db.commit()
    return ok(_grant(grant, await _codes(db)))


@router.post("/grants/{grant_id}/revoke")
async def revoke_grant(grant_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope),
                       db: AsyncSession = Depends(get_db)):
    grant = await locked(db, BranchGrant, grant_id, "Grant")
    if scope.branches is not None:
        scope.check(grant.branch_id, "Grant")
    if not grant.revoked_at:
        grant.revoked_at, grant.revoked_by = now(), user.id
        await audit(db, request, user, "REVOKE", grant, reason=body.reason)
        await db.commit()
    return ok(_grant(grant, await _codes(db)))


@router.post("/members/{user_id}/offboard")
async def offboard(user_id: uuid.UUID, body: OffboardIn, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), db: AsyncSession = Depends(get_db)):
    """FR-008: grants end, sessions end, open reviews go to somebody else."""
    person = (await db.execute(select(User).options(selectinload(User.role)).where(User.id == user_id))).scalar_one_or_none()
    if not person:
        raise not_found("User")
    if person.id == user.id or (person.role.code == "SUPER_ADMIN" and user.role_code != "SUPER_ADMIN"):
        raise conflict("NOT_ALLOWED", "You cannot offboard this account", "អ្នកមិនអាចបញ្ឈប់គណនីនេះបានទេ")
    if await db.scalar(select(Shift.id).where(Shift.cashier_id == person.id, Shift.status == "OPEN").limit(1)):
        raise conflict("DRAWER_OPEN", "This person still has an open drawer. Count and close it first", "បុគ្គលនេះនៅមានថតប្រាក់កំពុងបើក")
    cases = (await db.execute(select(Application).where(Application.reviewer_id == person.id, Application.status == "SUBMITTED").with_for_update())).scalars().all()
    if cases:
        target = (await db.execute(select(User).options(selectinload(User.role)).where(User.id == body.reassign_to))).scalar_one_or_none() if body.reassign_to else None
        if not target or not target.is_active or target.id == person.id or target.role.code not in ("CREDIT_REVIEWER", "FINANCE_MANAGER", "OWNER"):
            raise unprocessable("REASSIGN_REQUIRED", f"Choose a reviewer for {len(cases)} open applications", "សូមជ្រើសរើសអ្នកពិនិត្យសម្រាប់ពាក្យសុំដែលនៅសល់")
        allowed = await granted_branches(db, target.id, target.role.code)
        if allowed is not None and any(c.branch_id not in allowed for c in cases):
            raise unprocessable("REASSIGN_BRANCH", "The new reviewer has no access to the branch of every case", "អ្នកពិនិត្យថ្មីមិនមានសិទ្ធិលើសាខាទាំងអស់ទេ")
        for case in cases:
            case.reviewer_id = target.id
    for grant in (await db.execute(select(BranchGrant).where(BranchGrant.user_id == person.id, BranchGrant.revoked_at.is_(None)))).scalars():
        grant.revoked_at, grant.revoked_by = now(), user.id
    person.is_active = False
    await end_sessions(db, person.id)
    await audit(db, request, user, "OFFBOARD", person, new={"reassigned": len(cases)}, reason=body.reason)
    await db.commit()
    return ok({"id": str(person.id), "reassigned": len(cases)})


# ------------------------------------------------------------------------------------------------ policy switches
POLICY = {"charge_plans_enabled": False, "template_approved": False, "hold_minutes": 30, "approval_valid_hours": 72, "review_reference": ""}


class PolicyIn(Reason):
    charge_plans_enabled: bool
    template_approved: bool
    hold_minutes: int = Field(..., ge=5, le=1440)
    approval_valid_hours: int = Field(..., ge=1, le=720)
    review_reference: str = Field("", max_length=300)


@router.get("/policy")
async def get_policy(_: CurrentUser = Depends(require_permission(M, "view")), db: AsyncSession = Depends(get_db)):
    extra = (await get_system_settings(db)).extra or {}
    return ok({k: extra.get(k, v) for k, v in POLICY.items()})


@router.put("/policy")
async def set_policy(body: PolicyIn, request: Request, user: CurrentUser = Depends(require_approver(M)), db: AsyncSession = Depends(get_db)):
    """SRS 5 and 24: charges and the agreement template stay off until a review is on record."""
    if (body.charge_plans_enabled or body.template_approved) and len(body.review_reference) < 5:
        raise unprocessable("REVIEW_REFERENCE", "Enter the reference of the legal and finance review", "សូមបញ្ចូលលេខយោងនៃការពិនិត្យផ្នែកច្បាប់ និងហិរញ្ញវត្ថុ", [{"field": "review_reference"}])
    s = await get_system_settings(db)
    old = {k: (s.extra or {}).get(k, v) for k, v in POLICY.items()}
    new = body.model_dump(exclude={"reason"})
    s.extra = {**(s.extra or {}), **new}
    await audit(db, request, user, "POLICY", s, old=old, new=new, reason=body.reason)
    await db.commit()
    return ok(new)


# ------------------------------------------------------------------------------------------------ approval limits
class LimitIn(Body):
    role_code: str
    currency: str
    max_amount: Decimal


@router.get("/approval-limits")
async def list_limits(_: CurrentUser = Depends(require_permission(M, "view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ApprovalLimit).order_by(ApprovalLimit.role_code, ApprovalLimit.currency))).scalars().all()
    return ok([{"id": str(r.id), "role_code": r.role_code, "role_name": ROLE_DEFINITIONS.get(r.role_code, (r.role_code,))[0], "currency": r.currency,
                "max_amount": text(r.max_amount, r.currency)} for r in rows])


@router.put("/approval-limits")
async def set_limit(body: LimitIn, request: Request, user: CurrentUser = Depends(require_approver(M)), db: AsyncSession = Depends(get_db)):
    """FR-037. Nobody raises the limit of their own role."""
    amount = exact(body.max_amount, body.currency, "max_amount")
    if not await db.scalar(select(Role.id).where(Role.code == body.role_code)):
        raise not_found("Role")
    if body.role_code == user.role_code:
        raise conflict("OWN_LIMIT", "You cannot change the limit of your own role", "អ្នកមិនអាចប្តូរដែនកំណត់តួនាទីរបស់ខ្លួនឯងបានទេ")
    row = (await db.execute(select(ApprovalLimit).where(ApprovalLimit.role_code == body.role_code, ApprovalLimit.currency == body.currency).with_for_update())).scalar_one_or_none()
    old = {"max_amount": row.max_amount} if row else None
    if row is None:
        row = ApprovalLimit(role_code=body.role_code, currency=body.currency, created_by=user.id)
        db.add(row)
    row.max_amount = amount
    await db.flush()
    await audit(db, request, user, "LIMIT", row, old=old, new=body.model_dump())
    await db.commit()
    return ok({"id": str(row.id), "max_amount": text(amount, body.currency)})
