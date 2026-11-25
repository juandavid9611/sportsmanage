"""/events: the club's events (the canonical Event, table ClubEvent): list, item CRUD, RSVP, bookers, images, lineup.

The retired model's routes (calendar, details, club-tournament matches) were removed in R4."""
from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from api.schemas.club_tournaments import LineupEntryStatPatch, LineupIn
from api.schemas.events import BookerFieldPatch, RsvpIn
from api.schemas.files import FileSpec
from auth import PermissionChecker, WorkspacePermissionChecker, get_account_id, get_current_user
from di import get_event_service

# Any member of the workspace (user, coach, admin). team_owner is a tournament role and is refused.
MEMBERS = WorkspacePermissionChecker(required_permissions=["user"])


# ── The canonical /events family (ClubEvent) ──

router = APIRouter(prefix="/events", tags=["events"])
ACCOUNT_MEMBERS = PermissionChecker(required_permissions=["admin", "user"])       # as the old item read
EDITORS = WorkspacePermissionChecker(required_permissions=["admin", "coach"])       # as the old writes
PARTICIPANTS = WorkspacePermissionChecker(required_permissions=["user", "admin", "coach"])  # as /calendar participate
MANAGERS = WorkspacePermissionChecker(required_permissions=["admin", "coach"])      # as club_tournaments.MANAGERS


@contextmanager
def event_errors():
    """Service errors to HTTP: frozen 503 (Spanish detail), conflict 409, invalid 400."""
    from services.event_service import EventConflict, InvalidQuery as EventQueryError
    from services.event_writes import WritesFrozen
    from services.participation_service import ParticipationConflict
    try:
        yield
    except WritesFrozen as exc:
        raise HTTPException(status_code=503, detail=exc.detail)
    except (EventConflict, ParticipationConflict) as exc:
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


@router.get("", dependencies=[Depends(MEMBERS)])
async def list_events(
    workspace_id: str = Query(...),
    since: str | None = Query(None, description="ISO-8601 date or instant; without it the whole history is paged"),
    until: str | None = Query(None, description="ISO-8601 instant; with since, at most since + 366 days"),
    type: str | None = Query(None, pattern="^(training|match|other)$"),
    competition_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    cursor: str | None = Query(None),
    account_id: str = Depends(get_account_id),
    svc=Depends(get_event_service),
):
    svc = _service(svc)
    with event_errors():
        return svc.list_events(account_id, workspace_id, since=since, until=until, type=type,
                               competition_id=competition_id, limit=limit, cursor=cursor)


@router.get("/{event_id}", dependencies=[Depends(ACCOUNT_MEMBERS)])
async def get_event(event_id: str, account_id: str = Depends(get_account_id),
                         svc=Depends(get_event_service)):
    item = _service(svc).get(event_id, account_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@router.post("", dependencies=[Depends(EDITORS)])
async def create_event(body: dict[str, Any] = Body(...), workspace_id: str = Query(...),
                            notify: bool = Query(True, description="send the 'new event' notice to the workspace"),
                            competition_only: bool = Query(False, description="a competition match as the old "
                                                          "club-tournament create: off the calendar, no notice, no details"),
                            account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    if body.get("workspace_id") not in (None, workspace_id):
        raise HTTPException(status_code=400, detail="Event workspace must match workspace_id")
    if competition_only and not body.get("competition_id"):
        raise HTTPException(status_code=400, detail="competition_only needs a competition_id")
    with event_errors():
        if competition_only:  # what the old POST /club-tournaments/{id}/matches did
            item = svc.create({**body, "workspace_id": workspace_id}, account_id,
                              on_calendar=False, notify=False, has_details=False)
        else:
            item = svc.create({**body, "workspace_id": workspace_id}, account_id, notify=notify)
        return svc.view(item)


@router.put("/{event_id}", dependencies=[Depends(EDITORS)])
async def update_event(event_id: str, body: dict[str, Any] = Body(...), workspace_id: str = Query(...),
                            account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.update(event_id, account_id, body)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@router.delete("/{event_id}", dependencies=[Depends(EDITORS)])
async def delete_event(event_id: str, workspace_id: str = Query(...),
                            account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    item = _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        deleted = svc.delete(item["id"], account_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return {"deleted_event_id": item["id"]}


@router.delete("/{event_id}/competition", dependencies=[Depends(EDITORS)])
async def leave_competition(event_id: str, workspace_id: str = Query(...),
                                 account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    """The old "delete a club match": an event on the calendar or with details only leaves its competition."""
    svc = _service(svc)
    item = _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        if not svc.remove_from_competition(item["id"], account_id):
            raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    kept = svc.get(item["id"], account_id) is not None  # the service deletes a bare match, keeps the rest
    return {"event_id": item["id"], "outcome": "removed_from_competition" if kept else "deleted"}


@router.post("/{event_id}/participate", dependencies=[Depends(PARTICIPANTS)])
async def participate_event(event_id: str, body: RsvpIn, workspace_id: str = Query(...),
                                 user: dict = Depends(get_current_user), account_id: str = Depends(get_account_id),
                                 svc=Depends(get_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.participate(event_id, account_id, user, body.value)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@router.patch("/{event_id}/bookers/{user_id}", dependencies=[Depends(EDITORS)])
async def patch_event_booker(event_id: str, user_id: str, body: BookerFieldPatch, workspace_id: str = Query(...),
                                  account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        bookers = svc.patch_booker(event_id, account_id, user_id, body.name, body.value)
    if bookers is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return {"bookers": bookers}


@router.post("/{event_id}/images/presign", dependencies=[Depends(EDITORS)])
async def presign_event_images(event_id: str, files: list[FileSpec] = Body(...), workspace_id: str = Query(...),
                                    account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        return {"urls": svc.presign_images(event_id, account_id, files)}


@router.post("/{event_id}/images", dependencies=[Depends(EDITORS)])
async def add_event_images(event_id: str, file_names: list[str] = Body(...), workspace_id: str = Query(...),
                                account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        return {"images": svc.add_images(event_id, account_id, file_names)}


@router.put("/{event_id}/lineup", dependencies=[Depends(MANAGERS)])
async def save_event_lineup(event_id: str, body: LineupIn, workspace_id: str = Query(...),
                                 account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.save_lineup(event_id, account_id, [e.model_dump() for e in body.entries])
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@router.patch("/{event_id}/lineup/{roster_entry_id}", dependencies=[Depends(MANAGERS)])
async def patch_event_lineup_entry(event_id: str, roster_entry_id: str, body: LineupEntryStatPatch,
                                        workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                                        svc=Depends(get_event_service)):
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.patch_lineup_entry_stat(event_id, account_id, roster_entry_id, body.name, body.value)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)
