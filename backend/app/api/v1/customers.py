"""CUS: customers, contacts, identity evidence, duplicates (FR-009 to FR-016)."""
from datetime import date
import hashlib
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.org import Body, Reason
from app.core.database import get_db
from app.core.deps import CurrentUser, require_permission
from app.core.exceptions import conflict, unprocessable
from app.core.scope import Scope, assert_independent, get_scope, require_approver
from app.models.applications import Application, Guarantor
from app.models.contracts import Arrear, Contract
from app.models.customers import ConsentHistory, Customer, CustomerContact, CustomerDocument, CustomerRevision, DuplicateFlag
from app.models.payments import Payment
from app.schemas.common import ok
from app.services import identity
from app.services.applications import invalidate
from app.services.clock import now, today
from app.services.common import apply_sort, next_document_number, paginate
from app.services.money import text
from app.services.storage_service import load_object, store_object
from app.services.store import audit, check_version, locked

router = APIRouter(tags=["Customers"])
M = "customers"
PHONE = r"^(\+855|0)[1-9][0-9]{7,8}$"
IDENTITY_KINDS = ("NATIONAL_ID", "PASSPORT")
DOCUMENT_KINDS = IDENTITY_KINDS + ("FAMILY_BOOK", "INCOME", "ADDRESS", "OTHER")
FILE_TYPES = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png", b"%PDF-": "application/pdf"}
SENSITIVE = ("name_en", "name_km", "date_of_birth", "id_type", "id_number")


class CustomerIn(Body):
    name_en: str = Field(..., min_length=2, max_length=150)
    name_km: Optional[str] = Field(None, max_length=150)
    date_of_birth: Optional[date] = None
    address: Optional[str] = Field(None, max_length=300)
    id_type: Optional[str] = Field(None, pattern="^(NATIONAL_ID|PASSPORT)$")
    id_number: Optional[str] = Field(None, min_length=5, max_length=30)
    phone: str = Field(..., pattern=PHONE)
    emergency_name: Optional[str] = Field(None, max_length=150)
    emergency_phone: Optional[str] = Field(None, pattern=PHONE)


class CustomerEdit(Body):
    row_version: int
    name_en: Optional[str] = Field(None, min_length=2, max_length=150)
    name_km: Optional[str] = Field(None, max_length=150)
    date_of_birth: Optional[date] = None
    address: Optional[str] = Field(None, max_length=300)
    id_type: Optional[str] = Field(None, pattern="^(NATIONAL_ID|PASSPORT)$")
    id_number: Optional[str] = Field(None, min_length=5, max_length=30)
    emergency_name: Optional[str] = Field(None, max_length=150)
    emergency_phone: Optional[str] = Field(None, pattern=PHONE)


class ContactIn(Body):
    value: str = Field(..., pattern=PHONE)
    make_primary: bool = True


class ConfirmIn(Body):
    method: str = Field(..., pattern="^(CALL_BACK|IN_PERSON|CODE)$")
    purpose: str = Field(..., min_length=3, max_length=120)
    consent: bool


def summary(c: Customer) -> dict:
    return {"id": str(c.id), "customer_no": c.customer_no, "branch_id": str(c.branch_id), "name_en": c.name_en, "name_km": c.name_km, "status": c.status,
            "id_type": c.id_type, "id_number": f"****{c.id_number_last4}" if c.id_number_last4 else None, "row_version": c.row_version, "created_at": c.created_at.isoformat()}


def _document(d: CustomerDocument) -> dict:
    return {"id": str(d.id), "kind": d.kind, "file_name": d.file_name, "content_type": d.content_type, "size_bytes": d.size_bytes, "status": d.status,
            "source_date": d.source_date.isoformat() if d.source_date else None, "review_note": d.review_note, "created_at": d.created_at.isoformat()}


def _contact(k: CustomerContact) -> dict:
    return {"id": str(k.id), "kind": k.kind, "value": k.value, "is_primary": k.is_primary, "verified_at": k.verified_at.isoformat() if k.verified_at else None,
            "verify_method": k.verify_method, "purpose": k.purpose, "consent": k.consent}


