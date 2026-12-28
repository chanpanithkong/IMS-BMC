"""SRS section 23, phase 1. The test names carry the TS and AT numbers."""
import asyncio
from decimal import Decimal as D
import json
import time
import uuid
import pytest
from sqlalchemy import select, text, update

from app.core.database import AsyncSessionLocal
from app.services import clock, khqr
from tests.conftest import POSTGRES
from tests.flow import JPEG, PASSWORDS

pytestmark = pytest.mark.asyncio


async def sql(statement):
    async with AsyncSessionLocal() as db:
        result = await db.execute(statement)
        await db.commit()
        return result


# ============================================================================================ ORG
async def test_every_route_needs_a_session_and_a_permission(shop):
    for path in ("/branches", "/customers", "/products", "/plans", "/quotes", "/applications", "/contracts", "/payments", "/credits", "/arrears", "/shifts", "/ledger-entries", "/reports", "/dues"):
        assert (await shop.call(None, "GET", path)).status_code == 401, path
    for who, path in (("sales", "/payments"), ("cashier", "/products"), ("inventory", "/customers"), ("cashier", "/ledger-entries"), ("collector", "/reports"), ("admin", "/customers"), ("admin", "/contracts"), ("sales", "/arrears")):
        assert (await shop.call(who, "GET", path)).status_code == 403, (who, path)
    log = await shop.get("admin", "/audit-logs?entity_type=Access")
    assert any(x["action"] == "DENIED" and x["reason"] == "customers.view" for x in log)


async def test_ts001_branch_code_is_unique(shop):
    body = {"code": "PP01", "name_en": "Again", "name_km": "ម្តងទៀត", "address": "Street 1", "phone": "012345678"}
    assert (await shop.post("owner", "/branches", body, 409))["code"] == "DUPLICATE_BRANCH_CODE"
    assert (await shop.post("owner", "/branches", {**body, "code": "KP01", "surprise": 1}, 422))["code"] == "ERR_VALIDATION_FAILED"


async def test_ts002_new_beneficiary_stops_khqr_until_reviewed(shop):
    c = await shop.active()
    branch = await shop.branch()
    new = {"branch_id": branch["id"], "currency": "USD", "bank_name": "Sandbox Bank", "account_name": "LOTUS RETAIL TEST", "account_no": "000 000 777", "khqr_id": "lotus_pp01_usd@sandbox"}
    a = await shop.post("accountant", "/receiving-accounts", new, 201)
    assert a["account_no"] == "****0777" or a["account_no"].endswith("777")
    assert (await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "10"}, 409))["code"] == "BENEFICIARY_UNDER_REVIEW"
    await shop.post("finance", f"/receiving-accounts/{a['id']}/approve", {"reason": "Bank letter checked"}, 200)
    await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "10"}, 201)


async def test_ts002_a_cashier_sees_only_the_own_branch(shop):
    c = await shop.active()
    assert (await shop.call("cashier.sr", "GET", f"/contracts/{c['id']}")).status_code == 404
    assert (await shop.call("cashier.sr", "GET", f"/contracts/{c['id']}/pdf")).status_code == 404
    assert (await shop.call("cashier.sr", "GET", f"/customers/{c['customer_id']}")).status_code == 404
    pp01 = (await shop.branch())["id"]
    for path in ("/contracts", "/payments", "/customers", "/dues"):
        r = await shop.call("cashier.sr", "GET", path, 200, headers={"X-Branch-Id": pp01})  # a forged branch header changes nothing
        assert r.json()["meta"]["total"] == 0, path


async def test_ts003_two_accounts_of_one_person_cannot_approve_each_other(shop):
    users = {u["username"]: u for u in await shop.get("admin", "/users")}
    a = await shop.application()
    a = await shop.post("sales", f"/applications/{a['id']}/submit")
    for name in ("sales", "reviewer"):
        await shop.call("admin", "PATCH", f"/users/{users[name]['id']}", 200, json={"national_id": "010203040"})
    body = {"outcome": "APPROVED", "reason": "Looks good", "row_version": a["row_version"]}
    assert (await shop.post("reviewer", f"/applications/{a['id']}/decide", body, 403))["code"] == "SELF_APPROVAL"
    await shop.call("admin", "PATCH", f"/users/{users['reviewer']['id']}", 200, json={"national_id": "990203040"})
    assert (await shop.post("reviewer", f"/applications/{a['id']}/decide", body))["status"] == "APPROVED"


async def test_ts003_a_device_belongs_to_one_desk(shop):
    s = await shop.drawer()
    await shop.count(s)
    for other in await shop.get("cashier", "/shifts?status=OPEN&mine=true"):
        await shop.count(other)
    desks = {t["code"]: t for t in await shop.get("admin", "/terminals") if t["branch_code"] == "PP01"}
    await shop.post("admin", f"/terminals/{desks['DESK-2']['id']}/pair", {"device_label": "Test browser", "device_ref": shop.device}, 200)
    desks = {t["code"]: t for t in await shop.get("admin", "/terminals") if t["branch_code"] == "PP01"}
    assert desks["DESK-2"]["this_device"] and not desks["DESK-1"]["device_label"]
    assert (await shop.post("cashier", "/shifts", {"terminal_id": desks["DESK-1"]["id"], "currency": "USD", "opening_float": "1"}, 409))["code"] == "DEVICE_NOT_PAIRED"
    await shop.post("admin", f"/terminals/{desks['DESK-1']['id']}/pair", {"device_label": "Test browser", "device_ref": shop.device}, 200)


async def test_ts004_suspended_branch_still_collects(shop):
    c, branch = await shop.active(), await shop.branch()
    ready = await shop.quote(await shop.customer())
    await shop.post("sales", f"/quotes/{ready['id']}/confirm")
    await shop.post("owner", f"/branches/{branch['id']}/suspend", {"reason": "Stock count"}, 200)
    try:
        assert (await shop.post("sales", "/applications", {"quote_id": ready["id"]}, 409))["code"] == "BRANCH_SUSPENDED"
        await shop.cash(c, "10", expect=201)
        assert (await shop.call("manager", "GET", f"/contracts/{c['id']}/pdf")).status_code == 200
    finally:
        await shop.post("owner", f"/branches/{branch['id']}/activate", {"reason": "Done"}, 200)


async def test_ts004_offboarding_ends_access_and_moves_cases(shop):
    roles = {r["code"]: r["id"] for r in await shop.get("admin", "/roles")}
    made = {}
    for name in ("temp1", "temp2"):
        made[name] = await shop.post("admin", "/users", {"username": name, "email": f"{name}@example.com", "password": "Temp@2026!x", "full_name_en": name, "phone": "012999999", "role_id": roles["CREDIT_REVIEWER"],
                                                         "branch_id": (await shop.branch())["id"]}, 201)
    first = await shop.post(None, "/auth/login", {"username": "temp1", "password": "Temp@2026!x"})
    shop.tokens["temp1"] = (await shop.post(None, "/auth/login/new-password", {"change_token": first["change_token"], "new_password": "Other@2026!x"}))["access_token"]
    await shop.get("temp1", "/applications")
    a = await shop.post("sales", f"/applications/{(await shop.application())['id']}/submit")
    await shop.post("reviewer", f"/applications/{a['id']}/assign", {"reviewer_id": made["temp1"]["id"]}, 200)
    path = f"/members/{made['temp1']['id']}/offboard"
    assert (await shop.post("owner", path, {"reason": "Left the company"}, 422))["code"] == "REASSIGN_REQUIRED"
    assert (await shop.post("owner", path, {"reason": "Left the company", "reassign_to": made["temp2"]["id"]}))["reassigned"] == 1
    assert (await shop.call("temp1", "GET", "/applications")).status_code == 401
    assert (await shop.get("reviewer", f"/applications/{a['id']}"))["reviewer_id"] == made["temp2"]["id"]


