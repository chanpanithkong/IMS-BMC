"""FR-110: balanced journals, one per source event, never in a signed day."""
from datetime import date
from decimal import Decimal
import uuid
from typing import Any, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import conflict, unprocessable
from app.models.auth import Branch
from app.models.finance import Journal, LedgerEntry, PeriodClose
from app.services.clock import today
from app.services.money import ZERO
from app.services.store import branch_number

# Appendix F: the controller approves the actual chart; these codes are the proposal
ACCOUNTS = {
    "1010": "Cash in drawers", "1020": "Safe", "1030": "Bank", "1040": "KHQR clearing", "1090": "Correction clearing",
    "1200": "Principal receivable", "1210": "Charge receivable", "1220": "Late charge receivable", "1290": "Allowance for credit losses",
    "1300": "Returned goods inventory",
    "2100": "Customer deposits", "2110": "Customer credits", "2200": "Unearned term charge",
    "4000": "Sales of goods", "4100": "Late charge income", "4200": "Early settlement rebate", "4900": "Retained deposits",
    "6100": "Provider fees", "6200": "Cash over and short", "6300": "Credit loss write-off", "6400": "Late charge waivers",
}
CASH, SAFE, BANK, KHQR, CLEARING = "1010", "1020", "1030", "1040", "1090"
PRINCIPAL, CHARGE, LATE_FEE, LOSS_ALLOWANCE, RETURNED_INVENTORY = "1200", "1210", "1220", "1290", "1300"
DEPOSITS, CREDITS, UNEARNED, SALES, LATE_INCOME, REBATE, RETAINED, FEES, OVER_SHORT, CREDIT_LOSS, FEE_WAIVER = \
    "2100", "2110", "2200", "4000", "4100", "4200", "4900", "6100", "6200", "6300", "6400"


async def assert_open_day(db: AsyncSession, branch_id: uuid.UUID, day: date) -> None:
    if await db.scalar(select(PeriodClose.id).where(PeriodClose.branch_id == branch_id, PeriodClose.business_date == day)):
        raise conflict("PERIOD_CLOSED", f"{day} is signed and closed for this branch. Post on the next open day", "ថ្ងៃនេះត្រូវបានបិទបញ្ជីរួចហើយ")


async def post_journal(db: AsyncSession, *, branch_id: uuid.UUID, currency: str, source_type: str, source_id: Any, memo: str,
                       lines: list[tuple[str, Decimal, Decimal]], contract_id: Optional[uuid.UUID] = None,
                       corrects_id: Optional[uuid.UUID] = None, user_id: Optional[uuid.UUID] = None) -> Journal:
    lines = [line for line in lines if line[1] or line[2]]
    debit, credit = sum((l[1] for l in lines), ZERO), sum((l[2] for l in lines), ZERO)
    if len(lines) < 2 or debit != credit or any(d < 0 or c < 0 or (d and c) for _, d, c in lines) or any(a not in ACCOUNTS for a, _, _ in lines):
        raise unprocessable("UNBALANCED_JOURNAL", f"Debit {debit} and credit {credit} must be equal", "ឥណពន្ធ និងឥណទានត្រូវតែស្មើគ្នា")
    day = today()
    # Shared lock: signing the day (which locks the branch) waits for postings under way, and later ones see it closed
    await db.execute(select(Branch.id).where(Branch.id == branch_id).with_for_update(read=True))
    await assert_open_day(db, branch_id, day)
    journal = Journal(journal_no=await branch_number(db, branch_id, "JRN"), branch_id=branch_id, business_date=day, currency=currency,
                      source_type=source_type, source_id=str(source_id), memo=memo[:200], corrects_id=corrects_id, created_by=user_id)
    db.add(journal)
    await db.flush()
    db.add_all([LedgerEntry(journal_id=journal.id, account=a, debit=d, credit=c, contract_id=contract_id, created_by=user_id) for a, d, c in lines])
    await db.flush()
    return journal
