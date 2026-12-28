"""SRS 8.1: the authoritative calculation. Pure functions, no database; the quote, the document and the ledger all use this."""
from calendar import monthrange
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Context, Decimal, localcontext

from app.core.exceptions import unprocessable
from app.services.money import ZERO, round_money

METHODS = {"ZERO": "NONE", "FLAT": "TOTAL_TERM", "REDUCING": "PER_PERIOD"}  # method -> the only rate unit it accepts
FREQUENCIES = ("MONTHLY", "WEEKLY")


@dataclass(frozen=True)
class Row:
    ordinal: int
    due_date: date
    effective_date: date
    opening: Decimal
    principal: Decimal
    charge: Decimal
    closing: Decimal

    @property
    def payment(self) -> Decimal:
        return self.principal + self.charge


def _invalid(message: str, message_km: str = "កាលវិភាគបង់រំលស់មិនត្រឹមត្រូវ"):
    return unprocessable("INVALID_SCHEDULE", message, message_km)


def due_date(anchor: date, index: int, frequency: str) -> date:
    """FR-053: always counted from the anchor, so a short month never moves the later dates."""
    if frequency == "WEEKLY":
        return anchor + timedelta(days=7 * index)
    month = anchor.month - 1 + index
    year, month = anchor.year + month // 12, month % 12 + 1
    return date(year, month, min(anchor.day, monthrange(year, month)[1]))


def shift_holiday(day: date, holidays: Collection[date], policy: str) -> date:
    if policy == "NEXT_BUSINESS_DAY":
        while day in holidays:
            day += timedelta(days=1)
    return day


def _shares(total: Decimal, count: int, currency: str) -> list[Decimal]:
    share = round_money(total / count, currency)
    return [share] * (count - 1) + [total - share * (count - 1)]


def build(principal: Decimal, count: int, method: str, rate: Decimal, currency: str, anchor: date, frequency: str,
          holidays: Collection[date] = (), holiday_policy: str = "NONE") -> list[Row]:
    if count < 1:
        raise _invalid("The number of installments must be at least 1")
    if principal <= 0:
        raise _invalid("Nothing is left to finance. Use an ordinary cash sale")
    if method not in METHODS or frequency not in FREQUENCIES or rate < 0:
        raise _invalid("Unknown calculation method, frequency or rate")
    with localcontext(Context(prec=34)):
        if method == "REDUCING" and rate > 0:
            payment = round_money(principal * rate / (1 - (1 + rate) ** -count), currency)
            principals, charges, balance = [], [], principal
            for index in range(count):
                charge = round_money(balance * rate, currency)
                part = balance if index == count - 1 else payment - charge
                if part <= 0:
                    raise _invalid("The payment does not cover the charge")
                principals.append(part)
                charges.append(charge)
                balance -= part
        else:
            total_charge = round_money(principal * rate, currency) if method == "FLAT" else ZERO
            principals, charges = _shares(principal, count, currency), _shares(total_charge, count, currency)
        rows, balance = [], principal
        for index, (part, charge) in enumerate(zip(principals, charges)):
            day = due_date(anchor, index, frequency)
            rows.append(Row(index + 1, day, shift_holiday(day, holidays, holiday_policy), balance, part, charge, balance - part))
            balance -= part
    check_integrity(rows, principal)
    return rows


def check_integrity(rows: list, principal: Decimal) -> None:
    """FR-055. Also run on the stored rows before an agreement becomes active."""
    balance = principal
    for number, row in enumerate(rows, start=1):
        if row.ordinal != number or row.opening != balance or row.principal < 0 or row.charge < 0 or row.principal + row.charge <= 0 \
                or row.closing != row.opening - row.principal:
            raise _invalid(f"Row {number} of the schedule does not add up")
        balance = row.closing
    if not rows or balance != 0 or sum((r.principal for r in rows), ZERO) != principal:
        raise _invalid("The principal parts do not add up to the financed amount")
