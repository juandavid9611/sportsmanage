"""GET /events: a workspace's club events from the Event read model (step 2 web reads). Read-only.

The sources (Calendar, Tour, ClubMatch) stay canonical and every write still goes through their own routes."""
from fastapi import APIRouter, Depends, HTTPException, Query

from auth import WorkspacePermissionChecker, get_account_id
from di import get_event_list_service
from services.event_list_service import EventListService, InvalidQuery

router = APIRouter(prefix="/events", tags=["events"])
# Any member of the workspace (user, coach, admin). team_owner is a tournament role and is refused.
MEMBERS = WorkspacePermissionChecker(required_permissions=["user"])


@router.get("", dependencies=[Depends(MEMBERS)])
async def list_events(
    workspace_id: str = Query(...),
    since: str = Query(..., description="ISO-8601 date or instant (date-only = midnight America/Bogota): events starting at or after it"),
    until: str | None = Query(None, description="ISO-8601 instant; default and maximum: since + 366 days. "
                                                "A date-only value means midnight America/Bogota (that day excluded)."),
    limit: int = Query(100, ge=1, le=200),
    cursor: str | None = Query(None),
    account_id: str = Depends(get_account_id),
    svc: EventListService | None = Depends(get_event_list_service),
):
    if svc is None:
        raise HTTPException(status_code=503, detail="Events are not available.")
    try:
        return svc.list_workspace(account_id, workspace_id, since=since, until=until, limit=limit, cursor=cursor)
    except InvalidQuery as exc:
        raise HTTPException(status_code=400, detail=str(exc))
