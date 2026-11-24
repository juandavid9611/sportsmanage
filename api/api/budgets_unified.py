"""Unified Budget read model (read-only): the monthly budget or the budget of one subject (a finance tournament).
Same guard as the budget routes (club account + admin of at least one category). Writes stay on /budget-items,
/budget-quantities and /finance-tournaments."""
from fastapi import APIRouter, Depends, HTTPException, Query

from auth import ClubFinanceAdminChecker, get_account_id
from di import get_budget_read_service
from services.budget_read_service import BudgetReadNotFound, BudgetReadService
from services.budget_service import BudgetValidationError

router = APIRouter(tags=["budget"], dependencies=[Depends(ClubFinanceAdminChecker())])


@router.get("/budgets")
async def get_budget(
    period: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM (monthly budget)"),
    subject_type: str | None = Query(None, description="finance_tournament"),
    subject_id: str | None = Query(None),
    account_id: str = Depends(get_account_id),
    svc: BudgetReadService = Depends(get_budget_read_service),
):
    """Exactly one selector: `period`, or `subject_type` + `subject_id`."""
    by_subject = subject_type is not None or subject_id is not None
    if (period is None) == (not by_subject) or (by_subject and not (subject_type and subject_id)):
        raise HTTPException(status_code=422, detail="Send either period or subject_type and subject_id")
    try:
        if period is not None:
            return svc.monthly(account_id, period)
        return svc.for_subject(account_id, subject_type, subject_id)
    except BudgetReadNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except BudgetValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
