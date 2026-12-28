"""Role & permission catalogue, from SRS section 16 (access matrix).

Flags: V=view C=create U=update D=delete A=approve J=reject P=process(post/issue/reveal/deliver)
       R=reverse X=cancel/void E=export/print M=manage(implies every action on the module)

SRS 16: the platform administrator runs the service but has no standing access to customer records and no finance
approval authority. SUPER_ADMIN therefore passes every check on CORE_MODULES only; for the business modules it needs
a flag like everybody else (core/deps.py, components/auth-provider.tsx).
"""
import re
from typing import Dict, List, Tuple

CORE_MODULES: List[str] = ["dashboard", "users", "roles", "settings", "notifications", "reports"]

BUSINESS_MODULES: List[str] = [
    "org",           # ORG branches, merchant accounts, cash desks, grants, approval limits
    "customers",     # CUS (process = reveal identifiers and open identity documents)
    "products",      # SKU
    "plans",         # PLN plan versions
    "quotes",        # PLN quotations
    "applications",  # APP
    "contracts",     # CTR
    "deliveries",    # CTR handover and delivery
    "schedules",     # SCH and the holiday calendar
    "payments",      # PAY (process = reconcile provider events, manual receipts)
    "adjustments",   # ALC credits, refunds and reversals
    "arrears",       # ARR (includes late charges, waivers, pauses)
    "collections",   # COL work queue, contacts, promises, disputes, hardship, reminders
    "settlements",   # SET early payoff quotes, rebates, closure, clearance, release
    "amendments",    # AMD rescheduling, returned assets, loss review
    "portal",        # WEB customer portal enrollments, bot links, support requests
    "integrations",  # Phase 3: data-sharing approvals, external accounting connectors, payment providers
    "drawers",       # FIN shifts and cash movements
    "finance",       # FIN bank match, period close, journal
    # __BUSINESS_MODULES__
]

MODULES: List[str] = CORE_MODULES + [m for m in BUSINESS_MODULES if m not in CORE_MODULES]

# Role code -> (Name EN, Name KM, Description)
ROLE_DEFINITIONS: Dict[str, Tuple[str, str, str]] = {
    "SUPER_ADMIN": ("Platform Administrator", "អ្នកគ្រប់គ្រងប្រព័ន្ធ", "Runs the service. No customer documents, no finance approval"),
    "OWNER": ("Owner", "ម្ចាស់អាជីវកម្ម", "Product settings and authorised reports. No self-approval"),
    "SALES": ("Sales Officer", "មន្ត្រីលក់", "Customer, quote and application drafts"),
    "INVENTORY": ("Inventory Officer", "មន្ត្រីស្តុក", "Units, reservations and handover evidence"),
    "CREDIT_REVIEWER": ("Credit Reviewer", "អ្នកពិនិត្យឥណទាន", "Reviews customers and applications"),
    "BRANCH_MANAGER": ("Branch Manager", "ប្រធានសាខា", "Issues contracts and authorises delivery"),
    "CASHIER": ("Cashier", "បេឡាករ", "Assigned drawer and receipts"),
    "COLLECTOR": ("Collector", "អ្នកតាមដានបំណុល", "Overdue agreements, collection work queue, promises and respectful outreach"),
    "FINANCE_MANAGER": ("Finance Manager", "ប្រធានហិរញ្ញវត្ថុ", "Plans, approvals, payoff closure, loss review and period close"),
    "ACCOUNTANT": ("Accountant", "គណនេយ្យករ", "Reconciles transfers, adjustments, recoveries and bank deposits"),
    "CUSTOMER": ("Customer", "អតិថិជន", "Self-service portal access to own agreements, receipts and support"),
}

