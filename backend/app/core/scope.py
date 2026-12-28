"""FR-004: every query is limited to the branches of the person's grants that are valid today."""
import uuid
from typing import Optional
from fastapi import Depends, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import CurrentUser, get_current_user, record_denial, require_permission, resolve_branch_id
from app.core.exceptions import AppException, not_found, unprocessable
from app.models.auth import Branch, User
from app.models.org import BranchGrant
from app.services.clock import today


class Scope:
    def __init__(self, user: CurrentUser, branches: Optional[frozenset[uuid.UUID]], chosen: Optional[uuid.UUID]):
        self.user = user
        self.branches = branches                                   # None = every branch
        self.chosen = chosen if self.allows(chosen) else None      # the branch switcher; a branch without a grant is ignored

    def allows(self, branch_id: Optional[uuid.UUID]) -> bool:
        return branch_id is not None and (self.branches is None or branch_id in self.branches)

    def where(self, stmt, column):
        if self.chosen:
            return stmt.where(column == self.chosen)
        return stmt if self.branches is None else stmt.where(column.in_(self.branches))

    def check(self, branch_id: Optional[uuid.UUID], what: str = "Record") -> None:
        """A foreign record answers like a missing one (SRS 18)."""
        if not self.allows(branch_id):
            raise not_found(what)

    def working_branch(self) -> uuid.UUID:
        """The branch where new records are made."""
        if self.chosen:
            return self.chosen
        if self.allows(self.user.branch_id):
            return self.user.branch_id
        if self.branches and len(self.branches) == 1:
            return next(iter(self.branches))
        raise unprocessable("BRANCH_REQUIRED", "Choose a branch first", "សូមជ្រើសរើសសាខាជាមុនសិន")


async def granted_branches(db: AsyncSession, user_id: uuid.UUID, role_code: str) -> Optional[frozenset[uuid.UUID]]:
    if role_code == "SUPER_ADMIN":
        return None
    day = today()
    rows = (await db.execute(select(BranchGrant.branch_id).where(
        BranchGrant.user_id == user_id, BranchGrant.revoked_at.is_(None), BranchGrant.starts_on <= day,
        or_(BranchGrant.ends_on.is_(None), BranchGrant.ends_on > day)))).scalars().all()
    return None if any(b is None for b in rows) else frozenset(rows)


async def get_scope(request: Request, user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> Scope:
    return Scope(user, await granted_branches(db, user.id, user.role_code), resolve_branch_id(request))


def _refuse(code: str, message: str, message_km: str) -> AppException:
    return AppException(403, code, message, message_km)


def require_approver(module: str, action: str = "approve"):
    """NFR-014: approvals need the permission and an account with two-step sign-in."""
    async def _checker(request: Request, user: CurrentUser = Depends(require_permission(module, action))) -> CurrentUser:
        s = get_settings()
        if s.REQUIRE_APPROVAL_MFA and not s.ALLOW_DEMO_LOGINS and not user.user.mfa_enabled:
            await record_denial(request, user, f"{module}.{action}: no two-step sign-in")
            raise _refuse("MFA_REQUIRED", "Switch on two-step sign-in under My Account before you approve",
                          "សូមបើកការចូលប្រើពីរជំហាននៅក្នុងគណនីរបស់ខ្ញុំ មុនពេលអនុម័ត")
        return user
    return _checker


async def assert_independent(db: AsyncSession, user: CurrentUser, *makers: Optional[uuid.UUID]) -> None:
    """FR-005: not the same account, and not another account of the same person."""
    for maker_id in {m for m in makers if m}:
        same = maker_id == user.id
        if not same and user.user.identity_hash:
            maker = await db.get(User, maker_id)
            same = bool(maker and maker.identity_hash == user.user.identity_hash)
        if same:
            raise _refuse("SELF_APPROVAL", "Another person must decide about your own request",
                          "សំណើរបស់អ្នកត្រូវសម្រេចដោយបុគ្គលផ្សេង")


async def selling_branch(db: AsyncSession, scope: Scope, branch_id: Optional[uuid.UUID] = None) -> Branch:
    """FR-007: nothing new is sold in a suspended branch."""
    branch = await db.get(Branch, branch_id or scope.working_branch())
    if not branch or not scope.allows(branch.id):
        raise not_found("Branch")
    if branch.sales_suspended or not branch.is_active:
        raise AppException(409, "BRANCH_SUSPENDED", "New sales are suspended in this branch", "ការលក់ថ្មីត្រូវបានផ្អាកនៅសាខានេះ")
    return branch