async def test_nobody_grants_themselves_a_branch(shop):
    users = {u["username"]: u for u in await shop.get("admin", "/users")}
    assert (await shop.post("owner", "/grants", {"user_id": users["owner"]["id"]}, 403))["code"] == "SELF_APPROVAL"
    ends = await shop.post("owner", "/grants", {"user_id": users["cashier"]["id"], "branch_id": (await shop.branch("SR01"))["id"], "starts_on": shop.day(5)}, 201)
    assert ends["status"] == "PLANNED"
    assert len(await shop.get("cashier", "/settings/branches")) == 1  # it has not started
    await shop.post("owner", f"/grants/{ends['id']}/revoke", {"reason": "Not needed"}, 200)


async def test_approvals_need_two_step_sign_in(shop, monkeypatch):
    from app.core.config import get_settings
    a = await shop.post("sales", f"/applications/{(await shop.application())['id']}/submit")
    await shop.get("reviewer", "/applications")
    monkeypatch.setattr(get_settings(), "ALLOW_DEMO_LOGINS", False)
    assert (await shop.post("reviewer", f"/applications/{a['id']}/decide", {"outcome": "APPROVED", "reason": "Looks good", "row_version": a["row_version"]}, 403))["code"] == "MFA_REQUIRED"


# ============================================================================================ CUS
async def test_ts005_both_spellings_and_new_numbers(shop):
    tag = uuid.uuid4().hex[:6]
    c = await shop.customer(name_en=f"Sok Mean {tag}", name_km=f"សុខ មាន {tag}")
    for q in (f"Sok Mean {tag}", f"សុខ មាន {tag}"):
        r = await shop.call("sales", "GET", "/customers", 200, params={"q": q})
        assert [x["id"] for x in r.json()["data"]] == [c["id"]]
    k = await shop.post("sales", f"/customers/{c['id']}/contacts", {"value": "098765432"}, 201)
    assert k["verified_at"] is None and k["is_primary"]


async def test_ts006_duplicates_are_flagged_and_never_merged(shop):
    one = await shop.customer(verified=False, phone="011222333", id_number="555 666 777")
    two = await shop.customer(verified=False, phone="011222333")
    assert [w["code"] for w in two["warnings"]] == ["SHARED_PHONE"] and "DUPLICATE" not in [t["code"] for t in two["tasks"]]
    three = await shop.customer(verified=False, id_number="555-666-777")
    assert {"code": "SAME_IDENTIFIER", "customer_no": one["customer_no"]} in three["warnings"]
    assert "DUPLICATE" in [t["code"] for t in three["tasks"]]
    flag = next(f for f in await shop.get("reviewer", "/customers/duplicates") if three["customer_no"] in [x["customer_no"] for x in f["customers"]])
    await shop.post("reviewer", f"/customers/duplicates/{flag['id']}/resolve?same_person=true", {"reason": "Same photo"}, 200)
    assert (await shop.get("sales", f"/customers/{three['id']}"))["status"] == "DUPLICATE" and (await shop.get("sales", f"/customers/{one['id']}"))["status"] == "UNVERIFIED"


async def test_ts006_an_unreadable_file_prevents_verification(shop):
    c = await shop.customer(verified=False)
    await shop.post("sales", f"/contacts/{c['contacts'][0]['id']}/confirm", {"method": "IN_PERSON", "purpose": "Reminders", "consent": True})
    r = await shop.call("sales", "POST", f"/customers/{c['id']}/documents", 422, data={"kind": "NATIONAL_ID"}, files={"file": ("id.jpg", b"MZ-a-program", "image/jpeg")})
    assert r.json()["error"]["code"] == "DOCUMENT_FILE"
    d = (await shop.call("sales", "POST", f"/customers/{c['id']}/documents", 201, data={"kind": "NATIONAL_ID"}, files={"file": ("id.jpg", JPEG, "image/jpeg")})).json()["data"]
    assert "ID_REVIEW" in [t["code"] for t in (await shop.post("reviewer", f"/customers/{c['id']}/verify", {}, 422))["details"]]
    await shop.post("reviewer", f"/documents/{d['id']}/review?accept=false", {"reason": "Unreadable"})
    assert [t["code"] for t in (await shop.post("reviewer", f"/customers/{c['id']}/verify", {}, 422))["details"]] == ["ID_DOCUMENT"]


async def test_ts007_masked_identifier_and_recorded_reveal(shop):
    c = await shop.customer(verified=False, id_number="123456789")
    raw = (await shop.call("cashier", "GET", f"/customers/{c['id']}", 200)).text
    assert "****6789" in raw and "123456789" not in raw and "encrypted" not in raw
    await shop.post("cashier", f"/customers/{c['id']}/reveal", {"reason": "Curious"}, 403)
    assert (await shop.post("reviewer", f"/customers/{c['id']}/reveal", {"reason": "Compare with the card"}))["id_number"] == "123456789"
    log = await shop.get("admin", "/audit-logs?entity_type=Customer")
    assert any(x["action"] == "REVEAL_IDENTIFIER" and x["entity_id"] == c["id"] and x["reason"] == "Compare with the card" for x in log)
    async with AsyncSessionLocal() as db:
        assert "123456789" not in str((await db.execute(text("SELECT * FROM customers"))).all())


async def test_ts007_an_emergency_contact_is_no_guarantor(shop):
    plan = await shop.charge_plan("ZERO", "0", "NONE", requires_guarantor=True)
    c = await shop.customer(emergency_name="Aunt", emergency_phone="011000111")
    a = await shop.application(c, plan=plan)
    assert "GUARANTOR" in [t["code"] for t in a["missing"]]
    assert (await shop.post("sales", "/guarantors", {"application_id": a["id"], "person_id": c["id"], "scope": "Pays when the customer does not"}, 422))["code"] == "SAME_PERSON"
    stranger = await shop.customer(verified=False)
    assert (await shop.post("sales", "/guarantors", {"application_id": a["id"], "person_id": stranger["id"], "scope": "Pays when the customer does not"}, 422))["code"] == "GUARANTOR_UNVERIFIED"
    await shop.post("sales", "/guarantors", {"application_id": a["id"], "person_id": (await shop.customer())["id"], "scope": "Pays when the customer does not"}, 201)
    k = await shop.post("manager", "/contracts", {"application_id": (await shop.approve(a))["id"]})
    r = await shop.post("manager", f"/contracts/{k['id']}/sign", {"digest": k["digest"], "signatures": [{"party": "CUSTOMER", "signer_name": "AA", "method": "WET_INK", "evidence_ref": "Folder"},
                                                                                                      {"party": "MERCHANT", "signer_name": "BB", "method": "WET_INK", "evidence_ref": "Folder"}]}, 422)
    assert r["code"] == "SIGNATURES_MISSING"
    assert (await shop.sign(k))["status"] == "SIGNED"


async def test_ts008_a_corrected_identifier_stops_the_approval_but_not_the_agreement(shop):
    c = await shop.customer()
    signed = await shop.signed(customer=c)
    a = await shop.approve(await shop.application(c))
    now = await shop.get("sales", f"/customers/{c['id']}")
    after = (await shop.call("sales", "PATCH", f"/customers/{c['id']}", 200, json={"row_version": now["row_version"], "id_number": f"9{uuid.uuid4().int % 10**8:08d}"})).json()["data"]
    assert after["status"] == "UNVERIFIED"
    assert (await shop.get("sales", f"/applications/{a['id']}"))["status"] == "CHANGES_REQUESTED"
    kept = await shop.contract(signed)
    assert kept["status"] == "SIGNED" and kept["digest"] == signed["digest"] and kept["terms"] == signed["terms"]
    assert (await shop.call("sales", "PATCH", f"/customers/{c['id']}", 412, json={"row_version": 1, "address": "Elsewhere"})).json()["error"]["code"] == "STALE_VERSION"
    assert (await shop.get("sales", f"/customers/{c['id']}/history"))["revisions"][0]["changed_fields"] == ["id_number"]