DEFAULT_RBAC_MATRIX: Dict[str, Dict[str, str]] = {
    "SUPER_ADMIN": {**{m: "V,C,U,D,A,J,P,R,X,E,M" for m in CORE_MODULES}, "org": "V,C,U,P", "integrations": "V,C,U,P"},
    "OWNER": {
        "dashboard": "V,E", "users": "V,C,U", "roles": "V", "settings": "V,U", "notifications": "V,U", "reports": "V,E",
        "org": "V,C,U,A,J,P", "customers": "V", "products": "V,C,U,A,J,P", "plans": "V,A,J", "quotes": "V",
        "applications": "V,A,J", "contracts": "V,E", "deliveries": "V", "schedules": "V,E", "payments": "V,E",
        "adjustments": "V,A,J", "arrears": "V,A,J,E", "collections": "V,A,J,E", "settlements": "V,A,J,P,E",
        "amendments": "V,A,J,E", "portal": "V,E", "integrations": "V,C,U,A,J,P,E", "drawers": "V,A", "finance": "V,A,E",
    },
    "SALES": {
        "dashboard": "V", "notifications": "V,U", "customers": "V,C,U,P", "products": "V,P", "plans": "V",
        "quotes": "V,C,U,E", "applications": "V,C,U,X", "contracts": "V", "schedules": "V", "portal": "V,C",
    },
    "INVENTORY": {
        "dashboard": "V", "notifications": "V,U", "products": "V,C,U,P", "contracts": "V", "deliveries": "V,C",
        "amendments": "V,C,U",
    },
    "CREDIT_REVIEWER": {
        "dashboard": "V", "notifications": "V,U", "customers": "V,A,J,P", "products": "V", "plans": "V", "quotes": "V",
        "applications": "V,A,J", "contracts": "V", "schedules": "V", "arrears": "V,A,J",
        "collections": "V,A,J", "amendments": "V,C,U,A,J,P",
    },
    "BRANCH_MANAGER": {
        "dashboard": "V", "notifications": "V,U", "reports": "V,E", "org": "V", "customers": "V,C,U,A,J,P",
        "products": "V,P", "plans": "V", "quotes": "V,C,U,E", "applications": "V", "contracts": "V,C,P,X,E",
        "deliveries": "V,C,P", "schedules": "V,E", "payments": "V,E", "adjustments": "V,C",
        "arrears": "V,C,E", "collections": "V,C,U,A,J,P,E", "settlements": "V,C,P,E", "amendments": "V,C,U,P",
        "portal": "V,C,U,P", "drawers": "V,A",
    },
    "CASHIER": {
        "dashboard": "V", "notifications": "V,U", "customers": "V", "contracts": "V", "schedules": "V",
        "payments": "V,C,E", "adjustments": "V,C", "settlements": "V,C,P", "drawers": "V,C,P",
    },
    "COLLECTOR": {
        "dashboard": "V", "notifications": "V,U", "customers": "V", "contracts": "V", "schedules": "V",
        "payments": "V", "arrears": "V,C", "collections": "V,C,U,P", "amendments": "V,C", "portal": "V,U",
    },
    "FINANCE_MANAGER": {
        "dashboard": "V,E", "notifications": "V,U", "reports": "V,E", "org": "V,A,J", "customers": "V",
        "products": "V,C,U,A,J", "plans": "V,C,U,A,J", "quotes": "V", "applications": "V,A,J", "contracts": "V,E",
        "schedules": "V,C,U,A,E", "payments": "V,E", "adjustments": "V,C,A,J", "arrears": "V,C,U,A,J,P,E",
        "collections": "V,A,J,E", "settlements": "V,C,U,A,J,P,E", "amendments": "V,C,U,A,J,P,E",
        "portal": "V,U,P", "integrations": "V,C,U,A,J,P,E", "drawers": "V,A", "finance": "V,C,A,P,E",
    },
    "ACCOUNTANT": {
        "dashboard": "V", "notifications": "V,U", "reports": "V,E", "org": "V,C", "customers": "V", "contracts": "V,E",
        "schedules": "V,E", "payments": "V,P,E", "adjustments": "V,C,P", "arrears": "V,C,E,P",
        "collections": "V,E", "settlements": "V,C,P,E", "amendments": "V,C,P,E", "portal": "V,U",
        "integrations": "V,C,U,P,E", "drawers": "V,A", "finance": "V,C,P,E",
    },
    "CUSTOMER": {
        "portal": "V,C,U",
    },
}


def parse_flags(flag_str: str) -> dict[str, bool]:
    """Accepts "V,C,U" or compact SRS form "VCUDAJPXE"; dashes/blank mean no access."""
    flags = set(re.sub(r"[^VCUDAJPRXEM]", "", (flag_str or "").upper()))
    return {
        "can_view": "V" in flags,
        "can_create": "C" in flags,
        "can_update": "U" in flags,
        "can_delete": "D" in flags,
        "can_approve": "A" in flags,
        "can_reject": "J" in flags,
        "can_process": "P" in flags,
        "can_reverse": "R" in flags,
        "can_cancel": "X" in flags,
        "can_export": "E" in flags,
        "can_manage": "M" in flags,
    }
