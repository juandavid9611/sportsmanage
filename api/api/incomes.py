"""Incomes (ingresos) of the CLUB: money that enters a bank account outside of the payment requests (sponsorships,
donations, raffles, events...). Any admin of at least one category of the club; `workspace_id` is only a label.
"""
from fastapi import APIRouter, Depends, Query

from api.schemas.incomes import CreateIncome, UpdateIncome, VoidIncome
from auth import ClubFinanceAdminChecker, get_account_id, get_current_user
from di import get_income_service
from services.income_service import IncomeService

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
    workspace_id: str | None = Query(None, description="Only the incomes labelled with this club category"),
    include_voided: bool = Query(False),
    account_id: str = Depends(get_account_id),
    svc: IncomeService = Depends(get_income_service),
):
    """Incomes of the club, newest first (voided ones only with include_voided=true)."""
    return svc.list_incomes(account_id, date_from=date_from, date_to=date_to, bank_account_id=bank_account_id,
                            category=category, workspace_id=workspace_id, include_voided=include_voided)


@router.post("", status_code=201)
async def create_income(
    body: CreateIncome,
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: IncomeService = Depends(get_income_service),
):
    return svc.create_income(body, account_id, user["sub"])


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