# ============================================================================================ SKU
async def test_ts009_inactive_products_and_equal_serials(shop):
    p = await shop.post("inventory", "/products", {"sku": f"X-{uuid.uuid4().hex[:6].upper()}", "name_en": "Fan", "category": "Appliances"}, 201)
    price = await shop.post("owner", "/price-versions", {"product_id": p["id"], "currency": "USD", "amount": "50"}, 201)
    assert (await shop.post("owner", f"/price-versions/{price['id']}/approve", {}, 403))["code"] == "SELF_APPROVAL"
    await shop.post("finance", f"/price-versions/{price['id']}/approve")
    body = {"product_id": p["id"], "plan_version_id": await shop.plan(), "currency": "USD", "deposit": "20", "term_count": 3, "first_due_date": shop.day(5)}
    assert (await shop.post("sales", "/quotes", body, 422))["code"] == "PRODUCT_NOT_ACTIVE"
    await shop.post("inventory", f"/products/{p['id']}/publish")
    await shop.post("sales", "/quotes", body, 201)
    await shop.post("inventory", "/assets", {"product_id": p["id"], "serial": f"ab-{p['sku']}"}, 201)
    assert (await shop.post("inventory", "/assets", {"product_id": p["id"], "serial": f"AB {p['sku'].lower()}"}, 409))["code"] == "DUPLICATE_SERIAL"


async def test_ts010_price_basis_and_availability(shop):
    p = await shop.product()
    assert p["prices"][0]["amount"] == "1050.00" and p["prices"][0]["discount"] == "50.00" and p["prices"][0]["net"] == "1000.00"
    new = await shop.post("inventory", "/products", {"sku": f"Y-{uuid.uuid4().hex[:6].upper()}", "name_en": "Lamp", "category": "Appliances"}, 201)
    price = await shop.post("owner", "/price-versions", {"product_id": new["id"], "currency": "USD", "amount": "100"})
    await shop.post("finance", f"/price-versions/{price['id']}/approve")
    await shop.post("inventory", f"/products/{new['id']}/publish")
    units = [await shop.post("inventory", "/assets", {"product_id": new["id"], "serial": f"{new['sku']}-{i}"}) for i in range(5)]
    await shop.post("inventory", f"/assets/{units[0]['id']}/state", {"status": "DAMAGED", "reason": "Broken glass"})
    c = await shop.customer(verified=False)
    for u in units[1:3]:
        await shop.quote(c, unit=u, deposit="20", term=3)
    assert (await shop.product(new["sku"]))["available"] == 2
    assert (await shop.post("inventory", f"/assets/{units[1]['id']}/state", {"status": "AVAILABLE", "reason": "Take it back"}, 409))["code"] == "ASSET_IN_USE"


async def test_ts011_one_hold_and_expiry(shop):
    from app.services.holds import sweep_expired
    unit = await shop.unit()
    a, b = await shop.customer(verified=False), await shop.customer(verified=False)
    await shop.quote(a, unit=unit)
    assert (await shop.call("sales", "POST", "/quotes", 409, json={"customer_id": b["id"], "product_id": unit["product_id"], "asset_id": unit["id"], "plan_version_id": await shop.plan(), "currency": "USD", "deposit": "200",
                                                                   "term_count": 8, "first_due_date": shop.day(5)})).json()["error"]["code"] == "ASSET_UNAVAILABLE"
    k = await shop.signed()
    clock.travel(minutes=31)
    for _ in range(2):  # the cleanup may run again
        async with AsyncSessionLocal() as db:
            await sweep_expired(db)
    assert (await shop.contract(k))["status"] == "SIGNED"
    rows = {x["id"]: x["status"] for x in (await shop.call("sales", "GET", "/assets?page_size=100&q=TST", 200)).json()["data"]}
    assert rows.get(unit["id"], "AVAILABLE") == "AVAILABLE"
    async with AsyncSessionLocal() as db:
        from app.models.products import Asset
        assert (await db.scalar(select(Asset.status).where(Asset.serial == k["serial"]))) == "CONTRACTED"


async def test_ts012_substitution_and_the_same_serial(shop):
    c = await shop.customer()
    a = await shop.approve(await shop.application(c))
    q = await shop.quote(c, replaces_id=a["quote"]["id"])
    after = await shop.get("sales", f"/applications/{a['id']}")
    assert after["status"] == "CHANGES_REQUESTED" and after["quote"]["status"] == "SUPERSEDED"
    assert (await shop.post("manager", "/contracts", {"application_id": a["id"]}, 409))["code"] == "NOT_APPROVED"
    await shop.post("sales", f"/quotes/{q['id']}/confirm")
    a = (await shop.call("sales", "PATCH", f"/applications/{a['id']}", 200, json={"row_version": after["row_version"], "quote_id": q["id"]})).json()["data"]
    k = await shop.sign(await shop.post("manager", "/contracts", {"application_id": (await shop.approve(a))["id"]}))
    assert (await shop.post("inventory", "/deliveries", {"contract_id": k["id"], "serial": "LPA1-00001", "condition": "NEW"}, 422))["code"] == "SERIAL_MISMATCH"
    await shop.cash(k, "200", purpose="DEPOSIT")
    done = await shop.deliver(k)
    assert done["delivery"]["serial"] == done["terms"]["goods"]["serial"] == q["serial"]


# ============================================================================================ PLN
async def test_ts013_a_draft_does_not_replace_the_active_version(shop):
    plan = next(p for p in await shop.get("finance", "/plans") if p["code"] == "ZERO-WEEK")
    draft = await shop.post("finance", "/plan-versions", {"plan_id": plan["id"], "method": "ZERO", "rate_unit": "NONE", "frequency": "WEEKLY", "tenors": [4], "effective_from": shop.day(0)}, 201)
    now = next(p for p in await shop.get("finance", "/plans") if p["code"] == "ZERO-WEEK")["versions"]
    assert [v["version"] for v in now if v["sellable"]] == [1]
    assert (await shop.post("finance", f"/plan-versions/{draft['id']}/approve", {"reason": "My own"}, 403))["code"] == "SELF_APPROVAL"
    k = await shop.customer(verified=False)
    r = await shop.call("sales", "POST", "/quotes/price", 422, json={"product_id": (await shop.product("MOTO-125"))["id"], "plan_version_id": await shop.plan("ZERO-KHR"), "currency": "KHR", "deposit": "2000000.50", "term_count": 8, "first_due_date": shop.day(5)})
    assert r.json()["error"]["code"] == "INVALID_AMOUNT" and k


async def test_ts014_deposit_shortfall_and_terms(shop):
    body = {"product_id": (await shop.product())["id"], "plan_version_id": await shop.plan(), "currency": "USD", "deposit": "150", "term_count": 8, "first_due_date": shop.day(5)}
    e = await shop.post("sales", "/quotes/price", body, 422)
    assert e["code"] == "DEPOSIT_TOO_LOW" and e["details"][0]["shortfall"] == "50.00"
    assert (await shop.post("sales", "/quotes/price", {**body, "deposit": "200", "term_count": 13}, 422))["code"] == "INVALID_TENOR"
    assert (await shop.post("sales", "/quotes/price", {**body, "deposit": "2000"}, 422))["code"] == "DEPOSIT_TOO_HIGH"


