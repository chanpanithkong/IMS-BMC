"""Idempotent seed: roles, permissions, branch, settings, demo users.

Extend with the SRS "Sample dataset" appendix (master data + a few transactions) so that
the demo and the acceptance tests have realistic records. Every function must be safe
to run on every start-up (check before insert).
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rbac import DEFAULT_RBAC_MATRIX, MODULES, ROLE_DEFINITIONS, parse_flags
from app.core.security import hash_password
from app.services.seed_demo import demo_branch, seed_demo, seed_limits
from app.models.auth import Branch, Role, RolePermission, SystemSetting, User

# (username, password, role_code, full_name_en, full_name_km, email)
# These passwords are published. They work only with ALLOW_DEMO_LOGINS=true, which also shows the list on the sign-in page.
SEED_USERS = [
    ("admin", "Admin@2026!", "SUPER_ADMIN", "System Administrator", "អ្នកគ្រប់គ្រងប្រព័ន្ធ", "admin@example.com"),
    ("owner", "Owner@2026!", "OWNER", "Sok Dara", "សុខ ដារ៉ា", "owner@example.com"),
    ("sales", "Sales@2026!", "SALES", "Chan Sreymom", "ចាន់ ស្រីមុំ", "sales@example.com"),
    ("inventory", "Stock@2026!", "INVENTORY", "Heng Visal", "ហេង វិសាល", "inventory@example.com"),
    ("reviewer", "Review@2026!", "CREDIT_REVIEWER", "Keo Sophea", "កែវ សុភា", "reviewer@example.com"),
    ("manager", "Manager@2026!", "BRANCH_MANAGER", "Lim Bopha", "លឹម បុប្ផា", "manager@example.com"),
    ("cashier", "Cash@2026!", "CASHIER", "Nov Ratana", "នៅ រតនា", "cashier@example.com"),
    ("collector", "Collect@2026!", "COLLECTOR", "Pich Samnang", "ពេជ្រ សំណាង", "collector@example.com"),
    ("finance", "Finance@2026!", "FINANCE_MANAGER", "Tep Vanna", "ទេព វណ្ណា", "finance@example.com"),
    ("accountant", "Account@2026!", "ACCOUNTANT", "Yim Chenda", "យឹម ចិន្តា", "accountant@example.com"),
    # A second branch, to see that its people see nothing of the first one
    ("cashier.sr", "CashSr@2026!", "CASHIER", "Mao Piseth", "ម៉ៅ ពិសិដ្ឋ", "cashier.sr@example.com"),
    # __SEED_USERS__
]


async def sync_roles_and_permissions(db: AsyncSession) -> dict[str, Role]:
    roles: dict[str, Role] = {r.code: r for r in (await db.execute(select(Role))).scalars().all()}
    for code, (name_en, name_km, desc) in ROLE_DEFINITIONS.items():
        if code not in roles:
            role = Role(code=code, name_en=name_en, name_km=name_km, description=desc, is_system=True)
            db.add(role)
            await db.flush()
            roles[code] = role
    for code, role in roles.items():
        existing = {
            p.module for p in (await db.execute(select(RolePermission).where(RolePermission.role_id == role.id))).scalars().all()
        }
        matrix = DEFAULT_RBAC_MATRIX.get(code, {})
        for mod in MODULES:
            if mod not in existing:
                db.add(RolePermission(role_id=role.id, module=mod, **parse_flags(matrix.get(mod, ""))))
    await db.flush()
    return roles


async def seed_initial_data(db: AsyncSession) -> None:
    roles = await sync_roles_and_permissions(db)

    if (await db.execute(select(SystemSetting).limit(1))).scalar_one_or_none() is None:
        db.add(SystemSetting())

    branch = (await db.execute(select(Branch).limit(1))).scalar_one_or_none()
    if branch is None:
        branch = Branch(code="PP01", name_en="Phnom Penh Branch", name_km="សាខាភ្នំពេញ", address="No. 1, Street 271, Phnom Penh", address_km="ផ្ទះលេខ ១ ផ្លូវ ២៧១ រាជធានីភ្នំពេញ",
                        phone="012000001", opening_hours="08:00 - 18:00")
        db.add(branch)
        await db.flush()
    demo = get_settings().ALLOW_DEMO_LOGINS
    second = await demo_branch(db) if demo else None

    existing_users = {u.username for u in (await db.execute(select(User))).scalars().all()}
    for username, password, role_code, name_en, name_km, email in SEED_USERS:
        if username in existing_users or role_code not in roles or (role_code != "SUPER_ADMIN" and not demo):
            continue
        db.add(
            User(
                username=username,
                email=email,
                password_hash=hash_password(password),
                full_name_en=name_en,
                full_name_km=name_km,
                phone="012000000",
                role_id=roles[role_code].id,
                branch_id=second.id if second and username.endswith(".sr") else branch.id,
            )
        )

    await db.flush()
    await seed_limits(db)
    if demo:
        await seed_demo(db, branch, second)
    # __SEED_MASTER_DATA__  (call module seed functions here, e.g. await seed_customers(db))
    await db.commit()
