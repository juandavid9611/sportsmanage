"""Incomes (ingresos) of the CLUB: money that enters a bank account outside of the payment requests (sponsorships,
donations, raffles, events...). Any admin of at least one category of the club; `workspace_id` is the club category
the income belongs to, never an access check.
"""
from fastapi import APIRouter, Depends, Query, Response

from api.schemas.incomes import CreateIncome, UpdateIncome, VoidIncome
from auth import ClubFinanceAdminChecker, get_account_id, get_current_user
from di import get_income_service
from services.income_service import DEFAULT_PAGE, MAX_PAGE, IncomeService

router = APIRouter(
    prefix="/incomes",
    tags=["finance"],
    dependencies=[Depends(ClubFinanceAdminChecker())],
)


@router.get("")
async def list_incomes(
    date_from: str | None = Query(None, description="YYYY-MM-DD, inclusive"),
    date_to: str | None = Query(None, description="YYYY-MM-DD, inclusive"),
    bank_account_id: str | None = Query(None),
    category: str | None = Query(None),
    workspace_id: str | None = Query(None, description="Only the incomes of this club category"),
    include_voided: bool = Query(False),
    limit: int = Query(DEFAULT_PAGE, description=f"Page size, 1-{MAX_PAGE}"),
    cursor: str | None = Query(None, description="next_cursor of the previous page"),
    account_id: str = Depends(get_account_id),
    svc: IncomeService = Depends(get_income_service),
):
    """One page of the incomes of the club, newest first: `{items, next_cursor}` (null on the last page; voided ones
    only with include_voided=true)."""
    return svc.list_page(account_id, limit=limit, cursor=cursor, date_from=date_from, date_to=date_to,
                         bank_account_id=bank_account_id, category=category, workspace_id=workspace_id,
                         include_voided=include_voided)


@router.post("", status_code=201)
async def create_income(
    body: CreateIncome,
    response: Response,
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: IncomeService = Depends(get_income_service),
):
    """201 with the new income; 200 when the same request (same idempotency_key and data) was already stored."""
    income, replayed = svc.create_income_with_status(body, account_id, user["sub"])
    if replayed:
        response.status_code = 200
    return income


@router.get("/{income_id}")
async def get_income(
    income_id: str,
    account_id: str = Depends(get_account_id),
    svc: IncomeService = Depends(get_income_service),
):
    return svc.get_income(income_id, account_id)


@router.put("/{income_id}")
async def update_income(
    income_id: str,
    body: UpdateIncome,
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: IncomeService = Depends(get_income_service),
):
    return svc.update_income(income_id, body, account_id, user["sub"])


@router.post("/{income_id}/void")
async def void_income(
    income_id: str,
    body: VoidIncome,
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: IncomeService = Depends(get_income_service),
):
    """Void the income: it stays stored but stops counting in the balance and the lists. Idempotent."""
    return svc.void_income(income_id, body, account_id, user["sub"])
