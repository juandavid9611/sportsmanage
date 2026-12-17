"""/events: the club's events (the canonical Event, table ClubEvent): list, item CRUD, sign-up, the people of an event
(Participation rows: attendance, call-up, stats), images, the gallery of a match (photos and videos), call-up save.

Every event view (list and item) carries the event's people as `participations` and `participation_summary`.
`include=participations` is still accepted (the web sends it) and changes nothing. The retired model's routes
(calendar, details, club-tournament matches) were removed in R4."""
from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from api.schemas.club_tournaments import LineupIn
from api.schemas.events import RsvpIn
from api.schemas.files import FileSpec, MediaFileSpec, MediaKeysIn
from auth import PermissionChecker, WorkspacePermissionChecker, get_account_id, get_current_user
from core.participation import view as participation_view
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


# Accepted and redundant: every view carries the event's people (an old web sent it; the web still does).
INCLUDE = Query(None, pattern="^participations$",
                description="participations: accepted for compatibility; every view carries the event's people")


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
    include: str | None = INCLUDE,
    account_id: str = Depends(get_account_id),
    svc=Depends(get_event_service),
):
    svc = _service(svc)
    query = {"since": since, "until": until, "type": type, "competition_id": competition_id, "limit": limit,
             "cursor": cursor}
    with event_errors():
        return svc.list_events(account_id, workspace_id, **query)


@router.get("/{event_id}", dependencies=[Depends(ACCOUNT_MEMBERS)])
async def get_event(event_id: str, include: str | None = INCLUDE, account_id: str = Depends(get_account_id),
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
                       include: str | None = INCLUDE,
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
                       include: str | None = INCLUDE,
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
                            include: str | None = INCLUDE,
                            user: dict = Depends(get_current_user), account_id: str = Depends(get_account_id),
                            svc=Depends(get_event_service)):
    """The caller's sign-up answer (yes / no)."""
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.rsvp(event_id, account_id, user, body.value)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)


@router.get("/{event_id}/participations", dependencies=[Depends(ACCOUNT_MEMBERS)])
async def list_event_participations(event_id: str, workspace_id: str = Query(...),
                                    account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    """The people of an event: one row view per person (`{event_id, items, summary}`)."""
    svc = _service(svc)
    item = _in_workspace(svc, event_id, account_id, workspace_id)
    return svc.participations_of(item)


@router.patch("/{event_id}/participations/{person_id}", dependencies=[Depends(EDITORS)])
async def patch_event_participation(event_id: str, person_id: str, body: dict[str, Any] = Body(...),
                                    workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                                    svc=Depends(get_event_service)):
    """Set attendance or stat fields of one person (`person_id`: a user id, or `guest%23<roster entry id>`): a
    partial body of `attended`, `late`, `goals`, `assists`, `yellow_card`, `red_card`, `mvp`. Answers the row."""
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        result = svc.patch_participation(event_id, account_id, person_id, body)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return participation_view(result[1])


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


# ── gallery of a match: photos and videos (admin and coach upload and delete; members see them on the event) ──

@router.post("/{event_id}/media/presign", dependencies=[Depends(EDITORS)])
async def presign_event_media(event_id: str, files: list[MediaFileSpec] = Body(...), workspace_id: str = Query(...),
                              account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    """Presigned PUTs for up to 20 photos or videos: `{uploads: [{file_name, key, url}]}`. The client PUTs each
    file to its url with the same Content-Type, then sends the keys to POST /events/{id}/media."""
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        uploads = svc.presign_media(event_id, account_id, files)
    if uploads is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return {"uploads": uploads}


@router.post("/{event_id}/media", dependencies=[Depends(EDITORS)])
async def add_event_media(event_id: str, body: MediaKeysIn, workspace_id: str = Query(...),
                          account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    """Append uploaded files to the match's gallery: `{media: [{key, url, kind}]}`."""
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        media = svc.add_media(event_id, account_id, body.keys)
    if media is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return {"media": media}


@router.delete("/{event_id}/media", dependencies=[Depends(EDITORS)])
async def remove_event_media(event_id: str, key: str = Query(...), workspace_id: str = Query(...),
                             account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    """Remove one file from the match's gallery (and from S3): `{media: [{key, url, kind}]}`."""
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        media = svc.remove_media(event_id, account_id, key)
    if media is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return {"media": media}


@router.put("/{event_id}/lineup", dependencies=[Depends(MANAGERS)])
async def save_event_lineup(event_id: str, body: LineupIn, workspace_id: str = Query(...),
                            include: str | None = INCLUDE,
                            account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    """Save the call-up of a competition match (`lineup_status` starter | sub | "")."""
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.save_lineup(event_id, account_id, [e.model_dump() for e in body.entries])
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return svc.view(item)