async def test_ts015_rate_units_disclosure_and_the_switch(shop):
    await shop.policy(False)
    p = await shop.post("finance", "/plans", {"code": f"F-{uuid.uuid4().hex[:5].upper()}", "name_en": "Flat", "currency": "USD"})
    body = {"plan_id": p["id"], "method": "FLAT", "rate": "0.06", "tenors": [8], "effective_from": shop.day(0)}
    assert (await shop.post("finance", "/plan-versions", {**body, "rate_unit": "PER_PERIOD"}, 422))["code"] == "RATE_UNIT"
    v = await shop.post("finance", "/plan-versions", {**body, "rate_unit": "TOTAL_TERM"}, 201)
    assert (await shop.post("owner", f"/plan-versions/{v['id']}/approve", {"reason": "Go on"}, 409))["code"] == "CHARGE_PLANS_DISABLED"
    await shop.policy(True)
    await shop.post("owner", f"/plan-versions/{v['id']}/approve", {"reason": "Go on"}, 200)
    q = await shop.post("sales", "/quotes/price", {"product_id": (await shop.product())["id"], "plan_version_id": v["id"], "currency": "USD", "deposit": "200", "term_count": 8, "first_due_date": shop.day(5)})
    assert (q["principal"], q["charge_total"], q["total_payable"]) == ("800.00", "48.00", "1048.00")
    assert sum(D(r["payment"]) for r in q["rows"]) + D(q["deposit"]) == D(q["total_payable"])


async def test_ts016_expiry_and_honest_comparison(shop):
    flat, zero = await shop.charge_plan(), await shop.plan()
    base = {"product_id": (await shop.product())["id"], "currency": "USD", "deposit": "200", "term_count": 8, "first_due_date": shop.day(5)}
    offers = await shop.post("sales", "/quotes/compare", {**base, "plan_version_ids": [flat, zero]})
    assert [o["lowest_total"] for o in offers] == [False, True]
    await shop.post("sales", "/quotes/compare", {**base, "plan_version_ids": [flat] * 4}, 422)
    a = await shop.approve(await shop.application())
    k = await shop.post("manager", "/contracts", {"application_id": a["id"]})
    clock.travel(hours=73)
    r = await shop.post("manager", f"/contracts/{k['id']}/sign", {"digest": k["digest"], "signatures": [{"party": p[0], "signer_name": "AA", "method": "WET_INK", "evidence_ref": "Folder"} for p in k["terms"]["parties"]]}, 409)
    assert r["code"] == "QUOTE_EXPIRED"


# ============================================================================================ APP
async def test_ts017_precise_tasks_and_the_worksheet(shop):
    c = await shop.customer(verified=False)
    q = await shop.quote(c, term=8)
    a = await shop.post("sales", "/applications", {"quote_id": q["id"]}, 201)
    e = await shop.post("sales", f"/applications/{a['id']}/submit", {}, 422)
    assert {t["code"] for t in e["details"]} == {"CUSTOMER", "CONFIRMATION", "DOCUMENT_NATIONAL_ID"}
    assert (await shop.get("sales", f"/applications/{a['id']}"))["status"] == "DRAFT"
    a = (await shop.call("sales", "PATCH", f"/applications/{a['id']}", 200, json={"row_version": a["row_version"], "income": "500", "income_date": shop.day(-3), "commitments": "150", "commitments_date": shop.day(-3)})).json()["data"]
    assert a["worksheet"]["installment"] == "100.00" and a["worksheet"]["left_before_other_expenses"] == "250.00"


async def test_ts018_exposure_and_review_tasks(shop):
    c = await shop.customer()
    first = await shop.active(customer=c)
    await shop.cash(first, "500", advance=True)
    a = await shop.application(c)
    assert a["exposure"]["open_principal"] == "300.00" and a["exposure"]["total"] == "1100.00"
    a = await shop.post("sales", f"/applications/{a['id']}/submit")
    assert a["status"] == "SUBMITTED" and "Declared income" in [t["message"] for t in a["review_tasks"]]


async def test_ts019_limits_and_private_notes(shop):
    unit = await shop.unit("MOTO-125")
    a = await shop.post("sales", f"/applications/{(await shop.application(unit=unit, sku='MOTO-125', deposit='1349'))['id']}/submit")
    assert a["quote"]["principal"] == "1001.00"
    body = {"outcome": "APPROVED", "reason": "Looks good", "row_version": a["row_version"]}
    e = await shop.post("reviewer", f"/applications/{a['id']}/decide", body, 403)
    assert e["code"] == "LIMIT_EXCEEDED" and e["details"]["limit"] == "1000.00"
    back = await shop.post("reviewer", f"/applications/{a['id']}/decide", {**body, "outcome": "CHANGES_REQUESTED", "reason": "Internal: income unclear", "customer_note": "Please bring a salary slip"})
    assert back["status"] == "CHANGES_REQUESTED" and back["invalid_reason"] == "Please bring a salary slip" and back["decisions"][0]["reason"].startswith("Internal")
    a = await shop.post("sales", f"/applications/{a['id']}/submit")
    assert (await shop.post("finance", f"/applications/{a['id']}/decide", {**body, "row_version": a["row_version"]}))["status"] == "APPROVED"


async def test_ts020_changed_terms_and_appeals(shop):
    c = await shop.customer()
    a = await shop.approve(await shop.application(c, term=6))
    q = await shop.quote(c, term=12)
    a = (await shop.call("sales", "PATCH", f"/applications/{a['id']}", 200, json={"row_version": a["row_version"], "quote_id": q["id"]})).json()["data"]
    assert a["status"] == "CHANGES_REQUESTED" and a["revision"] == 2
    b = await shop.post("sales", f"/applications/{(await shop.application())['id']}/submit")
    body = {"outcome": "REJECTED", "reason": "Not enough income", "row_version": b["row_version"]}
    b = await shop.post("reviewer", f"/applications/{b['id']}/decide", body)
    assert (await shop.post("reviewer", f"/applications/{b['id']}/decide", {"outcome": "APPROVED", "reason": "Changed my mind", "row_version": b["row_version"]}, 403))["code"] == "SELF_APPROVAL"
    after = await shop.post("finance", f"/applications/{b['id']}/decide", {"outcome": "APPROVED", "reason": "New evidence", "row_version": b["row_version"]})
    assert [d["outcome"] for d in after["decisions"]] == ["REJECTED", "APPROVED"] and after["decisions"][1]["appeal_of_id"] == after["decisions"][0]["id"]
    with pytest.raises(Exception, match="append-only"):
        await sql(text("UPDATE decisions SET outcome = 'APPROVED'"))


# ============================================================================================ CTR
async def test_ts021_one_agreement_and_no_blanks(shop):
    a = await shop.approve(await shop.application())
    one = await shop.post("manager", "/contracts", {"application_id": a["id"]}, 201)
    two = await shop.post("manager", "/contracts", {"application_id": a["id"]}, 200)
    assert one["contract_no"] == two["contract_no"] and one["contract_no"].startswith("PP01-CTR-")
    assert (await shop.call("manager", "GET", f"/contracts/{one['id']}/pdf")).content.startswith(b"%PDF")
    from app.models.contracts import Contract
    from app.services.digest import digest
    terms = {**one["terms"], "customer": {**one["terms"]["customer"], "address": ""}}
    await sql(update(Contract).where(Contract.id == uuid.UUID(one["id"])).values(terms=terms, digest=digest(terms)))
    k = await shop.contract(one)
    assert (await shop.post("manager", f"/contracts/{k['id']}/sign", {"digest": k["digest"], "signatures": [{"party": "CUSTOMER", "signer_name": "AA", "method": "WET_INK", "evidence_ref": "Folder"}]}, 422))["code"] == "DOCUMENT_BLANKS"


