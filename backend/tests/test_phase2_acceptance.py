"""Phase 2 SRS Acceptance Tests: ARR charges (FR-077/078/080), COL (FR-081..088, AT-06),
SET (FR-089..096), AMD (FR-097..104, AT-04), WEB (FR-113..120), OPS (FR-122/127/128, AT-08)."""
from datetime import timedelta
import hashlib
import hmac
import urllib.parse
import pytest

from app.core.config import get_settings
from app.services import clock


def _sign_telegram_init_data(params: dict[str, str], bot_token: str) -> str:
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode({**params, "hash": sig})


@pytest.mark.asyncio
async def test_ts039_ts040_late_charges_waiver_and_dispute_pause(shop):
    """FR-077 (non-compounding, idempotent), FR-078 (dual-control waiver), FR-080 (dispute pause)."""
    c = await shop.active(term=8, deposit="200")
    # Create & independently approve a late charge rule
    rule = await shop.post("accountant", "/charge-rules", {
        "code": "LATE-TEST-USD", "currency": "USD", "rule_type": "FIXED",
        "amount_or_rate": "5", "cap_amount": "15", "grace_days": 3,
    })
    await shop.post("finance", f"/charge-rules/{rule['id']}/approve", {"reason": "Policy approved"})

    # Move past due date + grace period (10 + 5 = 15 days ahead)
    target_day = clock.today() + timedelta(days=20)
    r1 = await shop.post("finance", "/assessments/run", {"as_of": target_day.isoformat(), "period_key": "2027-P1", "contract_id": c["id"]})
    assert r1["created"] == 1

    # FR-077: Running the exact same job twice produces ONE assessment and no fee on fee
    r2 = await shop.post("finance", "/assessments/run", {"as_of": target_day.isoformat(), "period_key": "2027-P1", "contract_id": c["id"]})
    assert r2["created"] == 0 and r2["skipped_existing"] == 1

    assessments = await shop.get("finance", f"/assessments?contract_id={c['id']}")
    assert len(assessments) == 1
    fee_id = assessments[0]["id"]

    # FR-078: Waiver requires reason and different approver (finance cannot self-approve)
    waiver = await shop.post("accountant", "/waivers", {"assessment_id": fee_id, "amount": "5.00", "reason": "First-time courtesy"})
    await shop.post("accountant", f"/waivers/{waiver['id']}/decide?accept=true", {"reason": "Self"}, expect=403)
    decided = await shop.post("finance", f"/waivers/{waiver['id']}/decide?accept=true", {"reason": "Approved courtesy"})
    assert decided["status"] == "APPROVED"

    # FR-080: Opening a dispute pauses automated charge processing
    disp = await shop.post("collector", "/disputes", {"contract_id": c["id"], "disputed_amount": "100.00", "reason": "Contested installment"})
    r3 = await shop.post("finance", "/assessments/run", {"as_of": target_day.isoformat(), "period_key": "2027-P2", "contract_id": c["id"]})
    assert r3["created"] == 0 and r3["skipped_paused"] >= 1
    assert disp["status"] == "OPEN"


