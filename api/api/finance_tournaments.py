"""Tournaments budgeted in Finanzas (finance of the CLUB, snake_case on the wire).

The club's own financial record of a tournament (price per player, expected players, cost lines) to budget it and
compare it with its real charges and expenses. Independent of "Torneos del Club" (roster, matches).
Every route needs `ClubFinanceAdminChecker` (club account + active admin of at least one category);
`workspace_id` is a label / list filter, never an access check. Another club's tournament => 404.
"""
from fastapi import APIRouter, Depends, Query, Response

from api.schemas.finance_constants import FINANCE_WS_DOC
from api.schemas.finance_tournaments import (CreateFinanceTournament, FinanceTournamentChargesIn,
                                             UpdateFinanceTournament)
from auth import ClubFinanceAdminChecker, get_account_id, get_current_user
from di import get_finance_tournament_service
from services.finance_tournament_service import FinanceTournamentService

router = APIRouter(
    prefix="/finance-tournaments",
    tags=["finance"],
    dependencies=[Depends(ClubFinanceAdminChecker())],
)


@router.get("")
async def list_finance_tournaments(
    workspace_id: str | None = Query(None, description=FINANCE_WS_DOC),
    account_id: str = Depends(get_account_id),
    svc: FinanceTournamentService = Depends(get_finance_tournament_service),
):
    """Every tournament of the club with its `totals` (expected income, costs, profit, collected, spent)."""
    return svc.list_tournaments(account_id, workspace_id)


@router.post("", status_code=201)
async def create_finance_tournament(
    body: CreateFinanceTournament,
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: FinanceTournamentService = Depends(get_finance_tournament_service),
):
    return svc.create_tournament(body, account_id, user["sub"])


@router.get("/{tournament_id}")
async def get_finance_tournament(
    tournament_id: str,
    account_id: str = Depends(get_account_id),
    svc: FinanceTournamentService = Depends(get_finance_tournament_service),
):
    return svc.get_tournament(tournament_id, account_id)


@router.put("/{tournament_id}")
async def update_finance_tournament(
    tournament_id: str,
    body: UpdateFinanceTournament,
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: FinanceTournamentService = Depends(get_finance_tournament_service),
):
    """Absent fields are kept; `lines` replaces every line (existing ones send their `id` back). Send the
    `revision` you read: another admin's save meanwhile => 409."""
    return svc.update_tournament(tournament_id, body, account_id, user["sub"])


@router.delete("/{tournament_id}", status_code=204)
async def delete_finance_tournament(
    tournament_id: str,
    account_id: str = Depends(get_account_id),
    svc: FinanceTournamentService = Depends(get_finance_tournament_service),
):
    """Only without linked charges or expenses (409 otherwise: close it with status 'cerrado')."""
    svc.delete_tournament(tournament_id, account_id)
    return Response(status_code=204)


@router.get("/{tournament_id}/summary")
async def get_finance_tournament_summary(
    tournament_id: str,
    account_id: str = Depends(get_account_id),
    svc: FinanceTournamentService = Depends(get_finance_tournament_service),
):
    """Expected (players x price, costs, profit, break-even price) vs real (collected, spent per line, profit)."""
    return svc.summary(tournament_id, account_id)


@router.post("/{tournament_id}/charges")
async def create_finance_tournament_charges(
    tournament_id: str,
    body: FinanceTournamentChargesIn,
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: FinanceTournamentService = Depends(get_finance_tournament_service),
):
    """One payment request per chosen user (price per player). Idempotent per (tournament, user).
    Answers {created, skipped, errors}."""
    return svc.create_charges(tournament_id, body, account_id, user["sub"])
