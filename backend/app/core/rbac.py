"""Role & permission catalogue.

Regenerate from the SRS "Role and Permission Matrix" (Section 16) with:
    python <skill>/scripts/gen_rbac.py srs/srs.json backend/app/core/rbac.py
then review by hand. Module keys are snake_case and must match:
  - require_permission("<module>", "<action>") in app/api/v1/*.py
  - `module` in frontend/src/lib/nav.ts
Flags: V=view C=create U=update D=delete A=approve J=reject P=process(post/issue/start/deliver)
       R=reverse X=cancel/void E=export/print M=manage(activate/import/configure)
"""
import re
from typing import Dict, List, Tuple

# Platform modules that every app has (do not remove).
CORE_MODULES: List[str] = ["dashboard", "users", "roles", "settings", "notifications", "reports"]

# Business modules from the SRS (one per SRS module M01..Mnn that needs its own permission).
BUSINESS_MODULES: List[str] = [
    # __BUSINESS_MODULES__
]

MODULES: List[str] = CORE_MODULES + [m for m in BUSINESS_MODULES if m not in CORE_MODULES]

# Role code -> (Name EN, Name KM, Description)
ROLE_DEFINITIONS: Dict[str, Tuple[str, str, str]] = {
    "SUPER_ADMIN": ("Super Administrator", "អ្នកគ្រប់គ្រងប្រព័ន្ធជាន់ខ្ពស់", "Full unrestricted system access & configuration"),
    "ADMIN": ("Administrator", "អ្នកគ្រប់គ្រង", "Organisation administration, users and settings"),
    "STAFF": ("Staff", "បុគ្គលិក", "Day-to-day operational user"),
}

DEFAULT_RBAC_MATRIX: Dict[str, Dict[str, str]] = {
    "SUPER_ADMIN": {m: "V,C,U,D,A,J,P,R,X,E,M" for m in MODULES},
    "ADMIN": {
        "dashboard": "V,E",
        "users": "V,C,U,M",
        "roles": "V,U,M",
        "settings": "V,U",
        "notifications": "V,C,U",
        "reports": "V,E",
    },
    "STAFF": {
        "dashboard": "V",
        "notifications": "V,U",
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
