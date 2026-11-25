"""/events: the club's events.

Two routers while remove-tour-term R2 is being built:
- `router` is today's GET /events on the Event read model (what app.py serves; contract unchanged).
- `club_events_router` is the canonical `/events` family on the ClubEvent table (list, item CRUD, RSVP, bookers,
  images, lineup). It is not included in app.py yet; Part 3 includes it in place of `router`.
"""
from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from api.schemas.calendar import ParticipationRequest
from api.schemas.club_tournaments import LineupEntryStatPatch, LineupIn
from api.schemas.files import FileSpec
from api.schemas.tours import PatchProperty
from auth import PermissionChecker, WorkspacePermissionChecker, get_account_id, get_current_user
from di import get_club_event_service, get_event_list_service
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


# ── The canonical /events family (ClubEvent) ──

club_events_router = APIRouter(prefix="/events", tags=["events"])
ACCOUNT_MEMBERS = PermissionChecker(required_permissions=["admin", "user"])       # as GET /tours/{id}
EDITORS = WorkspacePermissionChecker(required_permissions=["admin", "coach"])       # as the /tours and /calendar writes
PARTICIPANTS = WorkspacePermissionChecker(required_permissions=["user", "admin", "coach"])  # as /calendar participate
MANAGERS = WorkspacePermissionChecker(required_permissions=["admin", "coach"])      # as club_tournaments.MANAGERS


@contextmanager
def event_errors():
    """Service errors to HTTP: frozen 503 (Spanish detail), conflict 409, invalid 400."""
    from services.club_event_service import EventConflict, InvalidQuery as EventQueryError
    from services.event_writes import WritesFrozen
    try:
        yield
    except WritesFrozen as exc:
        raise HTTPException(status_code=503, detail=exc.detail)
    except EventConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except (EventQueryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _service(svc):
    if svc is None:
        raise HTTPException(status_code=503, detail="Events are not available.")
    return svc


def _in_workspace(svc, event_id: str, account_id: str, workspace_id: str) -> dict[str, Any]:
    item = svc.get(event_id, account_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    if item.get("workspace_id") != workspace_id:
        raise HTTPException(status_code=400, detail=f"Event does not belong to workspace {workspace_id}")
    return item


@club_events_router.get("", dependencies=[Depends(MEMBERS)])
async def list_club_events(
    workspace_id: str = Query(...),
    since: str | None = Query(None, description="ISO-8601 date or instant; without it the whole history is paged"),
    until: str | None = Query(None, description="ISO-8601 instant; with since, at most since + 366 days"),
    type: str | None = Query(None, pattern="^(training|match|other)$"),
    competition_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    cursor: str | None = Query(None),
    account_id: str = Depends(get_account_id),
    svc=Depends(get_club_event_service),
):
    svc = _service(svc)
    with event_errors():
        return svc.list_events(account_id, workspace_id, since=since, until=until, type=type,
                               competition_id=competition_id, limit=limit, cursor=cursor)


@club_events_router.get("/{event_id}", dependencies=[Depends(ACCOUNT_MEMBERS)])
async def get_club_event(event_id: str, account_id: str = Depends(get_account_id),
                         svc=Depends(get_club_event_service)):
    item = _service(svc).get(event_id, account_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@club_events_router.post("", dependencies=[Depends(EDITORS)])
async def create_club_event(body: dict[str, Any] = Body(...), workspace_id: str = Query(...),
                            account_id: str = Depends(get_account_id), svc=Depends(get_club_event_service)):
    svc = _service(svc)
    if body.get("workspace_id") not in (None, workspace_id):
        raise HTTPException(status_code=400, detail="Event workspace must match workspace_id")
    with event_errors():
        return svc.view(svc.create({**body, "workspace_id": workspace_id}, account_id))


@club_events_router.put("/{event_id}", dependencies=[Depends(EDITORS)])
async def update_club_event(event_id: str, body: dict[str, Any] = Body(...), workspace_id: str = Query(...),
                            account_id: str = Depends(get_account_id), svc=Depends(get_club_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.update(event_id, account_id, body)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@club_events_router.delete("/{event_id}", dependencies=[Depends(EDITORS)])
async def delete_club_event(event_id: str, workspace_id: str = Query(...),
                            account_id: str = Depends(get_account_id), svc=Depends(get_club_event_service)):
    svc = _service(svc)
    item = _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        svc.delete(item["id"], account_id)
    return {"deleted_event_id": item["id"]}


@club_events_router.post("/{event_id}/participate", dependencies=[Depends(PARTICIPANTS)])
async def participate_club_event(event_id: str, body: ParticipationRequest, workspace_id: str = Query(...),
                                 user: dict = Depends(get_current_user), account_id: str = Depends(get_account_id),
                                 svc=Depends(get_club_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.participate(event_id, account_id, user, body.value)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@club_events_router.patch("/{event_id}/bookers/{user_id}", dependencies=[Depends(EDITORS)])
async def patch_club_event_booker(event_id: str, user_id: str, body: PatchProperty, workspace_id: str = Query(...),
                                  account_id: str = Depends(get_account_id), svc=Depends(get_club_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        bookers = svc.patch_booker(event_id, account_id, user_id, body.name, body.value)
    if bookers is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return {"bookers": svc.view({"bookers": bookers}).get("bookers", {})}


@club_events_router.post("/{event_id}/images/presign", dependencies=[Depends(EDITORS)])
async def presign_club_event_images(event_id: str, files: list[FileSpec] = Body(...), workspace_id: str = Query(...),
                                    account_id: str = Depends(get_account_id), svc=Depends(get_club_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        return {"urls": svc.presign_images(event_id, account_id, files)}


@club_events_router.post("/{event_id}/images", dependencies=[Depends(EDITORS)])
async def add_club_event_images(event_id: str, file_names: list[str] = Body(...), workspace_id: str = Query(...),
                                account_id: str = Depends(get_account_id), svc=Depends(get_club_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        return {"images": svc.add_images(event_id, account_id, file_names)}


@club_events_router.put("/{event_id}/lineup", dependencies=[Depends(MANAGERS)])
async def save_club_event_lineup(event_id: str, body: LineupIn, workspace_id: str = Query(...),
                                 account_id: str = Depends(get_account_id), svc=Depends(get_club_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.save_lineup(event_id, account_id, [e.model_dump() for e in body.entries])
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@club_events_router.patch("/{event_id}/lineup/{roster_entry_id}", dependencies=[Depends(MANAGERS)])
async def patch_club_event_lineup_entry(event_id: str, roster_entry_id: str, body: LineupEntryStatPatch,
                                        workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                                        svc=Depends(get_club_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.patch_lineup_entry_stat(event_id, account_id, roster_entry_id, body.name, body.value)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)
