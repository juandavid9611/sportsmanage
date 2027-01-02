"""Training weeks API. Only the staff of a category reads them; club accounts only."""
from fastapi import APIRouter, Depends, HTTPException, Query

from api.schemas.microcycles import WeekCreateIn, WeekUpdateIn
from api.training_sessions import AUTHORS, run_service
from auth import ClubAccountChecker, get_account_id, get_current_user
from di import get_account_service, get_microcycle_service
from services.account_service import AccountService
from services.microcycle_service import MicrocycleService, account_timezone

router = APIRouter(prefix="/microcycles", tags=["microcycles"],
                   dependencies=[Depends(ClubAccountChecker()), Depends(AUTHORS)])


def _run(fn):
    return run_service(fn, missing="Training week not found")


def club_timezone(account_id: str = Depends(get_account_id),
                  accounts: AccountService = Depends(get_account_service)) -> str:
    return account_timezone(accounts.get(account_id))


@router.get("")
async def list_weeks(
    workspace_id: str = Query(...),
    since: str = Query(...),
    until: str = Query(...),
    account_id: str = Depends(get_account_id),
    svc: MicrocycleService = Depends(get_microcycle_service),
):
    """The weeks that touch the dates, of every coach of the category."""
    return _run(lambda: svc.list_weeks(workspace_id, account_id, since, until))


# Declared before /{week_id} so "calendar" is never captured as an id.
@router.get("/calendar")
async def calendar(
    workspace_id: str = Query(...),
    since: str = Query(...),
    until: str = Query(...),
    account_id: str = Depends(get_account_id),
    tz: str = Depends(club_timezone),
    svc: MicrocycleService = Depends(get_microcycle_service),
):
    """The match-day label, matches and trainings of each day, before any week is planned."""
    return _run(lambda: svc.calendar(workspace_id, account_id, tz, since, until))


@router.post("")
async def create_week(
    body: WeekCreateIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    svc: MicrocycleService = Depends(get_microcycle_service),
):
    return _run(lambda: svc.create_week(workspace_id, account_id, body, user["sub"], tz))


@router.get("/{week_id}")
async def get_week(
    week_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    tz: str = Depends(club_timezone),
    svc: MicrocycleService = Depends(get_microcycle_service),
):
    return _run(lambda: svc.get_week(week_id, workspace_id, account_id, tz))


@router.put("/{week_id}")
async def update_week(
    week_id: str,
    body: WeekUpdateIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    svc: MicrocycleService = Depends(get_microcycle_service),
):
    return _run(lambda: svc.update_week(week_id, workspace_id, account_id, body, user["sub"], tz))


@router.delete("/{week_id}")
async def delete_week(
    week_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: MicrocycleService = Depends(get_microcycle_service),
):
    _run(lambda: svc.delete_week(week_id, workspace_id, account_id, user["sub"]) or None)
    return {"deleted_week_id": week_id}


@router.put("/{week_id}/sessions/{session_id}")
async def add_session(
    week_id: str,
    session_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    svc: MicrocycleService = Depends(get_microcycle_service),
):
    return _run(lambda: svc.add_session(week_id, session_id, workspace_id, account_id, user["sub"], tz))


@router.delete("/{week_id}/sessions/{session_id}")
async def remove_session(
    week_id: str,
    session_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    svc: MicrocycleService = Depends(get_microcycle_service),
):
    return _run(lambda: svc.remove_session(week_id, session_id, workspace_id, account_id, user["sub"], tz))
