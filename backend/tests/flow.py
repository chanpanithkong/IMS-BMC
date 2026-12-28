"""Shared steps of the acceptance tests. Everything goes through the API, as the person who would do it."""
import itertools
import uuid
from datetime import timedelta

from tests.conftest import login_as

PASSWORDS = {"admin": "Admin@2026!", "owner": "Owner@2026!", "sales": "Sales@2026!", "inventory": "Stock@2026!", "reviewer": "Review@2026!", "manager": "Manager@2026!", "cashier": "Cash@2026!",
             "collector": "Collect@2026!", "finance": "Finance@2026!", "accountant": "Account@2026!", "cashier.sr": "CashSr@2026!"}
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200
_n = itertools.count(1)


class Shop:
    def __init__(self, client):
        self.client, self.tokens, self.device, self.shifts = client, {}, None, {}

    async def call(self, who, method, path, expect=None, **kw):
        if who and who not in self.tokens:
            self.tokens[who] = await login_as(self.client, who, PASSWORDS[who])
        headers = {**({"Authorization": f"Bearer {self.tokens[who]}"} if who else {}), **({"X-Device-Ref": self.device} if self.device else {}), **kw.pop("headers", {})}
        r = await self.client.request(method, f"/api/v1{path}", headers=headers, **kw)
        if expect:
            assert r.status_code == expect, f"{method} {path} -> {r.status_code} {r.text[:600]}"
        return r

    async def get(self, who, path, expect=200):
        return (await self.call(who, "GET", path, expect)).json()["data"]

    async def post(self, who, path, body=None, expect=None, **kw):
        r = await self.call(who, "POST", path, expect, json=body if body is not None else {}, **kw)
        if expect is None:
            assert r.status_code in (200, 201), f"POST {path} -> {r.status_code} {r.text[:600]}"
        return r.json()["data"] if r.status_code < 400 else r.json()["error"]

    # ---- people and goods
    async def customer(self, verified=True, **over):
        n = next(_n)
        body = {"name_en": f"Test Customer {n}", "name_km": f"អតិថិជន {n}", "date_of_birth": "1990-05-01", "address": "Street 1, Phnom Penh", "id_type": "NATIONAL_ID", "id_number": f"0{uuid.uuid4().int % 10**9:09d}",
                "phone": f"012{n:06d}", **over}
        c = await self.post("sales", "/customers", body)
        if verified:
            await self.verify(c)
        return c

    async def verify(self, c):
        await self.post("sales", f"/contacts/{c['contacts'][-1]['id']}/confirm", {"method": "CALL_BACK", "purpose": "Payment reminders", "consent": True})
        d = (await self.call("sales", "POST", f"/customers/{c['id']}/documents", 201, data={"kind": "NATIONAL_ID"}, files={"file": ("id.jpg", JPEG, "image/jpeg")})).json()["data"]
        await self.post("reviewer", f"/documents/{d['id']}/review?accept=true", {"reason": "Readable"})
        return await self.post("reviewer", f"/customers/{c['id']}/verify")

    async def branch(self, code="PP01"):
        return next(b for b in await self.get("owner", "/branches") if b["code"] == code)

    async def product(self, sku="PHONE-A1"):
        return next(p for p in await self.get("sales", "/products?page_size=100") if p["sku"] == sku)

    async def unit(self, sku="PHONE-A1"):
        n = next(_n)
        return await self.post("inventory", "/assets", {"product_id": (await self.product(sku))["id"], "serial": f"TST-{n:06d}"})

    async def plan(self, code="ZERO-USD"):
        return next(v["id"] for p in await self.get("sales", "/plans") if p["code"] == code for v in p["versions"] if v["sellable"])

    async def charge_plan(self, method="FLAT", rate="0.06", unit="TOTAL_TERM", currency="USD", **over):
        """A reviewed plan with a charge; the switch goes on for it, as after the legal review."""
        await self.policy(True)
        p = await self.post("finance", "/plans", {"code": f"T-{next(_n):05d}", "name_en": "Test plan", "currency": currency})
        v = await self.post("finance", "/plan-versions", {"plan_id": p["id"], "method": method, "rate": rate, "rate_unit": unit, "tenors": [3, 6, 8, 12], "effective_from": self.day(0), **over})
        await self.post("owner", f"/plan-versions/{v['id']}/approve", {"reason": "Reviewed"})
        return v["id"]

    async def policy(self, on):
        await self.call("owner", "PUT", "/policy", 200, json={"charge_plans_enabled": on, "template_approved": False, "hold_minutes": 30, "approval_valid_hours": 72, "review_reference": "TEST-REVIEW", "reason": "Test"})

    @staticmethod
    def day(offset):
        from app.services.clock import today
        return (today() + timedelta(days=offset)).isoformat()

    # ---- sale
    async def quote(self, customer, plan=None, sku="PHONE-A1", deposit="200", term=8, first=None, currency="USD", unit=None, **over):
        unit = unit or await self.unit(sku)
        return await self.post("sales", "/quotes", {"customer_id": customer["id"], "product_id": unit["product_id"], "asset_id": unit["id"], "plan_version_id": plan or await self.plan(), "currency": currency, "deposit": deposit,
                                                    "term_count": term, "first_due_date": first or self.day(10), **over})

    async def application(self, customer=None, **kw):
        customer = customer or await self.customer()
        q = await self.quote(customer, **kw)
        await self.post("sales", f"/quotes/{q['id']}/confirm")
        return await self.post("sales", "/applications", {"quote_id": q["id"]})

    async def approve(self, a, who="reviewer"):
        a = await self.post("sales", f"/applications/{a['id']}/submit")
        return await self.post(who, f"/applications/{a['id']}/decide", {"outcome": "APPROVED", "reason": "Documents fit", "row_version": a["row_version"]})

    async def sign(self, c):
        return await self.post("manager", f"/contracts/{c['id']}/sign", {"digest": c["digest"], "signatures": [
            {"party": p[0], "signer_name": "Signer", "method": "WET_INK", "evidence_ref": "Folder 1"} for p in c["terms"]["parties"]]})

    async def signed(self, **kw):
        a = await self.approve(await self.application(**kw))
        return await self.sign(await self.post("manager", "/contracts", {"application_id": a["id"]}))

    async def drawer(self, currency="USD", opening="50"):
        """The cashier's open drawer; the browser of the test is paired with desk 1."""
        if not self.device:
            desk = next(t for t in await self.get("admin", "/terminals") if t["branch_code"] == "PP01" and t["code"] == "DESK-1")
            if desk["device_label"]:
                for s in await self.get("manager", "/shifts?status=OPEN"):
                    await self.count(s)
            self.device = (await self.post("admin", f"/terminals/{desk['id']}/pair", {"device_label": "Test browser"}))["device_ref"]
        for s in await self.get("cashier", "/shifts?status=OPEN&mine=true"):
            if s["currency"] == currency:
                return s
        desk = next(t for t in await self.get("cashier", "/terminals") if t["this_device"])
        return await self.post("cashier", "/shifts", {"terminal_id": desk["id"], "currency": currency, "opening_float": opening})

    async def count(self, shift, amount=None):
        """Counts and settles a drawer, whatever is in it."""
        s = await self.post("cashier", f"/shifts/{shift['id']}/close", {"denominations": amount or {}})
        if s["status"] == "VARIANCE":
            await self.post("cashier", f"/shifts/{shift['id']}/explain", {"explanation": "Test drawer"})
            s = await self.post("manager", f"/shifts/{shift['id']}/approve", {"reason": "Accepted"})
        return s

    async def cash(self, c, amount, tendered=None, expect=None, key=None, **over):
        await self.drawer(c["currency"])
        return await self.post("cashier", f"/contracts/{c['id']}/cash", {"currency": c["currency"], "tendered": tendered or amount, "intended_amount": amount, **over}, expect,
                               headers={"Idempotency-Key": key or uuid.uuid4().hex})

    async def deliver(self, c):
        d = await self.post("inventory", "/deliveries", {"contract_id": c["id"], "serial": c["serial"], "condition": "NEW"})
        return await self.post("manager", f"/deliveries/{d['delivery']['id']}/confirm", {"recipient_name": "Signer", "acknowledgement_ref": "Paper 1"})

    async def active(self, **kw):
        c = await self.signed(**kw)
        if float(c["deposit"]):
            await self.cash(c, c["deposit"], purpose="DEPOSIT")
        return await self.deliver(c)

    async def contract(self, c):
        return await self.get("manager", f"/contracts/{c['id']}")
