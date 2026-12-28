"""SRS 20. Each report returns columns and rows; currencies are never added together."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Awaitable, Callable
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.applications import Application
from app.models.auth import AuditLog, Branch, User
from app.models.collections import DisputeCase, PaymentPromise
from app.models.contracts import Arrear, Contract, Deposit, Due, Schedule
from app.models.customers import Customer
from app.models.finance import BankBatch, CashMove, Shift
from app.models.org import ReceivingAccount, Terminal
from app.models.payments import Allocation, Credit, GatewayEvent, Payment, Refund, Reversal
from app.models.plans import Plan, PlanVersion, Quote
from app.services.arrears import BUCKETS
from app.services.clock import ZONE, aware, local_day, now
from app.services.money import ZERO, text

Result = tuple[list[str], list[list[Any]]]


class Ask:
    def __init__(self, db: AsyncSession, where: Callable, start: date, end: date, currency: str | None):
        self.db, self.where, self.start, self.end, self.currency = db, where, start, end, currency
        self.begin, self.until = datetime.combine(start, time.min, ZONE), datetime.combine(end + timedelta(days=1), time.min, ZONE)

    async def rows(self, stmt, branch, currency=None):
        if currency is not None and self.currency:
            stmt = stmt.where(currency == self.currency)
        return (await self.db.execute(self.where(stmt, branch))).all()

    async def codes(self) -> dict:
        return dict((await self.db.execute(select(Branch.id, Branch.code))).all())


def cash(value: Any, currency: str) -> str:
    return text(Decimal(value or 0), currency)


async def funnel(a: Ask) -> Result:
    codes, count = await a.codes(), defaultdict(lambda: defaultdict(int))
    for branch, status, moment in await a.rows(select(Application.branch_id, Application.status, Application.submitted_at).where(Application.submitted_at >= a.begin, Application.submitted_at < a.until), Application.branch_id):
        group = "decided" if status in ("APPROVED", "CONTRACTED", "REJECTED") else "pending" if status in ("SUBMITTED", "CHANGES_REQUESTED") else "withdrawn"
        key = (local_day(moment).strftime("%Y-%m"), codes[branch])
        count[key]["submitted"] += 1
        count[key][group] += 1
        count[key]["approved"] += status in ("APPROVED", "CONTRACTED")
    return ["Month", "Branch", "Submitted", "Pending", "Decided", "Approved", "Withdrawn"], [[*k, v["submitted"], v["pending"], v["decided"], v["approved"], v["withdrawn"]] for k, v in sorted(count.items())]


async def originations(a: Ask) -> Result:
    rows = await a.rows(select(Plan.code, Contract.currency, func.count(), func.sum(Contract.principal), func.sum(Contract.charge_total)).join(Quote, Quote.id == Contract.quote_id)
                        .join(PlanVersion, PlanVersion.id == Quote.plan_version_id).join(Plan, Plan.id == PlanVersion.plan_id).where(Contract.activated_at >= a.begin, Contract.activated_at < a.until)
                        .group_by(Plan.code, Contract.currency).order_by(Plan.code), Contract.branch_id, Contract.currency)
    return ["Plan", "Currency", "Agreements", "Principal", "Term charge"], [[p, c, n, cash(v, c), cash(t, c)] for p, c, n, v, t in rows]


async def deposits(a: Ask) -> Result:
    rows = await a.rows(select(Payment.business_date, Contract.contract_no, User.full_name_en, Payment.method, Payment.currency, Deposit.amount, Deposit.status, Deposit.disposition)
                        .join(Payment, Payment.id == Deposit.payment_id).join(Contract, Contract.id == Deposit.contract_id).outerjoin(User, User.id == Payment.created_by)
                        .where(Payment.business_date.between(a.start, a.end)).order_by(Payment.business_date, Contract.contract_no), Contract.branch_id, Payment.currency)
    return ["Date", "Agreement", "Received by", "Method", "Currency", "Deposit", "Status", "Disposition"], [[str(d), n, u, m, c, cash(v, c), s, x] for d, n, u, m, c, v, s, x in rows]


def _open_dues(a: Ask):
    return select(Due, Contract).join(Contract, Contract.id == Due.contract_id).join(Schedule, Schedule.id == Due.schedule_id).where(Schedule.status == "ACTIVE", Contract.status == "ACTIVE", Due.status != "PAID")


async def due_calendar(a: Ask) -> Result:
    total: dict = defaultdict(lambda: [0, ZERO, ZERO])
    for due, contract in await a.rows(_open_dues(a).where(Due.effective_date.between(a.start, a.end)), Contract.branch_id, Contract.currency):
        row = total[(due.effective_date, contract.currency)]
        row[0] += 1
        row[1] += due.open_principal
        row[2] += due.open_charge
    return ["Due date", "Week", "Currency", "Installments", "Principal", "Term charge", "Total"], \
        [[str(d), "{}-W{:02d}".format(*d.isocalendar()[:2]), c, n, cash(p, c), cash(t, c), cash(p + t, c)] for (d, c), (n, p, t) in sorted(total.items())]


async def aging(a: Ask) -> Result:
    codes = await a.codes()
    rows = await a.rows(select(Arrear.branch_id, Arrear.currency, Arrear.bucket, func.count(), func.sum(Arrear.overdue_amount), func.sum(Arrear.principal_outstanding), func.max(Arrear.days_past_due))
                        .group_by(Arrear.branch_id, Arrear.currency, Arrear.bucket), Arrear.branch_id, Arrear.currency)
    rows.sort(key=lambda r: (codes[r[0]], r[1], BUCKETS.index(r[2])))
    return ["Branch", "Currency", "Days past due", "Agreements", "Overdue amount", "Principal outstanding", "Oldest days"], [[codes[b], c, k, n, cash(o, c), cash(p, c), d] for b, c, k, n, o, p, d in rows]


async def at_risk(a: Ask) -> Result:
    """RPT-06: 31 days counts for the 30-day line, 30 days does not. No active principal = no percentage."""
    rows, out = await a.rows(select(Arrear.currency, Arrear.days_past_due, Arrear.principal_outstanding), Arrear.branch_id, Arrear.currency), []
    for c in [x for x in ("USD", "KHR") if not a.currency or x == a.currency]:
        active = sum((Decimal(p) for k, _, p in rows if k == c), ZERO)
        for threshold in (0, 30, 60, 90):
            risk = sum((Decimal(p) for k, d, p in rows if k == c and d > threshold), ZERO)
            out.append([c, f"> {threshold}", cash(risk, c), cash(active, c), f"{risk * 100 / active:.2f}" if active else "unavailable"])
    return ["Currency", "Days past due", "Principal at risk", "Active principal", "Percent"], out


async def receipts(a: Ask) -> Result:
    total: dict = defaultdict(lambda: [0, ZERO, ZERO])
    base = select(Payment.method, Terminal.code, Payment.currency, func.count(), func.sum(Payment.amount)).outerjoin(Shift, Shift.id == Payment.shift_id).outerjoin(Terminal, Terminal.id == Shift.terminal_id)
    group = (Payment.method, Terminal.code, Payment.currency)
    for m, t, c, n, v in await a.rows(base.where(Payment.business_date.between(a.start, a.end)).group_by(*group), Payment.branch_id, Payment.currency):
        total[(m, t or "-", c)][0] += n
        total[(m, t or "-", c)][1] += Decimal(v)
    for m, t, c, n, v in await a.rows(base.join(Reversal, Reversal.payment_id == Payment.id).where(Reversal.status == "APPROVED", Reversal.business_date.between(a.start, a.end)).group_by(*group), Payment.branch_id, Payment.currency):
        total[(m, t or "-", c)][2] += Decimal(v)
    return ["Method", "Desk", "Currency", "Payments", "Received", "Reversed", "Net"], [[*k, n, cash(v, k[2]), cash(r, k[2]), cash(v - r, k[2])] for k, (n, v, r) in sorted(total.items())]


async def allocation(a: Ask) -> Result:
    """RPT-08 and FR-072: received equals principal, charge, unused credit and refunds; the last column must be zero."""
    payments = await a.rows(select(Payment, Contract.contract_no).join(Contract, Contract.id == Payment.contract_id).where(Payment.business_date.between(a.start, a.end), Payment.purpose == "INSTALLMENT", Payment.status == "POSTED")
                            .order_by(Payment.created_at), Payment.branch_id, Payment.currency)
    mine = a.where(select(Payment.id), Payment.branch_id).where(Payment.business_date.between(a.start, a.end))
    parts: dict = defaultdict(lambda: ZERO)
    for pid, kind, v in (await a.db.execute(select(Allocation.payment_id, Allocation.kind, func.sum(Allocation.amount)).where(Allocation.payment_id.in_(mine)).group_by(Allocation.payment_id, Allocation.kind))).all():
        parts[(pid, kind)] = Decimal(v)
    left = {p: Decimal(v) for p, v in (await a.db.execute(select(Credit.payment_id, func.sum(Credit.remaining)).where(Credit.payment_id.in_(mine)).group_by(Credit.payment_id))).all()}
    paid_back = {p: Decimal(v) for p, v in (await a.db.execute(select(Credit.payment_id, func.sum(Refund.amount)).join(Refund, Refund.credit_id == Credit.id).where(Refund.status == "PAID", Credit.payment_id.in_(mine))
                                                               .group_by(Credit.payment_id))).all()}
    out = []
    for p, number in payments:
        c, x, y, k, r = p.currency, parts[(p.id, "PRINCIPAL")], parts[(p.id, "CHARGE")], left.get(p.id, ZERO), paid_back.get(p.id, ZERO)
        out.append([str(p.business_date), number, p.reference, c, cash(p.amount, c), cash(x, c), cash(y, c), cash(k, c), cash(r, c), cash(p.amount - x - y - k - r, c)])
    return ["Date", "Agreement", "Payment", "Currency", "Received", "Principal", "Term charge", "Unused credit", "Refunded", "Difference"], out


async def exceptions(a: Ask) -> Result:
    rows = await a.rows(select(GatewayEvent).where(GatewayEvent.status == "REVIEW").order_by(GatewayEvent.created_at), GatewayEvent.branch_id, GatewayEvent.currency)
    return ["Provider", "Transfer", "Reference", "Reason", "Currency", "Amount", "Settled at", "Age in days"], \
        [[e.provider, e.provider_tx, e.reference, e.review_reason, e.currency, cash(e.amount, e.currency) if e.currency in ("USD", "KHR") else str(e.amount), aware(e.settled_at).astimezone(ZONE).strftime("%Y-%m-%d %H:%M"),
          (now() - aware(e.settled_at)).days] for (e,) in rows]


async def adjustments(a: Ask) -> Result:
    names = dict((await a.db.execute(select(User.id, User.full_name_en))).all())
    out = [[str(d), "REVERSAL", n, c, cash(v, c), r, names.get(u)] for d, n, c, v, r, u in await a.rows(
        select(Reversal.business_date, Contract.contract_no, Payment.currency, Payment.amount, Reversal.reason, Reversal.decided_by).join(Payment, Payment.id == Reversal.payment_id).join(Contract, Contract.id == Payment.contract_id)
        .where(Reversal.status == "APPROVED", Reversal.business_date.between(a.start, a.end)), Reversal.branch_id, Payment.currency)]
    out += [[str(d), "REFUND", n, c, cash(v, c), r, names.get(u)] for d, n, c, v, r, u in await a.rows(
        select(Refund.business_date, Contract.contract_no, Refund.currency, Refund.amount, Refund.reason, Refund.approved_by).join(Contract, Contract.id == Refund.contract_id)
        .where(Refund.status == "PAID", Refund.business_date.between(a.start, a.end)), Refund.branch_id, Refund.currency)]
    return ["Date", "Type", "Agreement", "Currency", "Amount", "Reason", "Approved by"], sorted(out)


async def bank(a: Ask) -> Result:
    rows = await a.rows(select(BankBatch, ReceivingAccount.bank_name).join(ReceivingAccount, ReceivingAccount.id == BankBatch.receiving_account_id).where(BankBatch.value_date.between(a.start, a.end))
                        .order_by(BankBatch.value_date), BankBatch.branch_id, BankBatch.currency)
    return ["Date", "Bank", "Statement", "Currency", "Gross", "Fees", "Refunds", "Expected", "Deposited", "Difference", "Status"], \
        [[str(b.value_date), n, b.batch_no, b.currency, *[cash(getattr(b, k), b.currency) for k in ("gross", "fees", "refunds", "expected", "deposited", "variance")], b.status] for b, n in rows]


async def drawer(a: Ask) -> Result:
    rows = await a.rows(select(Shift, User.full_name_en).join(User, User.id == Shift.cashier_id).where(Shift.business_date.between(a.start, a.end), Shift.status != "OPEN").order_by(Shift.business_date, Shift.shift_no),
                        Shift.branch_id, Shift.currency)
    moves: dict = defaultdict(lambda: ZERO)
    for shift_id, kind, v in await a.rows(select(CashMove.shift_id, CashMove.kind, func.sum(CashMove.amount)).join(Shift, Shift.id == CashMove.shift_id)
                                         .where(CashMove.status == "CONFIRMED", Shift.business_date.between(a.start, a.end)).group_by(CashMove.shift_id, CashMove.kind), Shift.branch_id):
        moves[(shift_id, kind)] = Decimal(v)
    out = []
    for s, name in rows:
        drops, other = moves[(s.id, "DROP")], moves[(s.id, "FLOAT_IN")] - moves[(s.id, "PAID_OUT")] - moves[(s.id, "REFUND")]
        out.append([str(s.business_date), s.shift_no, name, s.currency, *[cash(v, s.currency) for v in (s.opening_float, s.expected - s.opening_float + drops - other, drops, other, s.expected, s.counted, s.variance)], s.status])
    return ["Date", "Drawer", "Cashier", "Currency", "Float", "Net receipts", "To the safe", "Other movements", "Expected", "Counted", "Difference", "Status"], out


async def portfolio(a: Ask) -> Result:
    """FR-121: drafts and applications are not in here, so they cannot add principal."""
    codes = await a.codes()
    rows = await a.rows(select(Contract, Customer.customer_no, Arrear).join(Customer, Customer.id == Contract.customer_id).outerjoin(Arrear, Arrear.contract_id == Contract.id)
                        .where(Contract.status != "ISSUED", Contract.signed_at >= a.begin, Contract.signed_at < a.until).order_by(Contract.contract_no), Contract.branch_id, Contract.currency)
    return ["Branch", "Agreement", "Customer", "Status", "Currency", "Principal", "Outstanding", "Overdue amount", "Days past due", "Signed", "Delivered"], \
        [[codes[c.branch_id], c.contract_no, k, "OVERDUE" if r and r.days_past_due else c.status, c.currency, cash(c.principal, c.currency), cash(r.principal_outstanding if r else 0, c.currency),
          cash(r.overdue_amount if r else 0, c.currency), r.days_past_due if r else 0, str(local_day(c.signed_at)), str(local_day(c.activated_at)) if c.activated_at else None] for c, k, r in rows]


async def audit_events(a: Ask) -> Result:
    names = dict((await a.db.execute(select(User.id, User.username))).all())
    rows = (await a.db.execute(select(AuditLog).where(AuditLog.created_at >= a.begin, AuditLog.created_at < a.until).order_by(AuditLog.created_at.desc()).limit(20000))).scalars()
    return ["Time", "User", "Role", "Action", "Record", "Reason"], [[aware(x.created_at).astimezone(ZONE).strftime("%Y-%m-%d %H:%M:%S"), names.get(x.user_id), x.role_code, x.action, x.entity_type, x.reason] for x in rows]


async def collector_results(a: Ask) -> Result:
    """FR-122: Separates promised amounts, actual verified collections, reversals, and disputed balances."""
    branches = dict((await a.db.execute(select(Branch.id, Branch.code))).all())
    promised: dict[tuple, Decimal] = {}
    for bid, cur, amt in (await a.db.execute(a.where(select(PaymentPromise.branch_id, PaymentPromise.currency, func.sum(PaymentPromise.promised_amount))
                                                     .where(PaymentPromise.promised_on >= a.start, PaymentPromise.promised_on <= a.end)
                                                     .group_by(PaymentPromise.branch_id, PaymentPromise.currency), PaymentPromise.branch_id))).all():
        if not a.currency or cur == a.currency:
            promised[(bid, cur)] = Decimal(amt or 0)
    collected: dict[tuple, Decimal] = {}
    reversed_amt: dict[tuple, Decimal] = {}
    for bid, cur, status, amt in (await a.db.execute(a.where(select(Payment.branch_id, Payment.currency, Payment.status, func.sum(Payment.amount))
                                                             .where(Payment.business_date >= a.start, Payment.business_date <= a.end, Payment.purpose != "DEPOSIT")
                                                             .group_by(Payment.branch_id, Payment.currency, Payment.status), Payment.branch_id))).all():
        if not a.currency or cur == a.currency:
            if status == "POSTED":
                collected[(bid, cur)] = Decimal(amt or 0)
            elif status == "REVERSED":
                reversed_amt[(bid, cur)] = Decimal(amt or 0)
    disputed: dict[tuple, Decimal] = {}
    for bid, cur, amt in (await a.db.execute(a.where(select(DisputeCase.branch_id, DisputeCase.currency, func.sum(DisputeCase.disputed_amount))
                                                     .where(DisputeCase.status.in_(("OPEN", "UNDER_REVIEW")))
                                                     .group_by(DisputeCase.branch_id, DisputeCase.currency), DisputeCase.branch_id))).all():
        if not a.currency or cur == a.currency:
            disputed[(bid, cur)] = Decimal(amt or 0)
    keys = sorted(set(promised) | set(collected) | set(reversed_amt) | set(disputed), key=lambda k: (branches.get(k[0], ""), k[1]))
    rows = [[branches.get(bid, "-"), cur, text(promised.get((bid, cur), ZERO), cur), text(collected.get((bid, cur), ZERO), cur),
             text(reversed_amt.get((bid, cur), ZERO), cur), text(disputed.get((bid, cur), ZERO), cur)] for bid, cur in keys]
    return ["Branch", "Currency", "Promised", "Collected", "Reversed", "Disputed"], rows


# code -> (name, function, date basis, permission needed besides reports)
REPORTS: dict[str, tuple[str, Callable[[Ask], Awaitable[Result]], str, str]] = {
    "portfolio": ("Portfolio", portfolio, "Signing date", "contracts"),
    "rpt-01": ("Application funnel", funnel, "Submission date", "applications"),
    "rpt-02": ("Originations", originations, "Delivery date", "contracts"),
    "rpt-03": ("Deposit journal", deposits, "Posting date", "payments"),
    "rpt-04": ("Due calendar", due_calendar, "Effective due date", "schedules"),
    "rpt-05": ("Aging", aging, "Today", "arrears"),
    "rpt-06": ("Portfolio at risk", at_risk, "Today", "arrears"),
    "rpt-07": ("Receipts", receipts, "Posting date", "payments"),
    "rpt-08": ("Allocation", allocation, "Posting date", "payments"),
    "rpt-10": ("Transfers in review", exceptions, "Today", "payments"),
    "rpt-11": ("Adjustments", adjustments, "Posting date", "adjustments"),
    "rpt-14": ("Bank deposits", bank, "Value date", "finance"),
    "rpt-15": ("Drawers", drawer, "Posting date", "drawers"),
    "rpt-16": ("Audit", audit_events, "Event time", "settings"),
    "rpt-17": ("Collector results", collector_results, "Posting / promise date", "collections"),
}