async def test_ts022_changed_amount_and_deposit(shop):
    a = await shop.approve(await shop.application())
    k = await shop.post("manager", "/contracts", {"application_id": a["id"]})
    from app.models.contracts import Contract
    await sql(update(Contract).where(Contract.id == uuid.UUID(k["id"])).values(terms={**k["terms"], "principal": "700.00"}))
    r = await shop.call("manager", "POST", f"/contracts/{k['id']}/sign", 412, json={"digest": k["digest"], "signatures": [{"party": "CUSTOMER", "signer_name": "AA", "method": "WET_INK", "evidence_ref": "Folder"}]})
    assert r.json()["error"]["code"] == "DOCUMENT_CHANGED"
    good = await shop.signed()
    assert (await shop.cash(good, "150", purpose="DEPOSIT", expect=422))["code"] == "DEPOSIT_AMOUNT"
    r = await shop.cash(good, "200", purpose="DEPOSIT")
    assert r["deposit_applied"] == "200.00"
    assert (await shop.cash(good, "200", purpose="DEPOSIT", expect=409))["code"] == "DEPOSIT_PAID"
    assert (await shop.contract(good))["principal"] == "800.00"


async def test_ts023_no_delivery_on_a_waiting_payment_and_no_double_delivery(shop):
    k = await shop.signed()
    await shop.drawer()
    i = await shop.post("cashier", f"/contracts/{k['id']}/khqr", {"amount": "200", "purpose": "DEPOSIT"}, 201)
    d = await shop.post("inventory", "/deliveries", {"contract_id": k["id"], "serial": k["serial"], "condition": "NEW"}, 201)
    path, body = f"/deliveries/{d['delivery']['id']}/confirm", {"recipient_name": "Signer", "acknowledgement_ref": "Paper 1"}
    assert (await shop.post("manager", path, body, 409))["code"] == "DEPOSIT_REQUIRED"
    await shop.post("cashier", "/khqr-sandbox/pay", {"reference": i["reference"]})
    one, two = await shop.post("manager", path, body), await shop.post("manager", path, body)
    assert one["status"] == two["status"] == "ACTIVE" and len(two["dues"]) == 8 and two["position"]["principal_remaining"] == "800.00"
    from app.models.finance import Journal
    async with AsyncSessionLocal() as db:
        assert len((await db.execute(select(Journal).where(Journal.source_type == "DELIVERY", Journal.source_id == k["id"]))).all()) == 1


async def test_ts024_cancellation_opens_a_deposit_case(shop):
    k = await shop.signed()
    await shop.cash(k, "200", purpose="DEPOSIT")
    k = await shop.post("manager", f"/contracts/{k['id']}/cancel", {"reason": "Customer changed plans"})
    case = k["deposit_case"]
    assert k["status"] == "CANCELLED" and case["status"] == "RESOLUTION"
    await shop.post("manager", f"/deposits/{case['id']}/propose", {"disposition": "REFUND", "reason": "Within the terms"})
    await shop.post("finance", f"/deposits/{case['id']}/approve")
    refund = next(r for r in await shop.get("cashier", "/refunds?status=APPROVED") if r["contract_id"] == k["id"])
    assert (await shop.post("cashier", f"/refunds/{refund['id']}/pay", {"method": "CASH"}))["status"] == "PAID"
    assert (await shop.contract(k))["deposit_case"]["status"] == "REFUNDED"


# ============================================================================================ PAY and ALC
async def test_ts029_change_and_one_qr(shop):
    c = await shop.active(plan=await shop.charge_plan())
    r = await shop.cash(c, "106", tendered="110")
    assert r["change"] == "4.00" and r["amount"] == "106.00" and r["row_remaining"] == "0.00"
    assert (await shop.cash(c, "106", tendered="100", expect=422))["code"] == "TENDER_TOO_LOW"
    one, two = [await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "106"}) for _ in range(2)]
    assert one["reference"] == two["reference"] and one["qr_payload"].startswith("000201") and "<svg" in one["qr_svg"]


def signed_event(**over):
    body = json.dumps({"event_id": uuid.uuid4().hex, "transaction_id": uuid.uuid4().hex, "status": "SUCCESS", "settled_at": clock.now().isoformat(), **over}).encode()
    stamp = str(int(time.time()))
    return body, {"X-Timestamp": stamp, "X-Signature": khqr.sign(body, stamp), "Content-Type": "application/json"}


async def waiting(shop, amount="100"):
    c = await shop.active()
    await shop.drawer()
    return c, await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": amount}, 201)


async def test_ts030_signature_currency_and_payee(shop):
    c, i = await waiting(shop)
    good = {"reference": i["reference"], "payee": "lotus_pp01_usd@sandbox", "currency": "USD", "amount": "100.00"}
    body, headers = signed_event(**good)
    assert (await shop.call(None, "POST", "/callbacks/payments", 401, content=body.replace(b"100.00", b"900.00"), headers=headers)).json()["error"]["code"] == "INVALID_SIGNATURE"
    assert (await shop.contract(c))["position"]["principal_remaining"] == "800.00"
    for over, reason in (({"currency": "KHR"}, "CURRENCY_MISMATCH"), ({"payee": "someone@else"}, "PAYEE_MISMATCH"), ({"amount": "99.99"}, "AMOUNT_MISMATCH"), ({"reference": "PP01-QR-0"}, "UNKNOWN_REFERENCE")):
        body, headers = signed_event(**{**good, **over})
        assert (await shop.call(None, "POST", "/callbacks/payments", 200, content=body, headers=headers)).json()["data"]["status"] == "REVIEW"
        newest = (await shop.get("finance", "/gateway-events?status=REVIEW"))[0]
        assert newest["review_reason"] == reason
        if reason == "CURRENCY_MISMATCH":
            assert (await shop.post("accountant", f"/gateway-events/{newest['id']}/reconcile", {"resolution": "POST", "reason": "Take it"}, 422))["code"] == "CURRENCY_MISMATCH"
        await shop.post("accountant", f"/gateway-events/{newest['id']}/reconcile", {"resolution": "RETURNED", "reason": "Sent back by the bank"})
    assert (await shop.contract(c))["position"]["principal_remaining"] == "800.00"


async def test_ts031_a_hundred_callbacks_and_a_poll_are_one_payment(shop):
    c, i = await waiting(shop)
    await shop.post("cashier", "/khqr-sandbox/pay", {"reference": i["reference"], "silent": True})
    from app.models.payments import SandboxTransfer
    async with AsyncSessionLocal() as db:
        t = (await db.execute(select(SandboxTransfer).where(SandboxTransfer.reference == i["reference"]))).scalar_one()
    body, headers = signed_event(event_id="E-" + t.provider_tx, transaction_id=t.provider_tx, reference=i["reference"], payee=t.payee, currency="USD", amount="100.00")
    for _ in range(100):
        await shop.call(None, "POST", "/callbacks/payments", 200, content=body, headers=headers)
    assert (await shop.post("cashier", f"/intents/{i['id']}/refresh"))["status"] == "PAID"
    k = await shop.contract(c)
    assert k["position"]["principal_remaining"] == "700.00" and len([p for p in k["payments"] if p["method"] == "KHQR"]) == 1
    # a second, real payment on the same QR
    assert (await shop.post("cashier", "/khqr-sandbox/pay", {"reference": i["reference"]}))["status"] == "REVIEW"
    assert (await shop.contract(c))["position"]["principal_remaining"] == "700.00"
    event = (await shop.get("accountant", "/gateway-events?status=REVIEW"))[0]
    assert event["review_reason"] == "SECOND_PAYMENT"
    await shop.post("accountant", f"/gateway-events/{event['id']}/reconcile", {"resolution": "POST", "reason": "Customer agrees"})
    assert (await shop.contract(c))["position"]["principal_remaining"] == "600.00"


