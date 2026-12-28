"""Records of a test system (ALLOW_DEMO_LOGINS=true), SRS appendix I. All names, prices and accounts are fictional.

Only master data: every agreement in the demo goes through the real process.
"""
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import Branch, User
from app.models.contracts import CalendarDay
from app.models.org import ApprovalLimit, BranchGrant, ReceivingAccount, Terminal
from app.models.plans import Plan, PlanVersion
from app.models.products import Asset, PriceVersion, Product
from app.services.clock import now, today

LIMITS = {"CREDIT_REVIEWER": ("1000", "4000000"), "FINANCE_MANAGER": ("5000", "20000000"), "OWNER": ("50000", "200000000")}
EVERY_BRANCH = ("owner", "finance", "accountant", "reviewer")
PRODUCTS = [  # sku, English, Khmer, category, warranty, USD price, USD discount, KHR price, serial prefix, units in PP01, units in SR01
    ("PHONE-A1", "Lotus Phone A1 128 GB", "ទូរស័ព្ទ ឡូតាស A1 128 GB", "Phones", 12, "1050", "50", None, "LPA1", 6, 2),
    ("FRIDGE-300", "Refrigerator 300 L", "ទូទឹកកក 300 លីត្រ", "Appliances", 24, "420", "0", None, "RF30", 4, 1),
    ("WASH-08", "Washing Machine 8 kg", "ម៉ាស៊ីនបោកគក់ 8 គីឡូ", "Appliances", 24, None, None, "1400000", "WM08", 3, 1),
    ("MOTO-125", "Motorbike 125 cc", "ម៉ូតូ 125 cc", "Motorbikes", 12, "2350", "0", "9600000", "MB12", 3, 1),
]
HOLIDAYS = [((1, 1), "International New Year's Day", "ទិវាចូលឆ្នាំសកល"), ((1, 7), "Victory over Genocide Day", "ទិវាជ័យជម្នះលើរបបប្រល័យពូជសាសន៍"), ((3, 8), "International Women's Day", "ទិវានារីអន្តរជាតិ"),
            ((5, 1), "International Labour Day", "ទិវាពលកម្មអន្តរជាតិ"), ((9, 24), "Constitution Day", "ទិវារដ្ឋធម្មនុញ្ញ"), ((11, 9), "Independence Day", "ទិវាឯករាជ្យជាតិ")]


async def seed_limits(db: AsyncSession) -> None:
    if await db.scalar(select(ApprovalLimit.id).limit(1)):
        return
    for role, (usd, khr) in LIMITS.items():
        db.add_all([ApprovalLimit(role_code=role, currency="USD", max_amount=Decimal(usd)), ApprovalLimit(role_code=role, currency="KHR", max_amount=Decimal(khr))])
    await db.flush()


async def demo_branch(db: AsyncSession) -> Branch:
    branch = (await db.execute(select(Branch).where(Branch.code == "SR01"))).scalar_one_or_none()
    if branch is None:
        branch = Branch(code="SR01", name_en="Siem Reap Branch", name_km="សាខាសៀមរាប", address="No. 9, National Road 6, Siem Reap", address_km="ផ្ទះលេខ ៩ ផ្លូវជាតិលេខ ៦ ខេត្តសៀមរាប", phone="012000002",
                        opening_hours="08:00 - 17:00")
        db.add(branch)
        await db.flush()
    return branch


async def seed_demo(db: AsyncSession, main: Branch, second: Branch) -> None:
    if await db.scalar(select(Product.id).limit(1)):
        return
    people = {u.username: u for u in (await db.execute(select(User))).scalars()}
    for name, user in people.items():
        if name != "admin":
            db.add(BranchGrant(user_id=user.id, branch_id=None if name in EVERY_BRANCH else user.branch_id, starts_on=today()))
    maker, checker, stock = people["accountant"].id, people["finance"].id, people["inventory"].id
    for branch in (main, second):
        for currency in ("USD", "KHR"):
            db.add(ReceivingAccount(branch_id=branch.id, currency=currency, version=1, bank_name="Sandbox Bank", account_name="LOTUS RETAIL TEST", account_no="000 000 001" if currency == "USD" else "000 000 002",
                                    khqr_id=f"lotus_{branch.code.lower()}_{currency.lower()}@sandbox", status="APPROVED", reviewed_by=checker, reviewed_at=now(), created_by=maker))
        db.add_all([Terminal(branch_id=branch.id, code="DESK-1", name="Cash desk 1"), Terminal(branch_id=branch.id, code="DESK-2", name="Cash desk 2")])
    for sku, en, km, category, warranty, usd, off, khr, prefix, here, there in PRODUCTS:
        product = Product(sku=sku, name_en=en, name_km=km, category=category, warranty_months=warranty, status="ACTIVE", created_by=stock)
        db.add(product)
        await db.flush()
        for currency, price, discount in (("USD", usd, off), ("KHR", khr, "0")):
            if price:
                db.add(PriceVersion(product_id=product.id, currency=currency, version=1, amount=Decimal(price), discount=Decimal(discount), status="APPROVED", reviewed_by=checker, reviewed_at=now(), created_by=people["owner"].id))
        for number in range(here + there):
            serial = f"{prefix}-{number + 1:05d}"
            db.add(Asset(product_id=product.id, branch_id=main.id if number < here else second.id, serial=serial, serial_norm=serial.replace("-", ""), created_by=stock))
    for code, en, km, currency, tenors, frequency, deposit in (("ZERO-USD", "Zero charge, monthly, USD", "គ្មានការប្រាក់ ប្រចាំខែ ដុល្លារ", "USD", [3, 6, 8, 12], "MONTHLY", "20"),
                                                               ("ZERO-KHR", "Zero charge, monthly, KHR", "គ្មានការប្រាក់ ប្រចាំខែ រៀល", "KHR", [3, 6, 8, 12], "MONTHLY", "20"),
                                                               ("ZERO-WEEK", "Zero charge, weekly, USD", "គ្មានការប្រាក់ ប្រចាំសប្តាហ៍ ដុល្លារ", "USD", [8, 12], "WEEKLY", "30")):
        plan = Plan(code=code, name_en=en, name_km=km, currency=currency, created_by=checker)
        db.add(plan)
        await db.flush()
        db.add(PlanVersion(plan_id=plan.id, version=1, status="ACTIVE", method="ZERO", rate=Decimal("0"), rate_unit="NONE", frequency=frequency, tenors=tenors, min_deposit_pct=Decimal(deposit), required_documents=["NATIONAL_ID"],
                           grace_days=3, effective_from=today() - timedelta(days=1), created_by=checker, reviewed_by=people["owner"].id, reviewed_at=now(), review_note="Demo plan"))
    for year in (today().year, today().year + 1):
        for (month, day), en, km in HOLIDAYS:
            db.add(CalendarDay(local_date=date(year, month, day), name_en=en, name_km=km, status="PUBLISHED", published_by=checker))
    await db.flush()
