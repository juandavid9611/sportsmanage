"""Resumen financiero del CLUB (`GET /finance/summary`): KPIs of a period, the previous period and 12 months of
history, computed in the API (the browser never downloads the rows), and the movements it adds up
(`GET /finance/movements`). Any admin of at least one category of the club; `workspace_id` (the club category) and
`bank_account_id` only narrow the numbers.
"""
from fastapi import APIRouter, Depends, Query

from auth import ClubFinanceAdminChecker, get_account_id
from core.finance_summary import MAX_MOVEMENTS_PAGE, MOVEMENTS_PAGE
from di import get_finance_summary_service
from services.finance_summary_service import FinanceSummaryService

router = APIRouter(
    prefix="/finance",
    tags=["finance"],
    dependencies=[Depends(ClubFinanceAdminChecker())],
)


@router.get("/summary")
async def get_finance_summary(
    date_from: str | None = Query(None, description="YYYY-MM-DD (with date_to); default: the current month"),
    date_to: str | None = Query(None, description="YYYY-MM-DD, inclusive"),
    workspace_id: str | None = Query(None, description="Only this category of the club"),
    bank_account_id: str | None = Query(None, description="Only this bank account"),
    account_id: str = Depends(get_account_id),
    svc: FinanceSummaryService = Depends(get_finance_summary_service),
):
    return svc.get(account_id, date_from=date_from, date_to=date_to, workspace_id=workspace_id or None,
                   bank_account_id=bank_account_id or None)


@router.get("/movements")
async def list_finance_movements(
    date_from: str | None = Query(None, description="YYYY-MM-DD (with date_to); default: the current month"),
    date_to: str | None = Query(None, description="YYYY-MM-DD, inclusive"),
    workspace_id: str | None = Query(None, description="Only this category of the club"),
    bank_account_id: str | None = Query(None, description="Only this bank account"),
    kind: str | None = Query(None, description="charge,income,expense (comma separated); default: all"),
    type: str | None = Query(None, description="Only this charge type, income category or expense category"),
    limit: int = Query(MOVEMENTS_PAGE, description=f"Rows, 1-{MAX_MOVEMENTS_PAGE} (default: the cap)"),
    cursor: str | None = Query(None, description="next_cursor of the previous page"),
    account_id: str = Depends(get_account_id),
    svc: FinanceSummaryService = Depends(get_finance_summary_service),
):
    """The money that entered or left the accounts in the period by the day it moved (the rows the summary adds
    up): `{items, totals, next_cursor, period}`, newest first. One request answers the screen: up to the cap, with
    `totals` (and `totals.count`) over everything that matches; `next_cursor` is set only when there are more."""
    kinds = [k.strip() for k in kind.split(",")] if kind else None
    return svc.movements(account_id, date_from=date_from, date_to=date_to, workspace_id=workspace_id or None,
                         bank_account_id=bank_account_id or None, kinds=kinds, type_key=type or None, limit=limit,
                         cursor=cursor)