async def test_ts031_late_message_is_not_a_late_transfer(shop):
    c, i = await waiting(shop)
    before = clock.now().isoformat()
    clock.travel(minutes=20)
    body, headers = signed_event(reference=i["reference"], payee="lotus_pp01_usd@sandbox", currency="USD", amount="100.00", settled_at=before)
    assert (await shop.call(None, "POST", "/callbacks/payments", 200, content=body, headers=headers)).json()["data"]["status"] == "POSTED"
    clock.travel()
    j = await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "50"}, 201)
    assert (await shop.post("cashier", "/khqr-sandbox/pay", {"reference": j["reference"], "late": True}))["status"] == "REVIEW"
    event = (await shop.get("accountant", "/gateway-events?status=REVIEW"))[0]
    assert event["review_reason"] == "LATE_TRANSFER"
    await shop.post("accountant", f"/gateway-events/{event['id']}/reconcile", {"resolution": "RETURNED", "reason": "Returned by the bank"})


async def test_ts032_copies_and_unknown_outcomes(shop):
    c = await shop.active()
    r = await shop.cash(c, "100")
    one, two = [await shop.call("cashier", "POST", f"/receipts/{r['receipt_id']}/print", 200) for _ in range(2)]
    assert (one.headers["x-receipt-copy"], two.headers["x-receipt-copy"]) == ("0", "1") and one.content.startswith(b"%PDF")
    i = await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "100"}, 201)
    await shop.post("cashier", "/khqr-sandbox/pay", {"reference": i["reference"], "silent": True})
    await shop.post("accountant", "/khqr-sandbox/outage", {"on": True})
    try:
        assert (await shop.post("cashier", f"/intents/{i['id']}/refresh", {}, 503))["code"] == "PROVIDER_UNAVAILABLE"
        assert (await shop.get("cashier", f"/intents/{i['id']}"))["status"] == "UNKNOWN"
        await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "50"}, 503)  # no second QR while the first is unknown
    finally:
        await shop.post("accountant", "/khqr-sandbox/outage", {"on": False})
    assert (await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "50"}, 409))["code"] == "ALREADY_PAID"
    assert (await shop.get("cashier", f"/intents/{i['id']}"))["status"] == "PAID"


async def test_ts033_at02_partial_payments_principal_first(shop):
    c = await shop.active(plan=await shop.charge_plan())
    r = await shop.cash(c, "60", schedule_version=1)
    assert {k: r[k] for k in ("status", "principal_applied", "charge_applied", "row_remaining", "principal_remaining", "scheduled_remaining")} == {
        "status": "POSTED", "principal_applied": "60.00", "charge_applied": "0.00", "row_remaining": "46.00", "principal_remaining": "740.00", "scheduled_remaining": "788.00"}  # SRS 15.5
    r = await shop.cash(c, "46")
    assert (r["principal_applied"], r["charge_applied"], r["row_remaining"], r["principal_remaining"], r["rows_remaining"]) == ("40.00", "6.00", "0.00", "700.00", 7)


async def test_ts034_two_rows_and_credit(shop):
    c = await shop.active(plan=await shop.charge_plan(), first=shop.day(0))
    clock.travel(days=40)
    r = await shop.cash(c, "150")
    dues = (await shop.contract(c))["dues"]
    assert [d["remaining"] for d in dues[:3]] == ["0.00", "62.00", "106.00"]
    clock.travel()
    c = await shop.active(plan=await shop.charge_plan(), first=shop.day(0))
    r = await shop.cash(c, "120")
    assert r["credit_created"] == "14.00" and r["rows_remaining"] == 7


async def test_ts035_advance_and_reversal(shop):
    c = await shop.active(plan=await shop.charge_plan())
    before = c["dues"]
    await shop.cash(c, "106")
    await shop.cash(c, "106", advance=True)
    after = (await shop.contract(c))["dues"]
    assert [d["status"] for d in after[:3]] == ["PAID", "PAID", "OPEN"] and [(d["due_date"], d["amount"]) for d in after] == [(d["due_date"], d["amount"]) for d in before]
    k = await shop.active(plan=await shop.charge_plan())
    p = await shop.cash(k, "60")
    v = await shop.post("cashier", "/reversals", {"payment_id": p["payment_id"], "reason": "Wrong agreement"}, 201)
    await shop.post("cashier", "/reversals", {"payment_id": p["payment_id"], "reason": "Wrong agreement"}, 409)
    await shop.post("finance", f"/reversals/{v['id']}/decide?accept=true", {"reason": "Checked with the customer"}, 200)
    await shop.post("finance", f"/reversals/{v['id']}/decide?accept=true", {"reason": "Checked with the customer"}, 409)
    now = await shop.contract(k)
    assert now["dues"][0]["remaining"] == "106.00" and now["position"]["scheduled_remaining"] == "848.00" and now["payments"][0]["status"] == "REVERSED" and now["payments"][0]["receipt_no"]
    assert sum(D(a["amount"]) for a in await shop.get("manager", f"/contracts/{k['id']}/allocations")) == 0


async def test_ts036_refunds_never_exceed_the_credit(shop):
    c = await shop.active(plan=await shop.charge_plan(), first=shop.day(0))
    await shop.cash(c, "120")
    credit = next(x for x in await shop.get("cashier", "/credits") if x["contract_id"] == c["id"])
    r = await shop.post("cashier", f"/credits/{credit['id']}/refund", {"amount": "10", "reason": "Customer asks"}, 201)
    assert (await shop.post("cashier", f"/credits/{credit['id']}/refund", {"amount": "10", "reason": "Customer asks"}, 409))["code"] == "CREDIT_EXCEEDED"
    await shop.post("finance", f"/refunds/{r['id']}/decide?accept=true", {"reason": "Fine"}, 200)
    for _ in range(2):  # AT-07: asking again pays nothing again
        assert (await shop.post("cashier", f"/refunds/{r['id']}/pay", {"method": "CASH"}, 200))["status"] == "PAID"
    left = next(x for x in await shop.get("cashier", "/credits") if x["contract_id"] == c["id"])
    assert (left["remaining"], left["reserved"]) == ("4.00", "0.00")
    await shop.post("accountant", f"/credits/{credit['id']}/apply", {"amount": "4"})
    r = await shop.get("accountant", "/reports/rpt-08")
    assert all(row[-1] in ("0.00", "0") for row in r["rows"])  # received = allocated + unused + returned


async def test_same_key_same_answer(shop):
    c = await shop.active()
    key = uuid.uuid4().hex
    one, two = await shop.cash(c, "20", key=key, expect=201), await shop.cash(c, "20", key=key, expect=200)
    assert one == two
    assert (await shop.cash(c, "30", key=key, expect=409))["code"] == "IDEMPOTENCY_CONFLICT"
    assert (await shop.cash(c, "30", ledger_seq=1, expect=412))["code"] == "STALE_VERSION"
    assert (await shop.contract(c))["position"]["principal_remaining"] == "780.00"


async def test_a_whole_agreement_to_the_last_cent(shop):
    c = await shop.active(term=3, plan=await shop.charge_plan())
    for d in c["dues"]:
        r = await shop.cash(c, d["amount"])
    assert r["contract_status"] == "SETTLED" and r["scheduled_remaining"] == "0.00"
    assert (await shop.cash(c, "1", expect=409))["code"] == "CONTRACT_NOT_ACTIVE"
    p = (await shop.contract(c))["payments"][0]
    v = await shop.post("manager", "/reversals", {"payment_id": p["id"], "reason": "The note was false"})
    await shop.post("finance", f"/reversals/{v['id']}/decide?accept=true", {"reason": "Confirmed"})
    assert (await shop.contract(c))["status"] == "ACTIVE"


