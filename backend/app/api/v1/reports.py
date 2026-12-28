"""OPS: reports and controlled exports (FR-121, FR-123, SRS 20)."""
import csv
from datetime import date
import io
import uuid
from typing import Any, Optional
from fastapi import APIRouter, Depends, Request, Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.org import Body
from app.core.database import get_db
from app.core.deps import CurrentUser, record_denial, require_permission
from app.core.exceptions import conflict, not_found, unprocessable
from app.core.scope import Scope, get_scope
from app.models.auth import Branch
from app.models.finance import ReportJob
from app.schemas.common import ok
from app.services.clock import ZONE, aware, now, today
from app.services.money import check_currency
from app.services.reports import REPORTS, Ask
from app.services.storage_service import load_object, store_object
from app.services.store import audit

router = APIRouter(tags=["Reports"])
TYPES = {"csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def _allowed(user: CurrentUser, code: str) -> bool:
    return code in REPORTS and user.has_permission(REPORTS[code][3], "view")


async def _run(db: AsyncSession, user: CurrentUser, scope: Scope, code: str, start: Optional[date], end: Optional[date], currency: Optional[str]) -> dict:
    if not _allowed(user, code):
        raise not_found("Report")
    if code == "rpt-16" and scope.branches is not None:
        raise not_found("Report")  # the audit trail has no branch, so it needs every branch
    end = end or today()
    start = start or end.replace(day=1)
    if start > end or (end - start).days > 366:
        raise unprocessable("INVALID_DATES", "Choose a period of at most one year", "សូមជ្រើសរើសរយៈពេលមិនលើសពីមួយឆ្នាំ")
    if currency:
        check_currency(currency)
    name, run, basis, _ = REPORTS[code]
    headers, rows = await run(Ask(db, scope.where, start, end, currency))
    ids = [scope.chosen] if scope.chosen else sorted(scope.branches, key=str) if scope.branches is not None else None
    codes = "All" if ids is None else ", ".join((await db.execute(select(Branch.code).where(Branch.id.in_(ids)).order_by(Branch.code))).scalars())
    return {"code": code, "name": name, "headers": headers, "rows": rows, "start": start.isoformat(), "end": end.isoformat(), "currency": currency, "date_basis": basis, "branches": codes,
            "cutoff": now().isoformat(), "timezone": "Asia/Phnom_Penh", "branch_ids": [str(i) for i in ids] if ids is not None else None}


@router.get("/reports")
async def list_reports(user: CurrentUser = Depends(require_permission("reports", "view")), scope: Scope = Depends(get_scope)):
    return ok([{"code": c, "name": r[0], "date_basis": r[2]} for c, r in REPORTS.items() if _allowed(user, c) and (c != "rpt-16" or scope.branches is None)])


@router.get("/reports/{code}")
async def run_report(code: str, start: Optional[date] = None, end: Optional[date] = None, currency: Optional[str] = None, user: CurrentUser = Depends(require_permission("reports", "view")),
                     scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    return ok(await _run(db, user, scope, code, start, end, currency or None))


def _literal(value: Any) -> Any:
    """FR-123: a name like "=HYPERLINK(...)" stays text when the file is opened."""
    if isinstance(value, str) and value[:1] in "=+-@\t\r" and not _is_number(value):
        return "'" + value
    return value


def _is_number(value: str) -> bool:
    return value.lstrip("-").replace(".", "", 1).isdigit()


def _facts(r: dict) -> list[list[str]]:
    return [["Report", r["name"]], ["Period", f"{r['start']} - {r['end']} ({r['date_basis']})"], ["Cutoff", f"{aware(now()).astimezone(ZONE):%Y-%m-%d %H:%M:%S} {r['timezone']}"], ["Currency", r["currency"] or "All, listed separately"], ["Branches", r["branches"]]]


def _csv(r: dict) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerows([*_facts(r), [], r["headers"], *[[_literal(v) for v in row] for row in r["rows"]]])
    return out.getvalue().encode("utf-8-sig")  # Excel needs the mark to read Khmer


def _xlsx(r: dict) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = r["name"][:31]
    for line in [*_facts(r), [], r["headers"]]:
        sheet.append(line)
    head = sheet.max_row
    for cell in sheet[head]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", start_color="0F172A")
    for number, row in enumerate(r["rows"], start=head + 1):
        for column, value in enumerate(row, start=1):
            cell = sheet.cell(number, column)
            if isinstance(value, str) and _is_number(value) and r["headers"][column - 1] in MONEY:
                cell.value, cell.number_format = float(value) if "." in value else int(value), "#,##0.00" if "." in value else "#,##0"
            else:
                cell.value = value
                if isinstance(value, str):
                    cell.data_type = "s"  # never a formula
    for column in range(1, len(r["headers"]) + 1):
        width = max([len(str(r["headers"][column - 1]))] + [len(str(row[column - 1] or "")) for row in r["rows"][:500]])
        sheet.column_dimensions[get_column_letter(column)].width = min(max(width + 3, 12), 45)
    sheet.freeze_panes = f"A{head + 1}"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


MONEY = {"Principal", "Term charge", "Deposit", "Total", "Overdue amount", "Principal outstanding", "Principal at risk", "Active principal", "Percent", "Received", "Reversed", "Net", "Unused credit", "Refunded", "Difference",
         "Amount", "Gross", "Fees", "Refunds", "Expected", "Deposited", "Float", "Net receipts", "To the safe", "Other movements", "Counted", "Outstanding", "Promised", "Collected", "Disputed"}


class JobIn(Body):
    report: str
    format: str = Field(..., pattern="^(csv|xlsx)$")
    start: Optional[date] = None
    end: Optional[date] = None
    currency: Optional[str] = None


@router.post("/report-jobs", status_code=201)
async def create_export(body: JobIn, request: Request, user: CurrentUser = Depends(require_permission("reports", "export")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """API-OPS-01"""
    r = await _run(db, user, scope, body.report, body.start, body.end, body.currency or None)
    data = _csv(r) if body.format == "csv" else _xlsx(r)
    key = f"exports/{uuid.uuid4()}.{body.format}"
    job = ReportJob(report=body.report, format=body.format, requester_id=user.id, branch_ids=r["branch_ids"], filters={"start": r["start"], "end": r["end"], "currency": r["currency"]}, cutoff=now(),
                    row_count=len(r["rows"]), object_key=key, storage_backend=await store_object(key, data, TYPES[body.format]), created_by=user.id)
    db.add(job)
    await db.flush()
    await audit(db, request, user, "EXPORT", job, new={"report": body.report, "rows": job.row_count, "branches": r["branches"]})
    await db.commit()
    return ok({"id": str(job.id), "rows": job.row_count, "file_name": f"{body.report}_{r['start']}_{r['end']}.{body.format}"})


@router.get("/report-jobs/{job_id}/download")
async def download_export(job_id: uuid.UUID, request: Request, user: CurrentUser = Depends(require_permission("reports", "export")), scope: Scope = Depends(get_scope), db: AsyncSession = Depends(get_db)):
    """FR-123: only the requester, only while the permission and every branch in the file are still granted."""
    job = await db.get(ReportJob, job_id)
    if not job or job.requester_id != user.id:
        raise not_found("Export")
    lost = scope.branches is not None and (job.branch_ids is None or any(uuid.UUID(b) not in scope.branches for b in job.branch_ids))
    if lost or not _allowed(user, job.report):
        await record_denial(request, user, f"export {job.report}: access was withdrawn")
        raise not_found("Export")
    data = await load_object(job.object_key, job.storage_backend)
    if data is None:
        raise conflict("FILE_MISSING", "The stored file cannot be read", "មិនអាចអានឯកសារបានទេ")
    await audit(db, request, user, "DOWNLOAD", job)
    await db.commit()
    return Response(data, media_type=TYPES[job.format], headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="{job.report}.{job.format}"'})
