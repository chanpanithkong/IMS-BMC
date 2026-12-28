"""Phase 3 Acceptance Tests (SRS Section 24):
- Data-sharing approval governance (dual-control, expiry, revoke cascades to connectors/providers)
- External accounting connectors (activation gate, GL mapping, balanced idempotent sync batches, CSV/IIF/JSON export)
- Pluggable payment providers (activation gate, adapter self-test)
- Zero-PII public storefront endpoint for separated frontend-web/
"""
import pytest


@pytest.mark.asyncio
async def test_phase3_accounting_connector_governance_and_sync(shop):
    # Create an active contract and post a cash installment so balanced journals exist
    c = await shop.active(term=8, deposit="200")
    await shop.cash(c, "100.00")

    # Connector cannot be activated without an APPROVED data-sharing agreement
    conn = await shop.post("accountant", "/accounting-connectors", {
        "code": "QB-TEST-01", "name": "QuickBooks Production", "vendor": "QUICKBOOKS",
        "export_format": "IIF", "account_mapping": {"1010": "QB-CASH", "1200": "QB-AR-PRIN"},
    })
    await shop.post("finance", f"/accounting-connectors/{conn['id']}/activate", expect=409)

    # Propose & independently approve data-sharing agreement (accountant proposes, finance approves)
    dsa = await shop.post("accountant", "/data-sharing-approvals", {
        "partner_name": "Intuit QuickBooks", "connector_type": "ACCOUNTING",
        "data_scope": ["AGGREGATE_JOURNALS"], "pii_included": False,
        "legal_basis": "Board resolution 2026-Q4", "expires_on": shop.day(365),
    })
    await shop.post("accountant", f"/data-sharing-approvals/{dsa['id']}/decide?accept=true", {"reason": "Self"}, expect=403)
    approved = await shop.post("finance", f"/data-sharing-approvals/{dsa['id']}/decide?accept=true", {"reason": "Legal & finance approved"})
    assert approved["status"] == "APPROVED"

    # Activate connector with approved DSA
    act = await shop.post("finance", f"/accounting-connectors/{conn['id']}/activate?approval_id={dsa['id']}")
    assert act["status"] == "ACTIVE"

    # Sync balanced GL journals for period
    batch = await shop.post("accountant", f"/accounting-connectors/{conn['id']}/sync", {
        "period_start": shop.day(-30), "period_end": shop.day(1), "currency": "USD",
    })
    assert batch["journal_count"] >= 1
    assert batch["total_debit"] == batch["total_credit"]

    # Duplicate sync for exact same period is rejected (idempotency)
    await shop.post("accountant", f"/accounting-connectors/{conn['id']}/sync", {
        "period_start": shop.day(-30), "period_end": shop.day(1), "currency": "USD",
    }, expect=409)

    # Export mapped IIF payload
    exp = await shop.call("accountant", "GET", f"/accounting-sync-batches/{batch['id']}/export", expect=200)
    assert b"!TRNS" in exp.content and b"QB-CASH" in exp.content

    # Revoking the data-sharing approval immediately suspends the linked connector
    rev = await shop.post("owner", f"/data-sharing-approvals/{dsa['id']}/revoke", {"reason": "Contract ended"})
    assert rev["status"] == "REVOKED" and rev["suspended_connectors"] >= 1
    await shop.post("accountant", f"/accounting-connectors/{conn['id']}/sync", {
        "period_start": shop.day(2), "period_end": shop.day(5), "currency": "USD",
    }, expect=409)


@pytest.mark.asyncio
async def test_phase3_payment_providers_and_zero_pii_storefront(shop):
    # Provider cannot be activated without an APPROVED PAYMENT_PROVIDER data-sharing agreement
    prov = await shop.post("accountant", "/payment-providers", {
        "code": "ABA-TEST", "name": "ABA PayWay", "adapter_type": "ABA_PAYWAY", "currencies": ["USD", "KHR"],
    })
    await shop.post("finance", f"/payment-providers/{prov['id']}/activate", expect=409)

    dsa = await shop.post("accountant", "/data-sharing-approvals", {
        "partner_name": "ABA Bank", "connector_type": "PAYMENT_PROVIDER",
        "data_scope": ["PAYMENT_REFS"], "pii_included": False,
        "legal_basis": "Bank merchant agreement", "expires_on": shop.day(365),
    })
    await shop.post("owner", f"/data-sharing-approvals/{dsa['id']}/decide?accept=true", {"reason": "Approved"})

    act = await shop.post("finance", f"/payment-providers/{prov['id']}/activate?approval_id={dsa['id']}")
    assert act["status"] == "ACTIVE"

    tested = await shop.post("accountant", f"/payment-providers/{prov['id']}/test")
    assert "OK" in tested["result"]

    # Zero-PII public storefront works without authentication and returns live DB catalog & branches
    sf = (await shop.call(None, "GET", "/public/storefront", expect=200)).json()["data"]
    assert sf["operator"]["name_en"]
    assert len(sf["branches"]) >= 1
    assert len(sf["products"]) >= 1
    assert len(sf["plans"]) >= 1
    # Verify no customer PII fields leak into storefront response
    raw_text = str(sf)
    assert "id_number" not in raw_text and "password_hash" not in raw_text
