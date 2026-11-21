"""Budget of a club tournament (finance of the CLUB, snake_case on the wire).

Same paths as the club tournaments (`/club-tournaments/{id}/budget...`) but a different checker: finance belongs to
the club (docs/plans/finance-backend.md section 1), so every route needs `ClubFinanceAdminChecker` (club account +
active admin of at least one category). `workspace_id` is accepted for old clients and ignored: only the tenant is
checked (a tournament of another club => 404).
"""
from fastapi import APIRouter, Depends, Query

from api.schemas.club_tournament_budget import TournamentBudgetIn, TournamentChargesIn
from api.schemas.finance_constants import FINANCE_WS_DOC
from auth import ClubFinanceAdminChecker, get_account_id, get_current_user
from di import get_tournament_budget_service
from services.club_tournament_budget_service import TournamentBudgetService

router = APIRouter(
    prefix="/club-tournaments",
    tags=["finance"],
    dependencies=[Depends(ClubFinanceAdminChecker())],
)


@router.get("/{tournament_id}/budget")
async def get_tournament_budget(
    tournament_id: str,
    workspace_id: str | None = Query(None, description=FINANCE_WS_DOC),
    account_id: str = Depends(get_account_id),
    svc: TournamentBudgetService = Depends(get_tournament_budget_service),
):
    """The budget (`configured: false` with no lines when the tournament has none yet)."""
    return svc.get_budget(tournament_id, account_id)


@router.put("/{tournament_id}/budget")
async def put_tournament_budget(
    tournament_id: str,
    body: TournamentBudgetIn,
    workspace_id: str | None = Query(None, description=FINANCE_WS_DOC),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: TournamentBudgetService = Depends(get_tournament_budget_service),
):
    """Replace price and lines. Send each existing line's `id` back (stable ids) and the `revision` you read."""
    return svc.put_budget(tournament_id, body, account_id, user["sub"])


@router.post("/{tournament_id}/budget/charges")
async def create_tournament_charges(
    tournament_id: str,
    body: TournamentChargesIn,
    workspace_id: str | None = Query(None, description=FINANCE_WS_DOC),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: TournamentBudgetService = Depends(get_tournament_budget_service),
):
    """One payment request per rostered player (price per player). Idempotent: players who already have a
    non-canceled charge of this tournament are skipped. Answers {created, skipped, errors}."""
    return svc.create_charges(tournament_id, body, account_id, user["sub"])


@router.get("/{tournament_id}/budget/summary")
async def get_tournament_budget_summary(
    tournament_id: str,
    workspace_id: str | None = Query(None, description=FINANCE_WS_DOC),
    account_id: str = Depends(get_account_id),
    svc: TournamentBudgetService = Depends(get_tournament_budget_service),
):
    """Expected (roster x price, costs, profit, break-even price) vs real (collected, spent per line, profit)."""
    return svc.summary(tournament_id, account_id)