async def load(db: AsyncSession, scope: Scope, customer_id: uuid.UUID, lock: bool = False) -> Customer:
    if lock:
        await locked(db, Customer, customer_id, "Customer")
    c = (await db.execute(select(Customer).options(selectinload(Customer.contacts), selectinload(Customer.documents)).where(Customer.id == customer_id)
                          .execution_options(populate_existing=True))).scalar_one_or_none()
    scope.check(c.branch_id if c else None, "Customer")
    return c


async def _tasks(db: AsyncSession, c: Customer) -> list[dict]:
    """What is still missing before the profile can be verified."""
    tasks = []
    def need(code, message):
        tasks.append({"code": code, "message": message})
    if not c.name_km:
        need("NAME_KM", "Khmer name")
    if not c.date_of_birth:
        need("BIRTH", "Date of birth")
    elif (today() - c.date_of_birth).days < 18 * 365.25:
        need("ADULT", "The customer must be 18 or older")
    if not c.address:
        need("ADDRESS", "Address")
    if not c.id_number_hash:
        need("ID_NUMBER", "Identity number")
    papers = [d for d in c.documents if d.kind in IDENTITY_KINDS]
    if any(d.status == "QUARANTINED" for d in papers):
        need("ID_REVIEW", "An identity document waits for review")
    if not papers or papers[-1].status == "REJECTED" or not any(d.status == "ACCEPTED" for d in papers):
        need("ID_DOCUMENT", "A readable, accepted identity document")
    if not any(k.is_active and k.is_primary and k.verified_at for k in c.contacts):
        need("CONTACT", "A verified primary phone number")
    if await db.scalar(select(DuplicateFlag.id).where(or_(DuplicateFlag.customer_id == c.id, DuplicateFlag.other_id == c.id), DuplicateFlag.status == "OPEN").limit(1)):
        need("DUPLICATE", "A possible duplicate waits for a decision")
    return tasks


async def _detail(db: AsyncSession, c: Customer) -> dict:
    return {**summary(c), "date_of_birth": c.date_of_birth.isoformat() if c.date_of_birth else None, "address": c.address, "emergency_name": c.emergency_name,
            "emergency_phone": c.emergency_phone, "contacts": [_contact(k) for k in c.contacts if k.is_active], "documents": [_document(d) for d in c.documents],
            "tasks": await _tasks(db, c) if c.status != "VERIFIED" else [], "verified_at": c.verified_at.isoformat() if c.verified_at else None}


async def _flag_duplicates(db: AsyncSession, c: Customer, user_id) -> list[dict]:
    """FR-011: only the protected identifier counts. A shared phone number is normal in a family."""
    if not c.id_number_hash:
        return []
    found = []
    for other in (await db.execute(select(Customer).where(Customer.id_number_hash == c.id_number_hash, Customer.id != c.id))).scalars():
        known = await db.scalar(select(DuplicateFlag.id).where(or_((DuplicateFlag.customer_id == c.id) & (DuplicateFlag.other_id == other.id),
                                                                   (DuplicateFlag.customer_id == other.id) & (DuplicateFlag.other_id == c.id))))
        if not known:
            db.add(DuplicateFlag(customer_id=c.id, other_id=other.id, created_by=user_id))
        found.append({"code": "SAME_IDENTIFIER", "customer_no": other.customer_no})
    await db.flush()
    return found


def _set_identifier(c: Customer, number: Optional[str]) -> None:
    if number:
        clean = identity.normalise(number)
        if len(clean) < 5:
            raise unprocessable("INVALID_IDENTIFIER", "Enter the full identity number", "សូមបញ្ចូលលេខអត្តសញ្ញាណពេញលេញ")
        c.id_number_encrypted, c.id_number_hash, c.id_number_last4 = identity.encrypt(clean), identity.matching_hash(clean), clean[-4:]


