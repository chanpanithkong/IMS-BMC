"""APP: applications and human decisions (FR-033 to FR-040)."""
from datetime import date, timedelta
from decimal import Decimal
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.customers import summary as customer_summary
from app.api.v1.notifications import notify
from app.api.v1.org import Body
from app.api.v1.plans import QUOTE_JOINS, assert_current, load_quote, quote_view
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import AppException, conflict, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, granted_branches, require_approver, selling_branch
from app.models.applications import Application, ApplicationDecision, Guarantor
from app.models.auth import User
from app.models.customers import Customer, CustomerDocument
from app.models.org import ApprovalLimit
from app.models.plans import Quote
from app.schemas.common import ok
from app.services.applications import approval_digest, exposure, reopen
from app.services.clock import aware, now
from app.services.common import apply_sort, assert_transition, paginate
from app.services.holds import option, release_for_quote, reserve
from app.services.money import ZERO, exact, text
from app.services.store import audit, branch_number, check_version, locked

router = APIRouter(tags=["Applications"])
M = "applications"
STATES = {"DRAFT": ["SUBMITTED", "WITHDRAWN"], "CHANGES_REQUESTED": ["SUBMITTED", "WITHDRAWN"], "SUBMITTED": ["APPROVED", "REJECTED", "CHANGES_REQUESTED", "WITHDRAWN"],
          "APPROVED": ["CHANGES_REQUESTED", "WITHDRAWN", "CONTRACTED"], "REJECTED": ["APPROVED"]}


class ApplicationIn(Body):
    quote_id: uuid.UUID


class Worksheet(Body):
    row_version: int
    quote_id: Optional[uuid.UUID] = None
    income: Optional[Decimal] = None
    income_source: Optional[str] = Field(None, max_length=120)
    income_date: Optional[date] = None
    commitments: Optional[Decimal] = None
    commitments_date: Optional[date] = None


class DecisionIn(Body):
    outcome: str = Field(..., pattern="^(APPROVED|REJECTED|CHANGES_REQUESTED)$")
    reason: str = Field(..., min_length=5, max_length=1000)
    customer_note: Optional[str] = Field(None, max_length=1000)
    row_version: int


class AssignIn(Body):
    reviewer_id: uuid.UUID


async def load(db: AsyncSession, scope: Scope, application_id: uuid.UUID, lock: bool = False) -> Application:
    if lock:
        await locked(db, Application, application_id, "Application")
    a = (await db.execute(select(Application).options(selectinload(Application.customer), selectinload(Application.quote).options(*QUOTE_JOINS),
                                                      selectinload(Application.guarantors).selectinload(Guarantor.person), selectinload(Application.decisions))
                          .where(Application.id == application_id).execution_options(populate_existing=True))).scalar_one_or_none()
    scope.check(a.branch_id if a else None, "Application")
    return a


async def missing(db: AsyncSession, a: Application) -> list[dict]:
    """FR-033: exactly what stops the submission."""
    tasks = []
    def need(code, message):
        tasks.append({"code": code, "message": message})
    if a.customer.status != "VERIFIED":
        need("CUSTOMER", "The customer's identity is not verified")
    if a.quote.status not in ("OPEN", "USED") or aware(a.quote.expires_at) <= now():
        need("QUOTE", "The quote has expired or was replaced")
    if not a.quote.confirmed_at:
        need("CONFIRMATION", "The customer has not confirmed the quote")
    plan = a.quote.plan_version
    accepted = set((await db.execute(select(CustomerDocument.kind).where(CustomerDocument.customer_id == a.customer_id, CustomerDocument.status == "ACCEPTED"))).scalars())
    for kind in plan.required_documents:
        if kind not in accepted:
            need(f"DOCUMENT_{kind}", f"Accepted document missing: {kind.replace('_', ' ').lower()}")
    if plan.requires_guarantor and not a.guarantors:
        need("GUARANTOR", "This plan needs a guarantor")
    if any(g.person.status != "VERIFIED" for g in a.guarantors):
        need("GUARANTOR_UNVERIFIED", "The guarantor's identity is not verified")
    return tasks


