"""Resumen financiero del CLUB (`GET /finance/summary`): KPIs of a period, the previous period and 12 months of
history, computed in the API (the browser never downloads the rows). Any admin of at least one category of the club;
`workspace_id` (the club category) and `bank_account_id` only narrow the numbers.
"""
from fastapi import APIRouter, Depends, Query

from auth import ClubFinanceAdminChecker, get_account_id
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
