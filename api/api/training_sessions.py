"""Training sessions API — coach drafts, admin reviews. Club accounts only."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from auth import (
    ClubAccountChecker,
    WorkspacePermissionChecker,
    get_account_id,
    get_current_user,
    get_workspace_role,
)
from api.schemas.accounts import AccountSettings, UpdateAccount
from api.schemas.training_sessions import AuthorIn, ResultIn, ReviewIn, SessionIn, TrainingSettingsIn
from di import get_account_service, get_membership_service, get_training_session_service
from repositories.training_session_repo_ddb import StatusConflict
from services.account_service import AccountService
from services.membership_service import MembershipService
from services.microcycle_service import account_timezone
from services.training_session_service import (
    SETTINGS,
    STAFF_ROLES,
    InvalidTransition,
    NotAllowed,
    TrainingSessionService,
    training_settings,
)


# team_owner is outside the role hierarchy, so it is named explicitly; admin passes via the hierarchy.
ALL_ROLES = WorkspacePermissionChecker(required_permissions=["user", "team_owner"])
AUTHORS = WorkspacePermissionChecker(required_permissions=["coach", "team_owner"])
REVIEWERS = WorkspacePermissionChecker(required_permissions=["admin", "team_owner"])
ADMINS = WorkspacePermissionChecker(required_permissions=["admin"])

router = APIRouter(
    prefix="/training-sessions",
    tags=["training-sessions"],
    dependencies=[Depends(ClubAccountChecker())],
)


def run_service(fn, missing: str = "Training session not found"):
    """Map service errors to HTTP: invalid input 400, not theirs 403, wrong state 409, missing 404."""
    try:
        result = fn()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except NotAllowed as e:
        raise HTTPException(status_code=403, detail=str(e))
    except (InvalidTransition, StatusConflict) as e:
        raise HTTPException(status_code=409, detail=str(e) or "Session status changed, reload and retry")
    if result is None:
        raise HTTPException(status_code=404, detail=missing)
    return result


_run = run_service


@router.get("", dependencies=[Depends(ALL_ROLES)])
async def list_sessions(
    workspace_id: str = Query(...),
    view: Literal["full", "summary"] = Query("full"),
    account_id: str = Depends(get_account_id),
    role: str = Depends(get_workspace_role),
    accounts: AccountService = Depends(get_account_service),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    """`view=summary` leaves out instructions and diagrams (the default keeps them for already deployed webs)."""
    summary = view == "summary"
    if role in STAFF_ROLES:
        return svc.list_sessions(workspace_id, account_id, summary=summary)
    visible = training_settings(accounts.get(account_id))["visibleToPlayers"]
    return svc.list_for_player(workspace_id, account_id, visible=visible, summary=summary)


@router.post("", dependencies=[Depends(AUTHORS)])
async def create_session(
    body: SessionIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    return _run(lambda: svc.create_session(workspace_id, body, user.get("sub", ""), account_id))


# Declared before /{session_id} so "settings" is never captured as an id.
@router.get("/settings", dependencies=[Depends(AUTHORS)])
async def get_settings(
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    accounts: AccountService = Depends(get_account_service),
):
    return training_settings(accounts.get(account_id))


@router.put("/settings", dependencies=[Depends(ADMINS)])
async def update_settings(
    body: TrainingSettingsIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    accounts: AccountService = Depends(get_account_service),
):
    """Club-wide. Allowed to an admin of any category, like the rest of the club-wide settings."""
    changes = {SETTINGS[k]: v for k, v in body.model_dump(by_alias=True, exclude_none=True).items()}
    if changes:
        accounts.update(account_id, UpdateAccount(settings=AccountSettings(**changes)))
    return training_settings(accounts.get(account_id))


@router.get("/{session_id}", dependencies=[Depends(ALL_ROLES)])
async def get_session(
    session_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    role: str = Depends(get_workspace_role),
    accounts: AccountService = Depends(get_account_service),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    if role in STAFF_ROLES:
        return _run(lambda: svc.get_session(session_id, workspace_id, account_id))
    visible = training_settings(accounts.get(account_id))["visibleToPlayers"]
    return _run(lambda: svc.get_for_player(session_id, workspace_id, account_id, visible=visible))


@router.put("/{session_id}/author", dependencies=[Depends(ADMINS)])
async def reassign_author(
    session_id: str,
    body: AuthorIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    memberships: MembershipService = Depends(get_membership_service),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    if not (
        memberships.is_active_member(body.user_id, account_id, workspace_id)
        and memberships.get_user_role_in_workspace(body.user_id, account_id, workspace_id) in STAFF_ROLES
    ):
        raise HTTPException(status_code=400, detail="The new author must be an active coach or admin of the category")
    return _run(lambda: svc.reassign_author(session_id, workspace_id, account_id, body.user_id, user.get("sub", "")))


@router.put("/{session_id}", dependencies=[Depends(AUTHORS)])
async def update_session(
    session_id: str,
    body: SessionIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    return _run(lambda: svc.update_session(session_id, workspace_id, account_id, body, user.get("sub", "")))


@router.delete("/{session_id}", dependencies=[Depends(AUTHORS)])
async def delete_session(
    session_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    _run(lambda: svc.delete_session(session_id, workspace_id, account_id, user.get("sub", "")) or None)
    return {"deleted_session_id": session_id}


@router.put("/{session_id}/result", dependencies=[Depends(AUTHORS)])
async def record_result(
    session_id: str,
    body: ResultIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    accounts: AccountService = Depends(get_account_service),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    """What was really trained: only its author, from the day of the session on."""
    tz = account_timezone(accounts.get(account_id))
    return _run(lambda: svc.record_result(session_id, workspace_id, account_id, body, user.get("sub", ""), tz))


@router.delete("/{session_id}/result", dependencies=[Depends(AUTHORS)])
async def clear_result(
    session_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    return _run(lambda: svc.clear_result(session_id, workspace_id, account_id, user.get("sub", "")))


@router.post("/{session_id}/send", dependencies=[Depends(AUTHORS)])
async def send_session(
    session_id: str,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    return _run(lambda: svc.send_session(session_id, workspace_id, account_id, user.get("sub", "")))


@router.post("/{session_id}/review", dependencies=[Depends(REVIEWERS)])
async def review_session(
    session_id: str,
    body: ReviewIn,
    workspace_id: str = Query(...),
    account_id: str = Depends(get_account_id),
    user: dict = Depends(get_current_user),
    accounts: AccountService = Depends(get_account_service),
    svc: TrainingSessionService = Depends(get_training_session_service),
):
    allow_self = training_settings(accounts.get(account_id))["selfReviewEnabled"]
    return _run(lambda: svc.review_session(
        session_id, workspace_id, account_id, body, user.get("sub", ""), allow_self_review=allow_self))