def _row(a: Application) -> dict:
    q = a.quote
    return {"id": str(a.id), "application_no": a.application_no, "branch_id": str(a.branch_id), "status": a.status, "customer_id": str(a.customer_id), "customer_no": a.customer.customer_no,
            "customer_name_en": a.customer.name_en, "customer_name_km": a.customer.name_km, "currency": q.currency, "principal": text(q.principal, q.currency), "term_count": q.term_count,
            "product_name_en": q.product.name_en, "product_name_km": q.product.name_km, "reviewer_id": str(a.reviewer_id) if a.reviewer_id else None,
            "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None, "created_at": a.created_at.isoformat(), "row_version": a.row_version}


async def _detail(db: AsyncSession, a: Application, user: CurrentUser) -> dict:
    q, c = a.quote, a.quote.currency
    installment = max(Decimal(r["payment"]) for r in q.rows)
    left = a.income - a.commitments - installment if a.income is not None and a.commitments is not None else None
    held = await exposure(db, a.customer_id, c, without=a.id)
    gaps = [m for m, v in (("Declared income", a.income), ("Date of the income source", a.income_date), ("Existing commitments", a.commitments), ("Date of the commitments", a.commitments_date)) if v is None]
    limit = await db.scalar(select(ApprovalLimit.max_amount).where(ApprovalLimit.role_code == user.role_code, ApprovalLimit.currency == c))
    return {**_row(a), "revision": a.revision, "quote": quote_view(q), "customer": customer_summary(a.customer), "invalid_reason": a.invalid_reason,
            "worksheet": {"income": text(a.income, c), "income_source": a.income_source, "income_date": a.income_date.isoformat() if a.income_date else None, "commitments": text(a.commitments, c),
                          "commitments_date": a.commitments_date.isoformat() if a.commitments_date else None, "installment": text(installment, c), "left_before_other_expenses": text(left, c)},
            "exposure": {**{k: text(v, c) for k, v in held.items()}, "proposed": text(q.principal, c), "total": text(sum(held.values(), ZERO) + q.principal, c)},
            "review_tasks": [{"code": "MISSING_FIELD", "message": g} for g in gaps], "missing": await missing(db, a) if a.status in ("DRAFT", "CHANGES_REQUESTED") else [],
            "my_limit": text(limit, c), "approval_expires_at": aware(a.approval_expires_at).isoformat() if a.approval_expires_at else None,
            "guarantors": [{"id": str(g.id), "person_id": str(g.person_id), "customer_no": g.person.customer_no, "name_en": g.person.name_en, "name_km": g.person.name_km, "scope": g.scope} for g in a.guarantors],
            "decisions": [{"id": str(d.id), "outcome": d.outcome, "reason": d.reason, "customer_note": d.customer_note, "revision": d.revision, "principal": text(d.principal, d.currency),
                           "limit_applied": text(d.limit_applied, d.currency), "reviewer_id": str(d.created_by), "appeal_of_id": str(d.appeal_of_id) if d.appeal_of_id else None,
                           "created_at": d.created_at.isoformat()} for d in a.decisions]}


@router.get("/applications")
async def list_applications(q: Optional[str] = None, status: Optional[str] = None, mine: bool = False, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                            sort: Optional[str] = None, user: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-APP-01"""
    stmt = scope.where(select(Application).options(selectinload(Application.customer), selectinload(Application.quote).options(*QUOTE_JOINS)).join(Customer, Customer.id == Application.customer_id),
                       Application.branch_id)
    if status:
        stmt = stmt.where(Application.status == status.upper())
    if mine:
        stmt = stmt.where(Application.reviewer_id == user.id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Application.application_no.ilike(like), Customer.name_en.ilike(like), Customer.name_km.ilike(like), Customer.customer_no.ilike(like)))
    rows, total, page, page_size = await paginate(db, apply_sort(stmt, Application, sort, ("application_no", "status", "submitted_at", "created_at")), page, page_size)
    return ok([_row(a) for a in rows], page=page, page_size=page_size, total=total)


@router.post("/applications", status_code=201)
async def create_application(body: ApplicationIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    quote = await load_quote(db, scope, body.quote_id, lock=True)
    await selling_branch(db, scope, quote.branch_id)
    if quote.status != "OPEN":
        raise conflict("QUOTE_NOT_OPEN", "This quote is already used or replaced", "សម្រង់តម្លៃនេះត្រូវបានប្រើ ឬជំនួសរួចហើយ")
    if not quote.customer_id or not quote.asset_id:
        raise unprocessable("QUOTE_INCOMPLETE", "Choose the customer and the unit first", "សូមជ្រើសរើសអតិថិជន និងទំនិញជាមុនសិន")
    await assert_current(db, quote)
    a = Application(application_no=await branch_number(db, quote.branch_id, "APP"), branch_id=quote.branch_id, customer_id=quote.customer_id, quote_id=quote.id, created_by=user.id)
    quote.status = "USED"
    db.add(a)
    await db.flush()
    await audit(db, request, user, "CREATE", a, new={"application_no": a.application_no})
    await db.commit()
    return ok(await _detail(db, await load(db, scope, a.id), user))


@router.get("/applications/{application_id}")
async def get_application(application_id: uuid.UUID, user: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return ok(await _detail(db, await load(db, scope, application_id), user))


@router.patch("/applications/{application_id}")
async def update_application(application_id: uuid.UUID, body: Worksheet, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope),
                             db: AsyncSession = Depends(get_db)):
    """FR-039: another quote on a submitted or approved application ends its approval."""
    a = await load(db, scope, application_id, lock=True)
    check_version(body.row_version, a.row_version)
    sent = body.model_dump(exclude_unset=True, exclude={"row_version", "quote_id"})
    if body.quote_id and body.quote_id != a.quote_id:
        if a.status not in ("DRAFT", "CHANGES_REQUESTED", "SUBMITTED", "APPROVED"):
            raise conflict("APPLICATION_LOCKED", "The application is not open for changes", "ពាក្យសុំនេះមិនអាចកែប្រែបានទេ")
        quote = await load_quote(db, scope, body.quote_id, lock=True)
        if quote.status != "OPEN" or quote.customer_id != a.customer_id or quote.branch_id != a.branch_id or not quote.asset_id:
            raise unprocessable("QUOTE_NOT_OPEN", "Choose an open quote of the same customer and branch", "សូមជ្រើសរើសសម្រង់តម្លៃរបស់អតិថិជន និងសាខាដដែល")
        old = await locked(db, Quote, a.quote_id)
        if old.status == "USED":
            old.status = "SUPERSEDED"
            await release_for_quote(db, old.id, "Replaced by a new quote")
        quote.status, a.quote_id = "USED", quote.id
        if a.status in ("SUBMITTED", "APPROVED"):
            reopen(a, "The quote changed")
    if sent:
        if a.status not in ("DRAFT", "CHANGES_REQUESTED"):
            raise conflict("APPLICATION_LOCKED", "The application is not open for changes", "ពាក្យសុំនេះមិនអាចកែប្រែបានទេ")
        for name in ("income", "commitments"):
            if sent.get(name) is not None:
                sent[name] = exact(sent[name], a.quote.currency, name)
        for name, value in sent.items():
            setattr(a, name, value)
    a.row_version += 1
    await audit(db, request, user, "UPDATE", a, new=sent)
    await db.commit()
    return ok(await _detail(db, await load(db, scope, a.id), user))


@router.post("/applications/{application_id}/submit")
async def submit_application(application_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-033. The unit stays held while people decide."""
    a = await load(db, scope, application_id, lock=True)
    assert_transition(STATES, a.status, "SUBMITTED", "Application")
    await selling_branch(db, scope, a.branch_id)
    tasks = await missing(db, a)
    if tasks:
        raise unprocessable("APPLICATION_INCOMPLETE", "Still missing: " + "; ".join(t["message"] for t in tasks), "ពាក្យសុំនៅខ្វះព័ត៌មាន", tasks)
    await assert_current(db, a.quote)
    hold = await reserve(db, a.quote.asset_id, a.quote_id, user.id)
    a.status, a.submitted_at, a.invalid_reason = "SUBMITTED", now(), None
    a.row_version += 1
    await notify(db, title="An application waits for review", message=a.application_no, href=f"/app/detail/{a.id}", role_code="CREDIT_REVIEWER", category="approvals", entity_type="Application", entity_id=str(a.id))
    await audit(db, request, user, "SUBMIT", a, new={"hold_until": aware(hold.expires_at)})
    await db.commit()
    return ok(await _detail(db, await load(db, scope, a.id), user))


@router.post("/applications/{application_id}/assign")
async def assign_reviewer(application_id: uuid.UUID, body: AssignIn, request: Request, user: CurrentUser = Depends(require_permission(M, "approve")), scope: Scope = Depends(get_scope),
                          db: AsyncSession = Depends(get_db)):
    """API-APP-03"""
    a = await load(db, scope, application_id, lock=True)
    if a.status != "SUBMITTED":
        raise conflict("INVALID_STATUS_TRANSITION", "Only submitted applications have a reviewer", "មានតែពាក្យសុំដែលបានដាក់ស្នើប៉ុណ្ណោះ")
    reviewer = (await db.execute(select(User).options(selectinload(User.role)).where(User.id == body.reviewer_id, User.is_active))).scalar_one_or_none()
    grants = await granted_branches(db, reviewer.id, reviewer.role.code) if reviewer else frozenset()
    if not reviewer or reviewer.role.code not in ("CREDIT_REVIEWER", "FINANCE_MANAGER", "OWNER") or (grants is not None and a.branch_id not in grants):
        raise unprocessable("REVIEWER", "This person cannot review applications of this branch", "បុគ្គលនេះមិនអាចពិនិត្យពាក្យសុំរបស់សាខានេះបានទេ")
    a.reviewer_id = reviewer.id
    await audit(db, request, user, "ASSIGN", a, new={"reviewer_id": reviewer.id})
    await db.commit()
    return ok({"id": str(a.id), "reviewer_id": str(reviewer.id)})


@router.post("/applications/{application_id}/decide")
async def decide(application_id: uuid.UUID, body: DecisionIn, request: Request, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-APP-04, FR-036 to FR-040. Always a person, with a reason. A rejected case can be appealed: a new, linked decision by somebody else."""
    a = await load(db, scope, application_id, lock=True)
    check_version(body.row_version, a.row_version)
    appeal = a.status == "REJECTED"
    if appeal and body.outcome == "REJECTED":
        pass  # an appeal may also be turned down; the status stays
    else:
        assert_transition(STATES, a.status, body.outcome, "Application")
    if a.status == "APPROVED":
        raise conflict("ALREADY_REVIEWED", "Already approved", "បានអនុម័តរួចហើយ")
    await assert_independent(db, user, a.created_by, *([d.created_by for d in a.decisions if d.outcome == "REJECTED"] if appeal else []))
    q = a.quote
    limit = await db.scalar(select(ApprovalLimit.max_amount).where(ApprovalLimit.role_code == user.role_code, ApprovalLimit.currency == q.currency))
    if body.outcome == "APPROVED":
        if limit is None or q.principal > limit:
            raise AppException(403, "LIMIT_EXCEEDED", f"Your limit is {text(limit or ZERO, q.currency)} {q.currency}. A higher authority must decide",
                               "លើសពីដែនកំណត់របស់អ្នក។ ត្រូវការអ្នកមានសិទ្ធិខ្ពស់ជាង", {"limit": text(limit or ZERO, q.currency), "requested": text(q.principal, q.currency)})
        tasks = await missing(db, a)
        if tasks:
            raise conflict("APPLICATION_INCOMPLETE", "No longer complete: " + "; ".join(t["message"] for t in tasks), "ពាក្យសុំលែងពេញលេញ", tasks)
        await selling_branch(db, scope, a.branch_id)
        await assert_current(db, q)
        hours = int(await option(db, "approval_valid_hours", 72))
        hold = await reserve(db, q.asset_id, q.id, user.id)
        a.approval_expires_at = hold.expires_at = now() + timedelta(hours=hours)
        a.approved_at, a.approved_digest = now(), await approval_digest(db, a)
    first = next((d for d in a.decisions if d.outcome == "REJECTED"), None) if appeal else None
    db.add(ApplicationDecision(application_id=a.id, revision=a.revision, outcome=body.outcome, reason=body.reason, customer_note=body.customer_note, digest=await approval_digest(db, a),
                               principal=q.principal, currency=q.currency, limit_applied=limit, appeal_of_id=first.id if first else None, created_by=user.id,
                               evidence={"income": text(a.income, q.currency), "commitments": text(a.commitments, q.currency), "quote_no": q.quote_no}))
    a.reviewer_id = user.id
    if body.outcome == "CHANGES_REQUESTED":
        reopen(a, body.customer_note or "The reviewer asked for changes")
    else:
        a.status = body.outcome
        a.row_version += 1
        if body.outcome == "REJECTED" and not appeal:
            await release_for_quote(db, q.id, "Application rejected")
    await audit(db, request, user, f"DECIDE_{body.outcome}"[:30], a, reason=body.reason)
    await db.commit()
    return ok(await _detail(db, await load(db, scope, a.id), user))


@router.post("/applications/{application_id}/withdraw")
async def withdraw(application_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "cancel")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    a = await load(db, scope, application_id, lock=True)
    assert_transition(STATES, a.status, "WITHDRAWN", "Application")
    a.status = "WITHDRAWN"
    a.row_version += 1
    await release_for_quote(db, a.quote_id, "Application withdrawn")
    await audit(db, request, user, "WITHDRAW", a)
    await db.commit()
    return ok(await _detail(db, await load(db, scope, a.id), user))