async def test_khr_agreement_appendix_h(shop):
    unit = await shop.unit("MOTO-125")
    c = await shop.active(unit=unit, sku="MOTO-125", plan=await shop.plan("ZERO-KHR"), currency="KHR", deposit="6400000")
    assert [d["amount"] for d in c["dues"]] == ["400000"] * 8
    assert (await shop.cash(c, "1000.50", expect=422))["code"] == "INVALID_AMOUNT"
    assert (await shop.cash(c, "400000"))["principal_remaining"] == "2800000"


# ============================================================================================ ARR
async def test_ts037_to_ts040_overdue(shop):
    c = await shop.active(first=shop.day(0))
    assert (await shop.contract(c))["days_past_due"] == 0
    from app.services.arrears import refresh_if_new_day
    async def later(days):
        clock.travel(days=days)
        async with AsyncSessionLocal() as db:
            await refresh_if_new_day(db)
        rows = (await shop.call("collector", "GET", "/arrears", 200, params={"q": c["contract_no"]})).json()["data"]
        assert len(rows) == 1
        return rows[0]
    row = await later(1)
    assert (row["days_past_due"], row["bucket"], row["in_grace"]) == (1, "1-30", True)
    assert not (await later(4))["in_grace"]
    assert (await later(30))["bucket"] == "1-30"
    shop.tokens.clear()
    row = await later(31)
    assert row["bucket"] == "31-60"
    at = [r for r in (await shop.get("owner", "/reports/rpt-06?currency=USD"))["rows"] if r[1] == "> 30"][0]
    assert D(at[2]) >= D("800")
    await shop.cash(c, "100")  # the oldest row is settled, so aging moves to the next one
    rows = (await shop.call("collector", "GET", "/arrears", 200, params={"q": c["contract_no"]})).json()["data"]
    assert not rows or rows[0]["days_past_due"] < 5
    async with AsyncSessionLocal() as db:
        from app.services.ledger import ACCOUNTS
        allowed = ",".join(f"'{a}'" for a in ACCOUNTS)
        assert (await db.execute(text(f"SELECT count(*) FROM ledger_entries WHERE account NOT IN ({allowed})"))).scalar() == 0


# ============================================================================================ FIN
async def test_ts053_ts054_blind_close(shop):
    await shop.drawer()
    for s in await shop.get("manager", "/shifts?status=OPEN"):
        await shop.count(s)
    c = await shop.signed(plan=await shop.charge_plan())
    s = await shop.drawer()
    r = await shop.cash(c, "200", purpose="DEPOSIT")
    desk = next(t for t in await shop.get("cashier", "/terminals") if t["this_device"])
    assert (await shop.post("cashier", "/shifts", {"terminal_id": desk["id"], "currency": "USD", "opening_float": "50"}, 409))["code"] == "DRAWER_ASSIGNED"
    # 50 float + 106 net receipts - 40 to the safe = 116: 200 deposit, reversed, then 106
    v = await shop.post("cashier", "/reversals", {"payment_id": r["payment_id"], "reason": "Customer pays by KHQR"})
    await shop.post("finance", f"/reversals/{v['id']}/decide?accept=true", {"reason": "Money given back"})
    i = await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "200", "purpose": "DEPOSIT"})
    await shop.post("cashier", "/khqr-sandbox/pay", {"reference": i["reference"]})
    c = await shop.deliver(c)
    await shop.cash(c, "106", tendered="110")
    m = await shop.post("cashier", "/cash-moves", {"shift_id": s["id"], "kind": "DROP", "amount": "40", "evidence_ref": "Bag 7"}, 201)
    open_now = await shop.get("cashier", "/shifts?status=OPEN&mine=true")
    assert open_now[0]["expected"] is None and open_now[0]["expected_hidden"]
    before = (await shop.contract(c))["position"]
    await shop.post("manager", f"/cash-moves/{m['id']}/confirm", {"reason": "Counted and in the safe"}, 200)
    assert (await shop.contract(c))["position"] == before
    s = await shop.post("cashier", f"/shifts/{s['id']}/close", {"denominations": {"100": 1, "10": 1, "5": 1}})
    assert (s["expected"], s["counted"], s["variance"], s["status"]) == ("116.00", "115.00", "-1.00", "VARIANCE")
    await shop.post("manager", f"/shifts/{s['id']}/approve", {"reason": "Fine"}, 409)
    await shop.post("cashier", f"/shifts/{s['id']}/explain", {"explanation": "One dollar too much change"})
    assert (await shop.post("manager", f"/shifts/{s['id']}/approve", {"reason": "Accepted"}))["status"] == "CLOSED"


async def test_ts055_bank_shortage_and_balanced_journals(shop):
    c = await shop.active(plan=await shop.charge_plan())
    account = next(a for a in await shop.get("accountant", "/receiving-accounts") if a["status"] == "APPROVED" and a["currency"] == "USD" and a["branch_code"] == "PP01")
    base = {"value_date": shop.day(0), "settled_from": shop.day(-1), "settled_to": shop.day(1)}
    for a in await shop.get("accountant", "/bank-batches/open"):  # payments of the other tests
        if a["count"]:
            await shop.post("accountant", "/bank-batches", {**base, "receiving_account_id": a["receiving_account_id"], "batch_no": uuid.uuid4().hex[:8], "deposited": a["gross"]}, 201)
    i = await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "106"})
    await shop.post("cashier", "/khqr-sandbox/pay", {"reference": i["reference"]})
    b = await shop.post("accountant", "/bank-batches", {**base, "receiving_account_id": account["id"], "batch_no": uuid.uuid4().hex[:8], "fees": "1", "deposited": "104"}, 201)
    assert (b["gross"], b["expected"], b["variance"], b["status"]) == ("106.00", "105.00", "-1.00", "VARIANCE")
    await shop.post("finance", f"/bank-batches/{b['id']}/reconcile", {"reason": "The bank will correct it"}, 200)
    bad = {"currency": "USD", "memo": "Rent for the desk", "lines": [{"account": "1030", "credit": "10"}, {"account": "1090", "debit": "9.99"}]}
    assert (await shop.post("accountant", "/ledger-entries", bad, 422))["code"] == "UNBALANCED_JOURNAL"
    bad["lines"][0]["account"] = "1200"
    assert (await shop.post("accountant", "/ledger-entries", bad, 422))["code"] == "CONTROLLED_ACCOUNT"
    async with AsyncSessionLocal() as db:
        for d, k in (await db.execute(text("SELECT sum(debit), sum(credit) FROM ledger_entries GROUP BY journal_id"))).all():
            assert round(D(str(d)), 4) == round(D(str(k)), 4)