@router.get("/customers")
async def list_customers(q: Optional[str] = None, status: Optional[str] = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), sort: Optional[str] = None,
                         _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-CUS-01, FR-009: either spelling, the number, a phone or the exact identifier finds the customer."""
    stmt = scope.where(select(Customer), Customer.branch_id)
    if status:
        stmt = stmt.where(Customer.status == status.upper())
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Customer.name_en.ilike(like), Customer.name_km.ilike(like), Customer.customer_no.ilike(like), Customer.id_number_hash == identity.matching_hash(q),
                              Customer.id.in_(select(CustomerContact.customer_id).where(CustomerContact.value.like(like), CustomerContact.is_active))))
    rows, total, page, page_size = await paginate(db, apply_sort(stmt, Customer, sort, ("customer_no", "name_en", "status", "created_at")), page, page_size)
    return ok([summary(c) for c in rows], page=page, page_size=page_size, total=total)


@router.post("/customers", status_code=201)
async def create_customer(body: CustomerIn, request: Request, user: CurrentUser = Depends(require_permission(M, "create")), scope: Scope = Depends(get_scope),
                          db: AsyncSession = Depends(get_db)):
    c = Customer(**body.model_dump(exclude={"id_number", "phone"}), customer_no=await next_document_number(db, "CUS", with_year=False, pad=6),
                 branch_id=scope.working_branch(), created_by=user.id)
    _set_identifier(c, body.id_number)
    db.add(c)
    await db.flush()
    db.add(CustomerContact(customer_id=c.id, value=body.phone, is_primary=True, created_by=user.id))
    warnings = await _flag_duplicates(db, c, user.id)
    if await db.scalar(select(func.count()).select_from(CustomerContact).where(CustomerContact.value == body.phone, CustomerContact.customer_id != c.id)):
        warnings.append({"code": "SHARED_PHONE"})
    await audit(db, request, user, "CREATE", c, new={"customer_no": c.customer_no})
    await db.commit()
    return ok({**await _detail(db, await load(db, scope, c.id)), "warnings": warnings})


# Fixed paths come before /customers/{customer_id}
@router.get("/customers/duplicates")
async def list_duplicates(_: CurrentUser = Depends(require_permission(M, "approve")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    data = []
    for flag in (await db.execute(select(DuplicateFlag).where(DuplicateFlag.status == "OPEN").order_by(DuplicateFlag.created_at))).scalars():
        pair = [await db.get(Customer, flag.customer_id), await db.get(Customer, flag.other_id)]
        if any(scope.allows(c.branch_id) for c in pair):
            data.append({"id": str(flag.id), "created_at": flag.created_at.isoformat(),
                         "customers": [summary(c) if scope.allows(c.branch_id) else {"customer_no": c.customer_no, "name_en": None, "other_branch": True} for c in pair]})
    return ok(data)


@router.post("/customers/duplicates/{flag_id}/resolve")
async def resolve_duplicate(flag_id: uuid.UUID, body: Reason, request: Request, same_person: bool = False, user: CurrentUser = Depends(require_approver(M)),
                            scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """A person decides. Profiles are never merged; a confirmed double profile is only closed for new business."""
    flag = await locked(db, DuplicateFlag, flag_id, "Flag")
    pair = [await db.get(Customer, flag.customer_id), await db.get(Customer, flag.other_id)]
    if not any(scope.allows(c.branch_id) for c in pair):
        scope.check(None, "Flag")
    if flag.status != "OPEN":
        raise conflict("ALREADY_REVIEWED", "Already decided", "បានសម្រេចរួចហើយ")
    flag.status, flag.note, flag.resolved_by, flag.resolved_at = "SAME_PERSON" if same_person else "DIFFERENT", body.reason, user.id, now()
    if same_person:
        newest = max(pair, key=lambda c: c.created_at)
        newest.status = "DUPLICATE"
        await invalidate(db, newest.id, "The customer profile is a duplicate")
    await audit(db, request, user, "DUPLICATE_DECISION", flag, new={"status": flag.status}, reason=body.reason)
    await db.commit()
    return ok({"id": str(flag.id), "status": flag.status})


@router.get("/customers/{customer_id}")
async def get_customer(customer_id: uuid.UUID, _: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return ok(await _detail(db, await load(db, scope, customer_id)))


@router.patch("/customers/{customer_id}")
async def update_customer(customer_id: uuid.UUID, body: CustomerEdit, request: Request, user: CurrentUser = Depends(require_permission(M, "update")),
                          scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-015: a sensitive edit keeps the reviewed profile, asks for a new review and stops pending approvals. Signed agreements stay as signed."""
    c = await load(db, scope, customer_id, lock=True)
    check_version(body.row_version, c.row_version)
    if c.status == "DUPLICATE":
        raise conflict("DUPLICATE_PROFILE", "This profile is closed as a duplicate", "ប្រវត្តិរូបនេះត្រូវបានបិទដោយសារស្ទួន")
    sent = body.model_dump(exclude_unset=True, exclude={"row_version"})
    number = sent.pop("id_number", None)
    changed = [k for k, v in sent.items() if getattr(c, k) != v]
    if number and identity.matching_hash(number) != c.id_number_hash:
        changed.append("id_number")
    if not changed:
        return ok(await _detail(db, c))
    db.add(CustomerRevision(customer_id=c.id, version=c.row_version, changed_fields=changed, created_by=user.id,
                            snapshot={**summary(c), "date_of_birth": str(c.date_of_birth), "address": c.address, "id_number_encrypted": c.id_number_encrypted}))
    for name, value in sent.items():
        setattr(c, name, value)
    if "id_number" in changed:
        _set_identifier(c, number)
        await _flag_duplicates(db, c, user.id)
    if any(k in SENSITIVE for k in changed):
        c.status, c.verified_at, c.verified_by = "UNVERIFIED", None, None
        await invalidate(db, c.id, "The customer's reviewed details changed")
    c.row_version += 1
    await audit(db, request, user, "UPDATE", c, new={"changed": changed})
    await db.commit()
    return ok(await _detail(db, await load(db, scope, c.id)))


