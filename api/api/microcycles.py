"""Training weeks API. Only the staff of a category reads them; club accounts only."""
from fastapi import APIRouter, Depends, HTTPException, Query

from api.schemas.microcycles import (
    CommentIn,
    NewVersionIn,
    ResolvedIn,
    SubmitIn,
    WeekCreateIn,
    WeekReviewIn,
    WeekUpdateIn,
)
from api.training_sessions import AUTHORS, REVIEWERS, run_service
from auth import ClubAccountChecker, get_account_id, get_current_user
from di import (
    get_account_service,
    get_microcycle_service,
    get_training_overview_service,
    get_week_review_service,
)
from services.account_service import AccountService
from services.microcycle_service import MicrocycleService, account_timezone
from services.training_overview_service import TrainingOverviewService
from services.training_session_service import training_settings
from services.week_review_service import WeekReviewService

router = APIRouter(prefix="/microcycles", tags=["microcycles"],
                   dependencies=[Depends(ClubAccountChecker()), Depends(AUTHORS)])


def _run(fn):
    return run_service(fn, missing="Training week not found")


def club_timezone(account_id: str = Depends(get_account_id),
                  accounts: AccountService = Depends(get_account_service)) -> str:
    return account_timezone(accounts.get(account_id))


def club_settings(account_id: str = Depends(get_account_id),
                  accounts: AccountService = Depends(get_account_service)) -> dict:
    return training_settings(accounts.get(account_id))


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


@router.get("/inbox", dependencies=[Depends(REVIEWERS)])
async def inbox(
    workspace_id: str = Query(...),
    since: str = Query(...),
    until: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    settings: dict = Depends(club_settings),
    svc: WeekReviewService = Depends(get_week_review_service),
):
    """The weeks to review in the dates, in every category the caller reviews (not only `workspace_id`)."""
    return _run(lambda: svc.inbox(account_id, user["sub"], since, until, tz, settings))


@router.get("/overview", dependencies=[Depends(REVIEWERS)])
async def overview(
    workspace_id: str = Query(...),
    since: str = Query(...),
    until: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    settings: dict = Depends(club_settings),
    svc: TrainingOverviewService = Depends(get_training_overview_service),
):
    """What each coach planned and trained in the dates, in every category the caller reviews."""
    return _run(lambda: svc.overview(account_id, user["sub"], since, until, tz, settings))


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


@router.post("/{week_id}/submit")
async def submit_week(
    week_id: str,
    body: SubmitIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    settings: dict = Depends(club_settings),
    svc: WeekReviewService = Depends(get_week_review_service),
):
    return _run(lambda: svc.submit(week_id, workspace_id, account_id, body, user["sub"], tz, settings))


@router.post("/{week_id}/review", dependencies=[Depends(REVIEWERS)])
async def review_week(
    week_id: str,
    body: WeekReviewIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    settings: dict = Depends(club_settings),
    svc: WeekReviewService = Depends(get_week_review_service),
):
    return _run(lambda: svc.review(week_id, workspace_id, account_id, body, user["sub"], tz,
                                   allow_self_review=settings["selfReviewEnabled"]))


@router.post("/{week_id}/new-version")
async def new_version(
    week_id: str,
    body: NewVersionIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    tz: str = Depends(club_timezone),
    svc: WeekReviewService = Depends(get_week_review_service),
):
    return _run(lambda: svc.new_version(week_id, workspace_id, account_id, body, user["sub"], tz))


@router.get("/{week_id}/history")
async def week_history(
    week_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    svc: WeekReviewService = Depends(get_week_review_service),
):
    return _run(lambda: svc.history(week_id, workspace_id, account_id))


@router.post("/{week_id}/comments")
async def add_comment(
    week_id: str,
    body: CommentIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: WeekReviewService = Depends(get_week_review_service),
):
    return _run(lambda: svc.comment(week_id, workspace_id, account_id, body, user["sub"]))


@router.put("/{week_id}/comments/{comment_id}")
async def resolve_comment(
    week_id: str,
    comment_id: str,
    body: ResolvedIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: WeekReviewService = Depends(get_week_review_service),
):
    return _run(lambda: svc.resolve(week_id, comment_id, workspace_id, account_id, body.resolved, user["sub"]))