async def test_ts056_tie_out_and_the_signed_day(shop):
    t = (await shop.get("finance", f"/portfolio-tie-out?start={shop.day(0)}&end={shop.day(40)}"))
    for x in t:
        assert D(x["opening"]) + D(x["originations"]) - D(x["reductions"]) == D(x["closing"]) and D(x["difference"]) == 0, x
    c = await shop.active()
    for s in await shop.get("manager", "/shifts?status=OPEN"):
        await shop.count(s)
    branch, day = await shop.branch(), shop.day(0)
    body = {"branch_id": branch["id"], "business_date": day, "note": "Open items are listed"}
    assert (await shop.post("accountant", "/period-closes", body, 403))["code"] == "ERR_PERMISSION_DENIED"
    done = await shop.post("finance", "/period-closes", body, 201)
    device = shop.device
    try:
        r = await shop.call("cashier", "POST", "/shifts", 409, json={"terminal_id": next(t for t in await shop.get("cashier", "/terminals") if t["this_device"])["id"], "currency": "USD", "opening_float": "0"})
        assert r.json()["error"]["code"] == "PERIOD_CLOSED"
        # money that arrives now is kept for review and posted on the next day
        i = await shop.post("cashier", f"/contracts/{c['id']}/khqr", {"amount": "10"})
        assert (await shop.post("cashier", "/khqr-sandbox/pay", {"reference": i["reference"]}))["status"] == "REVIEW"
        with pytest.raises(Exception, match="append-only"):
            await sql(text("DELETE FROM period_closes"))
        clock.travel(days=1)
        shop.tokens.clear()
        await shop.cash(c, "100", expect=201)
        closed = next(p for p in await shop.get("finance", "/period-closes") if p["id"] == done["id"])
        assert closed["digest"] == done["digest"] and closed["digest_ok"]
    finally:
        clock.travel()
        async with AsyncSessionLocal() as db:  # the other tests still need this day
            pg = db.bind.dialect.name == "postgresql"
            await db.execute(text("ALTER TABLE period_closes DISABLE TRIGGER ALL" if pg else "DROP TRIGGER period_closes_no_delete"))
            await db.execute(text("DELETE FROM period_closes"))
            if pg:
                await db.execute(text("ALTER TABLE period_closes ENABLE TRIGGER ALL"))
            await db.commit()
        shop.device = device


# ============================================================================================ OPS
async def test_ts061_reports_run_and_drafts_count_nothing(shop):
    a = await shop.application()
    for r in await shop.get("owner", "/reports"):
        data = await shop.get("owner", f"/reports/{r['code']}")
        assert data["cutoff"] and data["timezone"] == "Asia/Phnom_Penh" and all(len(row) == len(data["headers"]) for row in data["rows"]), r
    rows = (await shop.get("owner", "/reports/portfolio"))["rows"]
    assert a["customer_no"] not in [r[2] for r in rows]
    assert (await shop.call("collector", "GET", "/reports/portfolio")).status_code == 403


async def test_ts062_exports_and_history(shop):
    c = await shop.customer(name_en="=HYPERLINK(1)", verified=False)
    assert c
    from app.api.v1.reports import _literal
    assert _literal("=1+1") == "'=1+1" and _literal("-5.00") == "-5.00" and _literal("-cmd") == "'-cmd"
    for fmt, head in (("csv", b"\xef\xbb\xbf"), ("xlsx", b"PK")):
        j = await shop.post("manager", "/report-jobs", {"report": "portfolio", "format": fmt}, 201)
        assert (await shop.call("manager", "GET", f"/report-jobs/{j['id']}/download", 200)).content.startswith(head)
    assert (await shop.call("finance", "GET", f"/report-jobs/{j['id']}/download")).status_code == 404
    from app.models.org import BranchGrant
    users = {u["username"]: u["id"] for u in await shop.get("admin", "/users")}
    mine = BranchGrant.user_id == uuid.UUID(users["manager"])
    await sql(update(BranchGrant).where(mine).values(revoked_at=clock.now()))
    try:
        assert (await shop.call("manager", "GET", f"/report-jobs/{j['id']}/download")).status_code == 404
    finally:
        await sql(update(BranchGrant).where(mine).values(revoked_at=None))
    for statement in ("DELETE FROM audit_logs", "UPDATE ledger_entries SET debit = 1", "UPDATE allocations SET amount = 1"):
        with pytest.raises(Exception, match="append-only"):
            await sql(text(statement))


async def test_ts063_paper_receipts_once(shop):
    c = await shop.active()
    paper = f"P-{uuid.uuid4().hex[:6]}"
    body = {"contract_id": c["id"], "paper_no": paper, "amount": "100", "received_at": clock.now().isoformat(), "received_by": "Nov Ratana"}
    r = await shop.post("accountant", "/manual-receipts", body, 201, headers={"Idempotency-Key": uuid.uuid4().hex})
    assert r["principal_applied"] == "100.00"
    e = await shop.post("accountant", "/manual-receipts", {**body, "paper_no": paper.lower()}, 409, headers={"Idempotency-Key": uuid.uuid4().hex})
    assert e["code"] == "DUPLICATE_PAPER"


async def test_documents_and_dashboard_for_every_role(shop):
    q = await shop.quote(await shop.customer(verified=False))
    assert (await shop.call("sales", "GET", f"/quotes/{q['id']}/pdf", 200)).content.startswith(b"%PDF")
    for who in PASSWORDS:
        d = await shop.get(who, "/dashboard/summary")
        assert d["kpis"], who
    assert (await shop.client.get("/health/ready")).json()["database"] == "up"


# ============================================================================================ races, on PostgreSQL only
@pytest.mark.skipif(not POSTGRES, reason="SQLite has no row locks; set TEST_DATABASE_URL")
async def test_races(shop):
    unit, people = await shop.unit(), [await shop.customer(verified=False) for _ in range(5)]
    body = {"product_id": unit["product_id"], "asset_id": unit["id"], "plan_version_id": await shop.plan(), "currency": "USD", "deposit": "200", "term_count": 8, "first_due_date": shop.day(5)}
    codes = [r.status_code for r in await asyncio.gather(*[shop.call("sales", "POST", "/quotes", json={**body, "customer_id": people[i % 5]["id"]}) for i in range(100)])]
    assert codes.count(201) == 1 and set(codes) == {201, 409}, codes                                                     # NFR-007
    a = await shop.approve(await shop.application())
    made = await asyncio.gather(*[shop.post("manager", "/contracts", {"application_id": a["id"]}) for _ in range(10)])
    assert len({m["contract_no"] for m in made}) == 1                                                                    # TS-021
    c, i = await waiting(shop)
    await shop.post("cashier", "/khqr-sandbox/pay", {"reference": i["reference"], "silent": True})
    from app.models.payments import SandboxTransfer
    async with AsyncSessionLocal() as db:
        t = (await db.execute(select(SandboxTransfer).where(SandboxTransfer.reference == i["reference"]))).scalar_one()
    event, headers = signed_event(event_id="E-" + t.provider_tx, transaction_id=t.provider_tx, reference=i["reference"], payee=t.payee, currency="USD", amount="100.00")
    calls = [shop.call(None, "POST", "/callbacks/payments", content=event, headers=headers) for _ in range(100)] + [shop.call("cashier", "POST", f"/intents/{i['id']}/refresh") for _ in range(5)]
    assert {r.status_code for r in await asyncio.gather(*calls)} == {200}                                                # AT-03, NFR-006
    k = await shop.contract(c)
    assert k["position"]["principal_remaining"] == "700.00" and len([p for p in k["payments"] if p["method"] == "KHQR"]) == 1
    key = uuid.uuid4().hex
    answers = await asyncio.gather(*[shop.cash(c, "10", key=key) for _ in range(10)])
    assert len({x["receipt_no"] for x in answers}) == 1 and (await shop.contract(c))["position"]["principal_remaining"] == "690.00"
    c = await shop.active(plan=await shop.charge_plan(), first=shop.day(0))
    await shop.cash(c, "120")
    credit = next(x for x in await shop.get("cashier", "/credits") if x["contract_id"] == c["id"])
    got = await asyncio.gather(*[shop.call("cashier", "POST", f"/credits/{credit['id']}/refund", json={"amount": "10", "reason": "Customer asks"}) for _ in range(8)])
    assert [r.status_code for r in got].count(201) == 1                                                                  # TS-036