@router.post("/customers/{customer_id}/verify")
async def verify_customer(customer_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_approver(M)), scope: Scope = Depends(get_scope),
                          db: AsyncSession = Depends(get_db)):
    c = await load(db, scope, customer_id, lock=True)
    if c.status != "UNVERIFIED":
        raise conflict("INVALID_STATUS_TRANSITION", f"The customer is {c.status}", "ស្ថានភាពអតិថិជនមិនអនុញ្ញាត")
    await assert_independent(db, user, c.created_by)
    tasks = await _tasks(db, c)
    if tasks:
        raise unprocessable("VERIFICATION_INCOMPLETE", "Missing: " + ", ".join(t["message"] for t in tasks), "ព័ត៌មានផ្ទៀងផ្ទាត់មិនទាន់គ្រប់គ្រាន់", tasks)
    c.status, c.verified_at, c.verified_by = "VERIFIED", now(), user.id
    await audit(db, request, user, "VERIFY", c)
    await db.commit()
    return ok(await _detail(db, c))


@router.post("/customers/{customer_id}/reveal")
async def reveal_identifier(customer_id: uuid.UUID, body: Reason, request: Request, user: CurrentUser = Depends(require_permission(M, "process")),
                            scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-013: the full identifier, with the purpose on record."""
    c = await load(db, scope, customer_id)
    await audit(db, request, user, "REVEAL_IDENTIFIER", c, reason=body.reason)
    await db.commit()
    return ok({"id_type": c.id_type, "id_number": identity.decrypt(c.id_number_encrypted) if c.id_number_encrypted else None})


@router.get("/customers/{customer_id}/history")
async def customer_history(customer_id: uuid.UUID, user: CurrentUser = Depends(require_permission(M, "view")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-016: agreements and payments in the branches this person may see."""
    c = await load(db, scope, customer_id)
    everywhere = Scope(user, scope.branches, None)
    contracts = (await db.execute(everywhere.where(select(Contract, Arrear).outerjoin(Arrear, Arrear.contract_id == Contract.id).where(Contract.customer_id == c.id)
                                                   .order_by(Contract.created_at.desc()), Contract.branch_id))).all()
    payments = (await db.execute(everywhere.where(select(Payment).join(Contract, Contract.id == Payment.contract_id).where(Contract.customer_id == c.id)
                                                  .order_by(Payment.created_at.desc()).limit(100), Payment.branch_id))).scalars().all()
    revisions = (await db.execute(select(CustomerRevision).where(CustomerRevision.customer_id == c.id).order_by(CustomerRevision.version.desc()))).scalars().all()
    return ok({"contracts": [{"id": str(k.id), "contract_no": k.contract_no, "currency": k.currency, "status": k.status, "principal": text(k.principal, k.currency),
                              "days_past_due": a.days_past_due if a else 0, "total_outstanding": text(a.total_outstanding if a else 0, k.currency)} for k, a in contracts],
               "payments": [{"id": str(p.id), "reference": p.reference, "amount": text(p.amount, p.currency), "currency": p.currency, "method": p.method, "status": p.status,
                             "business_date": p.business_date.isoformat()} for p in payments],
               "revisions": [{"version": r.version, "changed_fields": r.changed_fields, "created_at": r.created_at.isoformat()} for r in revisions]})


# ------------------------------------------------------------------------------------------------ contacts
@router.post("/customers/{customer_id}/contacts", status_code=201)
async def add_contact(customer_id: uuid.UUID, body: ContactIn, request: Request, user: CurrentUser = Depends(require_permission(M, "update")),
                      scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-010: a new number starts unverified, also when it replaces a verified one."""
    c = await load(db, scope, customer_id, lock=True)
    if any(k.is_active and k.value == body.value for k in c.contacts):
        raise conflict("DUPLICATE_CONTACT", "This number is already on the profile", "លេខនេះមានរួចហើយ")
    if body.make_primary:
        for k in c.contacts:
            k.is_primary = False
    contact = CustomerContact(customer_id=c.id, value=body.value, is_primary=body.make_primary, created_by=user.id)
    db.add(contact)
    await db.flush()
    await audit(db, request, user, "ADD_CONTACT", c)
    await db.commit()
    return ok(_contact(contact))


@router.post("/contacts/{contact_id}/confirm")
async def confirm_contact(contact_id: uuid.UUID, body: ConfirmIn, request: Request, user: CurrentUser = Depends(require_permission(M, "update")),
                          scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-CUS-02: who checked the number, how, for what, and whether the customer agreed."""
    contact = await locked(db, CustomerContact, contact_id, "Contact")
    await load(db, scope, contact.customer_id)
    contact.verified_at, contact.verified_by, contact.verify_method = contact.verified_at or now(), user.id, body.method
    contact.purpose, contact.consent = body.purpose, body.consent
    db.add(ConsentHistory(contact_id=contact.id, consent=body.consent, purpose=body.purpose, method=body.method, created_by=user.id))
    await audit(db, request, user, "CONFIRM_CONTACT", contact, new={"method": body.method, "consent": body.consent})
    await db.commit()
    return ok(_contact(contact))


# ------------------------------------------------------------------------------------------------ documents
@router.post("/customers/{customer_id}/documents", status_code=201)
async def upload_document(customer_id: uuid.UUID, request: Request, kind: str = Form(...), source_date: Optional[date] = Form(None), file: UploadFile = File(...),
                          user: CurrentUser = Depends(require_permission(M, "update")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-012: JPEG, PNG or PDF, judged by the content and not by the name, then quarantine."""
    c = await load(db, scope, customer_id)
    if kind not in DOCUMENT_KINDS:
        raise unprocessable("DOCUMENT_KIND", "Unknown document type", "ប្រភេទឯកសារមិនស្គាល់")
    data = await file.read(10 * 1024 * 1024 + 1)
    content_type = next((t for head, t in FILE_TYPES.items() if data.startswith(head)), None)
    if not content_type or len(data) > 10 * 1024 * 1024:
        raise unprocessable("DOCUMENT_FILE", "Send a JPEG, PNG or PDF file up to 10 MB", "សូមផ្ញើឯកសារ JPEG, PNG ឬ PDF មិនលើសពី 10 MB")
    key = f"identity/{c.id}/{uuid.uuid4()}"
    document = CustomerDocument(customer_id=c.id, kind=kind, object_key=key, storage_backend=await store_object(key, data, content_type), file_name=(file.filename or "file")[-200:],
                                content_type=content_type, size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), source_date=source_date, created_by=user.id)
    db.add(document)
    await db.flush()
    await audit(db, request, user, "UPLOAD", document, new={"kind": kind})
    await db.commit()
    return ok(_document(document))


@router.get("/customers/documents/quarantine")
async def quarantine(_: CurrentUser = Depends(require_permission(M, "approve")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(scope.where(select(CustomerDocument, Customer).join(Customer, Customer.id == CustomerDocument.customer_id)
                                         .where(CustomerDocument.status == "QUARANTINED").order_by(CustomerDocument.created_at), Customer.branch_id))).all()
    return ok([{**_document(d), "customer_id": str(c.id), "customer_no": c.customer_no, "name_en": c.name_en, "name_km": c.name_km} for d, c in rows])


@router.get("/documents/{document_id}/file")
async def open_document(document_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission(M, "process")), scope: Scope = Depends(get_scope),
                        db: AsyncSession = Depends(get_db)):
    """NFR-017: no link that could be passed on; every opening checks the grant again and is recorded."""
    document = await locked(db, CustomerDocument, document_id, "Document")
    await load(db, scope, document.customer_id)
    data = await load_object(document.object_key, document.storage_backend)
    if data is None:
        raise conflict("FILE_MISSING", "The stored file cannot be read", "មិនអាចអានឯកសារបានទេ")
    await audit(db, request, user, "OPEN_DOCUMENT", document)
    await db.commit()
    return Response(data, media_type=document.content_type, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"})


@router.post("/documents/{document_id}/review")
async def review_document(document_id: uuid.UUID, body: Reason, request: Request, accept: bool, user: CurrentUser = Depends(require_approver(M)),
                          scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-CUS-03"""
    document = await locked(db, CustomerDocument, document_id, "Document")
    await load(db, scope, document.customer_id)
    if document.status != "QUARANTINED":
        raise conflict("ALREADY_REVIEWED", "Already reviewed", "បានពិនិត្យរួចហើយ")
    await assert_independent(db, user, document.created_by)
    document.status, document.review_note, document.reviewed_by, document.reviewed_at = "ACCEPTED" if accept else "REJECTED", body.reason, user.id, now()
    await audit(db, request, user, document.status, document, reason=body.reason)
    await db.commit()
    return ok(_document(document))


# ------------------------------------------------------------------------------------------------ guarantors
class GuarantorIn(Body):
    application_id: uuid.UUID
    person_id: uuid.UUID
    scope: str = Field(..., min_length=10, max_length=1000)


@router.post("/guarantors", status_code=201)
async def link_guarantor(body: GuarantorIn, request: Request, user: CurrentUser = Depends(require_permission("applications", "update")), scope: Scope = Depends(get_scope),
                         db: AsyncSession = Depends(get_db)):
    """API-CUS-04, FR-014: another verified person, with the scope in words."""
    application = await locked(db, Application, body.application_id, "Application")
    scope.check(application.branch_id, "Application")
    person = await load(db, scope, body.person_id)
    if application.status not in ("DRAFT", "CHANGES_REQUESTED"):
        raise conflict("APPLICATION_LOCKED", "The application is not open for changes", "ពាក្យសុំនេះមិនអាចកែប្រែបានទេ")
    borrower = await db.get(Customer, application.customer_id)
    if person.id == borrower.id or (person.id_number_hash and person.id_number_hash == borrower.id_number_hash):
        raise unprocessable("SAME_PERSON", "The guarantor must be another person", "អ្នកធានាត្រូវតែជាបុគ្គលផ្សេង")
    if person.status != "VERIFIED":
        raise unprocessable("GUARANTOR_UNVERIFIED", "Verify the guarantor's identity first", "សូមផ្ទៀងផ្ទាត់អត្តសញ្ញាណអ្នកធានាជាមុនសិន")
    if await db.scalar(select(Guarantor.id).where(Guarantor.application_id == application.id, Guarantor.person_id == person.id)):
        raise conflict("DUPLICATE_GUARANTOR", "Already linked", "បានភ្ជាប់រួចហើយ")
    guarantor = Guarantor(**body.model_dump(), created_by=user.id)
    db.add(guarantor)
    await db.flush()
    await audit(db, request, user, "LINK_GUARANTOR", application, new={"person_id": person.id})
    await db.commit()
    return ok({"id": str(guarantor.id), "person_id": str(person.id), "name_en": person.name_en, "scope": guarantor.scope})
