"""Import every model module here so Base.metadata sees all tables (used by create_all and Alembic)."""
from app.models.auth import (
    Attachment,
    AuditLog,
    BackgroundJobRun,
    Branch,
    DocumentSequence,
    LoginHistory,
    Notification,
    RefreshToken,
    Role,
    RolePermission,
    SystemSetting,
    TaxCode,
    Tenant,
    User,
)
from app.models.messaging import MessageChannel, MessageDelivery

from app.models.org import ApprovalLimit, BranchGrant, ReceivingAccount, Terminal, TerminalPairing  # noqa: F401
from app.models.customers import (  # noqa: F401
    ConsentHistory, Customer, CustomerContact, CustomerDocument, CustomerRevision, DuplicateFlag,
)
from app.models.products import Asset, AssetHold, PriceVersion, Product  # noqa: F401
from app.models.plans import Plan, PlanVersion, Quote  # noqa: F401
from app.models.applications import Application, ApplicationDecision, Guarantor  # noqa: F401
from app.models.contracts import (  # noqa: F401
    Arrear, CalendarDay, Contract, Delivery, Deposit, Due, Schedule, Signature,
)
from app.models.payments import (  # noqa: F401
    Allocation, Credit, GatewayEvent, Intent, Payment, Receipt, Refund, RequestKey, Reversal, SandboxTransfer,
)
from app.models.finance import (  # noqa: F401
    BankBatch, CashMove, Journal, LedgerEntry, PeriodClose, ReportJob, Shift,
)
from app.models.settlement import (  # noqa: F401
    ChargePause, ChargeRule, ChargeWaiver, ClearanceCertificate, ContractClosure,
    DocumentRelease, LateAssessment, PayoffQuote, PayoffRebate,
)
from app.models.amendments import (  # noqa: F401
    Amendment, AssetReturn, LossCase,
)
from app.models.collections import (  # noqa: F401
    CollectionCase, ContactLog, DisputeCase, HardshipRequest, PaymentPromise, ReminderMessage,
)
from app.models.portal import (  # noqa: F401
    PortalDownloadToken, PortalEnrollment, PortalLink, PreservationHold,
    RecoveryCase, RetentionPolicy, SupportRequest, TelegramBotLink,
)
from app.models.integrations import (  # noqa: F401
    AccountingConnector, AccountingSyncBatch, DataSharingApproval, PaymentProviderConfig,
)
import app.models.immutable  # noqa: F401,E402
# __MODULE_MODEL_IMPORTS__  (add: from app.models.<module> import ...)

__all__ = [
    "Attachment",
    "AuditLog",
    "BackgroundJobRun",
    "Branch",
    "DocumentSequence",
    "LoginHistory",
    "MessageChannel",
    "MessageDelivery",
    "Notification",
    "RefreshToken",
    "Role",
    "RolePermission",
    "SystemSetting",
    "TaxCode",
    "Tenant",
    "User",
]