@pytest.mark.asyncio
async def test_ts045_ts048_early_payoff_rebate_watermark_closure_clearance_release(shop):
    """FR-089..FR-096: Payoff breakdown, rebate without double subtraction, watermark invalidation,
    exact funds, pending-credit blocker, immutable clearance PDF, separate release, controlled reopen."""
    plan_id = await shop.charge_plan(method="FLAT", rate="0.06", unit="TOTAL_TERM")
    c = await shop.active(plan=plan_id, term=8, deposit="200")  # principal 800, flat 6% = 48 charge -> 848 total

    # FR-089 & FR-090: Preview shows components separately; 848 with 48 rebated = 800
    q = await shop.post("finance", "/payoff-quotes", {"contract_id": c["id"], "rebate_amount": "0"})
    assert q["outstanding_principal"] == "800.00"
    assert q["unearned_charges"] == "48.00"
    assert q["total_payable"] == "848.00"

    reb = await shop.post("accountant", "/rebates", {"quote_id": q["id"], "amount": "48.00", "reason": "Full unearned charge rebate"})
    await shop.post("finance", f"/rebates/{reb['id']}/decide?accept=true", {"reason": "Approved early payoff policy"})
    q_updated = await shop.get("finance", f"/payoff-quotes/{q['id']}")
    assert q_updated["rebate_amount"] == "48.00"
    assert q_updated["total_payable"] == "800.00"  # FR-090: no double subtraction!

    # FR-091: Intervening payment invalidates the old quote
    await shop.cash(c, "106.00")
    q_stale = await shop.get("finance", f"/payoff-quotes/{q['id']}")
    assert q_stale["status"] == "INVALIDATED" and q_stale["is_valid"] is False
    await shop.post("cashier", f"/payoff-quotes/{q['id']}/settle", {"method": "CASH", "amount": "800.00"}, expect=409)

    # Issue fresh quote after intervening payment
    q2 = await shop.post("finance", "/payoff-quotes", {"contract_id": c["id"], "rebate_amount": "0"})
    assert q2["is_valid"] is True

    # FR-092: Short payment of 1 cent leaves agreement open
    short_amt = f"{float(q2['total_payable']) - 0.01:.2f}"
    await shop.post("cashier", f"/payoff-quotes/{q2['id']}/settle", {"method": "CASH", "amount": short_amt}, expect=422)
    assert (await shop.contract(c))["status"] == "ACTIVE"

    # Exact settlement succeeds
    settled = await shop.post("cashier", f"/payoff-quotes/{q2['id']}/settle", {"method": "CASH", "amount": q2["total_payable"]})
    assert settled["contract_status"] == "SETTLED"
    closure_id = settled["closure_id"]

    # Confirm closure -> CLOSED (FR-093)
    closed = await shop.post("finance", f"/closures/{closure_id}/confirm")
    assert closed["status"] == "CLOSED" and closed["contract_status"] == "CLOSED"

    # FR-094: Immutable clearance certificate; reprint retains original certificate_no & generates valid PDF
    cert1 = await shop.post("finance", f"/clearances?closure_id={closure_id}")
    cert2 = await shop.post("finance", f"/clearances?closure_id={closure_id}")
    assert cert1["certificate_no"] == cert2["certificate_no"] and cert2["reprint"] is True
    pdf_resp = await shop.call("finance", "GET", f"/clearances/{cert1['id']}/pdf", expect=200)
    assert pdf_resp.content.startswith(b"%PDF")

    # FR-095: Financial closure does not fabricate ownership release; release is a separate controlled action
    rel = await shop.post("manager", "/releases", {"closure_id": closure_id, "document_type": "TITLE_DEED", "document_ref": "TD-001"})
    assert rel["status"] == "PENDING"
    ack = await shop.post("manager", f"/releases/{rel['id']}/acknowledge", {
        "recipient_name": "Customer One", "recipient_id_ref": "NID-999", "acknowledgment_ref": "SIGNED-SLIP-1",
    })
    assert ack["status"] == "RELEASED"

    # FR-096: Unauthorized user (cashier) cannot reopen; authorized approver (finance) can
    await shop.post("cashier", f"/closures/{closure_id}/reopen", {"reason": "Try reopen"}, expect=403)
    reopened = await shop.post("finance", f"/closures/{closure_id}/reopen", {"reason": "Confirmed bank reversal correction"})
    assert reopened["status"] == "REOPENED" and reopened["contract_status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_ts049_ts052_at04_amendments_consent_atomic_returns_and_loss_review(shop):
    """FR-097..FR-104, AT-04: Reschedule snapshot, comparison, consent digest invalidation,
    atomic replacement rollback, returned asset custody & credit, accounting write-off without paid cert."""
    c = await shop.active(term=8, deposit="200")  # principal 800, 8 rows of 100
    # Pay 300 in principal (3 rows with advance=True) -> leaves 500 eligible principal (FR-098)
    await shop.cash(c, "300.00", advance=True)

    # FR-097, FR-098, FR-099: Create reschedule request (changes no posted obligation)
    amd = await shop.post("collector", "/amendments", {
        "contract_id": c["id"], "effective_date": shop.day(30), "new_term_count": 5,
        "added_fee": "10.00", "reason": "Customer requested lower monthly payment",
    })
    assert amd["snapshot"]["settled_principal"] == "300.00"
    assert amd["snapshot"]["eligible_principal"] == "500.00"
    assert amd["comparison"]["added_fee"] == "10.00"
    assert amd["comparison"]["new_principal"] == "500.00"  # FR-099: fee not silently capitalized!

    # Approve -> edit due date -> approval is invalidated (FR-100)
    approved = await shop.post("reviewer", f"/amendments/{amd['id']}/approve", {"reason": "Feasible"})
    assert approved["status"] == "APPROVED"
    edited = (await shop.call("reviewer", "PATCH", f"/amendments/{amd['id']}", expect=200, json={"effective_date": shop.day(35)})).json()["data"]
    assert edited["status"] == "DRAFT" and edited["terms_digest"] != approved["terms_digest"]

    # Re-approve & consent with exact digest
    reapproved = await shop.post("finance", f"/amendments/{amd['id']}/approve", {"reason": "Re-approved new date"})
    consented = await shop.post("manager", f"/amendments/{amd['id']}/consent", {
        "digest": reapproved["terms_digest"], "signer_name": "Customer", "method": "WET_INK", "evidence_ref": "AMD-SIGN-1",
    })
    assert consented["status"] == "CONSENTED"

    # FR-101 / AT-04: Simulated mid-transaction failure leaves original schedule intact
    await shop.post("manager", f"/amendments/{amd['id']}/activate", {"simulate_failure": True}, expect=409)
    still_consented = await shop.get("manager", f"/amendments/{amd['id']}")
    assert still_consented["status"] == "CONSENTED"

    # Real atomic activation succeeds
    activated = await shop.post("manager", f"/amendments/{amd['id']}/activate", {"simulate_failure": False})
    assert activated["status"] == "ACTIVATED"

    # FR-102 & FR-103: Voluntary return stays RETURNED_REVIEW; approved credit of 200 against 500 leaves 300
    ret = await shop.post("inventory", "/returns", {"contract_id": c["id"], "condition": "GOOD", "custody_location": "Vault A"})
    assert ret["asset_status"] == "RETURNED_REVIEW" and ret["eligible_principal"] == "500.00"
    valued = await shop.post("finance", f"/returns/{ret['id']}/value", {"approved_value": "200.00", "reason": "Market resale appraisal"})
    assert valued["calculation_detail"]["remaining_principal"] == "300.00"
    applied = await shop.post("accountant", f"/returns/{ret['id']}/apply")
    assert applied["remaining_principal"] == "300.00"

    # FR-104: Accounting write-off of 300 NEVER marks contract SETTLED or issues a paid certificate
    lc = await shop.post("accountant", "/loss-cases", {
        "contract_id": c["id"], "write_off_amount": "300.00",
        "decision": "ACCOUNTING_WRITE_OFF", "reason": "Uncollectible residual after return",
    })
    await shop.post("finance", f"/loss-cases/{lc['id']}/decide?accept=true", {"reason": "Approved write-off"})
    rec = await shop.post("accountant", f"/loss-cases/{lc['id']}/record")
    assert rec["status"] == "RECORDED" and rec["contract_status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_ts041_ts044_at06_collections_promises_disputes_hardship_reminders(shop):
    """FR-081..FR-088, AT-06: Branch-scoped work queue, 1/day reminder cap, privacy-safe text,
    promises without moving due dates, dispute cancels queued reminders, hardship request."""
    c = await shop.active(term=8, deposit="200")
    case = await shop.post("collector", "/cases", {"contract_id": c["id"], "priority": "NORMAL"})
    await shop.post("collector", "/contacts-log", {"case_id": case["id"], "channel": "PHONE", "outcome": "REACHED", "note": "Spoke politely with customer"})

    # FR-085: Promise does not move contract due date; broken promise creates HIGH priority review
    pr = await shop.post("collector", "/promises", {"case_id": case["id"], "promised_amount": "150.00", "promised_on": shop.day(5), "note": "Salary day"})
    done_pr = await shop.post("collector", f"/promises/{pr['id']}/complete", {"outcome": "BROKEN", "note": "No funds arrived"})
    assert done_pr["status"] == "BROKEN" and done_pr["case_priority"] == "HIGH"

    # FR-082, FR-083, FR-084, AT-06: Schedule reminders on exact effective due date; second job respects 1/day cap
    detail = await shop.contract(c)
    due_day = detail["dues"][0]["effective_date"]
    s1 = await shop.post("collector", "/messages/schedule", {"as_of": due_day, "channel": "SMS", "contract_id": c["id"]})
    assert s1["queued"] == 1
    s2 = await shop.post("collector", "/messages/schedule", {"as_of": due_day, "channel": "SMS", "contract_id": c["id"]})
    assert s2["queued"] == 0 and s2["suppressed"] == 1

    msgs = await shop.get("collector", f"/messages?contract_id={c['id']}")
    # FR-084: Privacy-safe text excludes debt figures and contract numbers
    assert c["contract_no"] not in msgs[0]["body_public"]
    assert "800" not in msgs[0]["body_public"]

    # FR-086: Opening a dispute cancels the queued reminder before sending
    disp = await shop.post("collector", "/disputes", {"contract_id": c["id"], "case_id": case["id"], "disputed_amount": "200.00", "reason": "Fee dispute"})
    assert disp["cancelled_messages"] >= 1

    # FR-087: Hardship request recorded without altering existing dues
    hr = await shop.post("collector", "/hardship-requests", {
        "contract_id": c["id"], "case_id": case["id"], "reason": "Medical expense",
        "requested_accommodation": "Extend tenor by 2 months",
    })
    assert hr["status"] == "SUBMITTED"


@pytest.mark.asyncio
async def test_ts057_ts060_customer_portal_and_telegram(shop):
    """FR-113..FR-120: Single-use activation, dashboard separation, schedule view,
    self-service KHQR isolation, session-bound download token, Telegram HMAC validation, unlink, support."""
    cust1 = await shop.customer()
    c1 = await shop.active(customer=cust1, term=8, deposit="200")
    cust2 = await shop.customer()
    c2 = await shop.active(customer=cust2, term=8, deposit="200")

    # FR-113: Issue single-use enrollment challenge for verified customer
    ch1 = await shop.post("sales", "/portal-links/challenge", {"customer_id": cust1["id"], "phone": cust1["contacts"][0]["value"]})
    # Wrong challenge rejected
    await shop.post(None, "/portal/activate", {"phone": cust1["contacts"][0]["value"], "challenge_code": c1["contract_no"], "password": "CustPassword@2026!"}, expect=401)
    act1 = await shop.post(None, "/portal/activate", {"phone": cust1["contacts"][0]["value"], "challenge_code": ch1["challenge_code"], "password": "CustPassword@2026!"})
    tok1 = {"Authorization": f"Bearer {act1['access_token']}"}

    # Activate second household customer to test isolation
    ch2 = await shop.post("sales", "/portal-links/challenge", {"customer_id": cust2["id"], "phone": cust2["contacts"][0]["value"]})
    act2 = await shop.post(None, "/portal/activate", {"phone": cust2["contacts"][0]["value"], "challenge_code": ch2["challenge_code"], "password": "CustPassword@2026!"})
    tok2 = {"Authorization": f"Bearer {act2['access_token']}"}

    # FR-114: Dashboard shows next payment, principal, balance, credit separately
    dash = (await shop.call(None, "GET", "/portal/dashboard", expect=200, headers=tok1)).json()["data"]
    assert dash["contracts"][0]["is_payoff_quote"] is False
    assert dash["contracts"][0]["outstanding_principal"] == "800.00"

    # FR-115: Schedule view shows original due, effective date, paid, remaining, status
    sched = (await shop.call(None, "GET", f"/portal/contracts/{c1['id']}/schedule", expect=200, headers=tok1)).json()["data"]
    assert len(sched["rows"]) == 8 and sched["rows"][0]["remaining"] == "100.00"

    # FR-116: Self-service KHQR works on own contract, blocked on another customer's contract
    await shop.call(None, "POST", f"/portal/contracts/{c2['id']}/pay", expect=403, headers=tok1, json={})
    intent = (await shop.call(None, "POST", f"/portal/contracts/{c1['id']}/pay", expect=201, headers=tok1, json={})).json()["data"]
    assert intent["amount"] == "100.00"

    # FR-117: Download link works in own session, fails in different household's session
    dl = (await shop.call(None, "POST", "/portal/downloads", expect=201, headers=tok1, json={"doc_type": "CONTRACT", "doc_id": c1["id"]})).json()["data"]
    ok_pdf = await shop.call(None, "GET", f"/portal/downloads/{dl['token']}", expect=200, headers=tok1)
    assert ok_pdf.content.startswith(b"%PDF")
    await shop.call(None, "GET", f"/portal/downloads/{dl['token']}", expect=403, headers=tok2)

    # FR-118 & FR-119: Telegram Mini App HMAC validation & unlink
    get_settings().TELEGRAM_BOT_TOKEN = "test-bot-token-12345"
    good_init = _sign_telegram_init_data({"user_id": "tg_1001", "auth_date": "1735300000"}, "test-bot-token-12345")
    tampered_init = good_init.replace("tg_1001", "tg_9999")
    await shop.call(None, "POST", "/portal/telegram/verify", expect=401, headers=tok1, json={"init_data": tampered_init})
    bound = (await shop.call(None, "POST", "/portal/telegram/verify", expect=200, headers=tok1, json={"init_data": good_init})).json()["data"]
    assert bound["status"] == "ACTIVE"
    unlinked = (await shop.call(None, "POST", "/portal/telegram/unlink", expect=200, headers=tok1, json={})).json()["data"]
    assert unlinked["allow_telegram"] is False

    # FR-120: Support ticket gets trackable ID
    sup = (await shop.call(None, "POST", "/portal/requests", expect=201, headers=tok1, json={
        "contract_id": c1["id"], "request_type": "PAYOFF_REQUEST", "message": "Please quote early payoff",
    })).json()["data"]
    assert sup["ticket_no"].startswith("PP01-SUP-")


@pytest.mark.asyncio
async def test_ts061_ts064_at08_collector_results_recovery_and_retention(shop):
    """FR-122 (collector results), FR-127 / AT-08 (recovery case & write lock), FR-128 (retention & exit check)."""
    # FR-122: Collector results report separates promised vs collected
    rpt = await shop.get("finance", f"/reports/rpt-17?start={shop.day(-30)}&end={shop.day(30)}")
    assert rpt["headers"] == ["Branch", "Currency", "Promised", "Collected", "Reversed", "Disputed"]

    # FR-127 / AT-08: Recovery case locks writes until reconciled
    rc = await shop.post("admin", "/recovery-cases", {"summary": "Simulated restore verification"})
    assert rc["write_lock"] is True
    st = await shop.get("admin", "/recovery-cases/status")
    assert st["write_locked"] is True
    reconciled = await shop.post("admin", f"/recovery-cases/{rc['id']}/reconcile", {"reason": "All transfers verified"})
    assert reconciled["write_lock"] is False and reconciled["status"] == "RECONCILED"

    # FR-128: Retention policy + preservation hold blocks tenant archival/exit
    pol = await shop.post("admin", "/retention-policies", {"record_class": "CONTRACTS", "retention_days": 3650, "legal_basis": "Cambodia commercial law 10 years"})
    assert pol["retention_days"] == 3650
    hold = await shop.post("admin", "/preservation-holds", {"record_class": "CONTRACTS", "reason": "External audit in progress"})
    await shop.post("admin", "/retention/check-exit", {}, expect=409)
    await shop.post("admin", f"/preservation-holds/{hold['id']}/release", {"reason": "Audit closed"})
