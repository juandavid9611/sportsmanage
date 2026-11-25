"""The OLD event routes served from the canonical Event (plan remove-tour-term, R2.5; deleted in R4).

`/calendar`, `/tours` and `/club-tournaments/{tournament_id}/matches*` keep their paths, permissions, bodies, status
codes and answers (core/legacy_wire.py), so the old web bundle keeps working until R3 ships. Every id goes through
EventRepo.resolve (event id, legacy calendar id, legacy match id). Each call logs INFO `deprecated route used`
with the route template and the account id only. Served until R4 (then deleted with core/legacy_wire.py).
"""
import logging
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from api.events import EDITORS, MANAGERS, PARTICIPANTS, event_errors
from api.schemas.club_tournaments import LineupEntryStatPatch, LineupIn, MatchIn
from api.schemas.files import FileSpec
from auth import ClubAccountChecker, PermissionChecker, WorkspacePermissionChecker, get_account_id, get_current_user
from core.events import details_defaults, validate_match_date
from core.legacy_wire import (
    D8_LINK_DETAIL, ParticipationRequest, keep_friendly, legacy_category, PatchProperty, PutCalendarEvent, PutTour, calendar_body, has_tour, is_match, match_create_body, match_update_body, on_calendar,
    to_calendar_item, to_match_item, to_tour_item, tour_body,
)
from di import get_event_service

logger = logging.getLogger(__name__)

# The old prefixes these routers serve until R4 (the product-route classification and the wiring test read them).
LEGACY_PREFIXES = ("/calendar", "/tours")
ACCOUNT_MEMBERS = PermissionChecker(required_permissions=["admin", "user"])
MATCH_DELETE_DETAIL = "Este evento es un partido de un torneo: elimínalo desde el torneo."
MATCH_READERS = WorkspacePermissionChecker(required_permissions=["user", "team_owner"])  # club_tournaments.ALL_ROLES


def deprecated_route_used(request: Request, account_id: str = Depends(get_account_id)) -> None:
    route = request.scope.get("route")
    logger.info("deprecated route used: %s %s (account %s)", request.method,
                getattr(route, "path", "?"), account_id)


def _service(svc):
    if svc is None:
        raise HTTPException(status_code=503, detail="Events are not available.")
    return svc


def _images(svc):
    return lambda key: svc.s3.get_s3_public_url(key=key)


calendar_router = APIRouter(prefix="/calendar", tags=["calendar"], deprecated=True,
                            dependencies=[Depends(deprecated_route_used)])
tours_router = APIRouter(prefix="/tours", tags=["tours"], deprecated=True,
                         dependencies=[Depends(deprecated_route_used)])
matches_router = APIRouter(prefix="/club-tournaments/{tournament_id}/matches", tags=["club-tournaments"],
                           deprecated=True, dependencies=[Depends(ClubAccountChecker()),
                                                          Depends(deprecated_route_used)])
# The old routers app.py includes with the club guard (the match router has its own hard guard), until R4.
LEGACY_ROUTERS = (calendar_router, tours_router)


# ── /calendar ──

def _calendar_event(svc, any_id: str, account_id: str, workspace_id: str) -> dict[str, Any]:
    event = svc.get(any_id, account_id)
    if not event or not on_calendar(event):
        raise HTTPException(status_code=404, detail=f"Event {any_id} not found")
    if event.get("workspace_id") != workspace_id:
        raise HTTPException(status_code=400, detail=f"Event does not belong to workspace {workspace_id}")
    return event


@calendar_router.get("", dependencies=[Depends(ACCOUNT_MEMBERS)])
async def get_calendar(workspace_id: str = Query(None), account_id: str = Depends(get_account_id),
                       svc=Depends(get_event_service)):
    svc = _service(svc)
    events = (svc.repo.list_all_of_workspace(workspace_id, account_id) if workspace_id
              else svc.repo.list_by_account(account_id))
    return [to_calendar_item(e) for e in events if on_calendar(e)]


@calendar_router.post("", dependencies=[Depends(EDITORS)])
async def create_calendar_event(put: PutCalendarEvent, workspace_id: str = Query(...),
                                account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    if not put.group:
        put.group = workspace_id
    elif put.group != workspace_id:
        raise HTTPException(status_code=400, detail="Event group must match workspace_id")
    body = calendar_body(put, only_set=False)
    with event_errors():
        if put.clubMatchId:
            # The old "create a calendar event linked to this match": the match IS the event now, so it is put on
            # the calendar with the calendar fields (its rival follows the title, as the old link sync did).
            match = svc.get(put.clubMatchId, account_id)
            if not match or not is_match(match) or match.get("workspace_id") != put.group:
                raise HTTPException(status_code=400,
                                    detail=f"Club match {put.clubMatchId} not found in this workspace")
            body.pop("workspace_id", None)
            # The old code created the details record at this moment: the match now has details (bookers, score).
            internal = {"has_details": True, **details_defaults({**match, **body})}
            if not on_calendar(match):
                internal["calendar_event_id"] = match["id"]
            event = svc.update(match["id"], account_id, {**body, "opponent": body.get("title")}, internal=internal)
            svc.notify_created(event, account_id)
        else:
            event = svc.create(body, account_id, on_calendar=True, notify=True)
    return to_calendar_item(event)


def check_move_target(target: str, account_id: str, user: dict, memberships=None, workspaces=None) -> None:
    """Moving an event needs an editor role in the TARGET workspace too, which must be one of the account's.
    The services are built only when a move is asked for."""
    import di
    from repositories.workspace_repo_ddb import WorkspaceRepo
    workspaces = workspaces or WorkspaceRepo()  # get(workspace_id, account_id): None unless it is this account's
    memberships = memberships or di.get_membership_service()
    if not workspaces.get(target, account_id):
        raise HTTPException(status_code=400, detail=f"Workspace {target} not found")
    from auth import _meets_required_tier
    role = memberships.get_user_role_in_workspace(user.get("sub"), account_id, target)
    if not _meets_required_tier(role, ["admin", "coach"]):
        raise HTTPException(status_code=403, detail=f"Workspace admin permission required in {target}.")


def get_move_target_check():
    """The move check as a dependency (tests swap it)."""
    return check_move_target


@calendar_router.put("", dependencies=[Depends(EDITORS)])
async def update_calendar_event(put: PutCalendarEvent, workspace_id: str = Query(...),
                                account_id: str = Depends(get_account_id), user: dict = Depends(get_current_user),
                                svc=Depends(get_event_service), move_target=Depends(get_move_target_check)):
    svc = _service(svc)
    event = _calendar_event(svc, put.id, account_id, workspace_id)
    if put.clubMatchId is not None and (put.clubMatchId or None) != event.get("club_match_id"):
        raise HTTPException(status_code=409, detail=D8_LINK_DETAIL)  # D8: a match is an event, no linking
    body = keep_friendly(calendar_body(put, only_set=True), event)
    # The old update stored the body's group as the event's workspace (it could move the event): kept, explicitly.
    move_to = body.pop("workspace_id", None)
    if move_to and move_to != event.get("workspace_id"):
        move_target(move_to, account_id, user)
    if is_match(event) and body.get("title"):
        body["opponent"] = body["title"]  # the old update copied the title onto the linked match's rival
    with event_errors():
        svc.update(event["id"], account_id, body, move_to_workspace=move_to)
    return {"updated_event_id": put.id}


@calendar_router.delete("/{calendar_event_id}", dependencies=[Depends(EDITORS)])
async def delete_calendar_event(calendar_event_id: str, workspace_id: str = Query(...),
                                account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _calendar_event(svc, calendar_event_id, account_id, workspace_id)
    with event_errors():
        if has_tour(event) or is_match(event):
            # As before: the tour (results) and the match stay; only the calendar entry and its RSVP list go.
            svc.update(event["id"], account_id, {}, internal={"calendar_event_id": None, "participants": None})
        else:
            svc.delete(event["id"], account_id)
    return {"deleted_event_id": calendar_event_id}


@calendar_router.post("/{calendar_event_id}/participate", dependencies=[Depends(PARTICIPANTS)])
async def participate_calendar_event(calendar_event_id: str, participate_data: ParticipationRequest,
                                     workspace_id: str = Query(...), user: dict = Depends(get_current_user),
                                     account_id: str = Depends(get_account_id),
                                     svc=Depends(get_event_service)) -> dict:
    svc = _service(svc)
    event = _calendar_event(svc, calendar_event_id, account_id, workspace_id)
    with event_errors():
        svc.participate(event["id"], account_id, user, participate_data.value)
    return {"participated_event_id": calendar_event_id}


# ── /tours ──

def _tour(svc, tour_id: str, account_id: str, workspace_id: str | None = None) -> dict[str, Any]:
    event = svc.get(tour_id, account_id)
    if not event or not has_tour(event):
        raise HTTPException(status_code=404, detail=f"Tour {tour_id} not found")
    if workspace_id is not None and event.get("workspace_id") != workspace_id:
        raise HTTPException(status_code=400, detail=f"Tour does not belong to workspace {workspace_id}")
    return event


@tours_router.get("", dependencies=[Depends(ACCOUNT_MEMBERS)])
async def list_tours(workspace_id: str | None = None, tour_type: str | None = None,
                     account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    events = (svc.repo.list_all_of_workspace(workspace_id, account_id) if workspace_id
              else svc.repo.list_by_account(account_id))
    return [to_tour_item(e, _images(svc)) for e in events
            if has_tour(e) and (not tour_type or legacy_category(e) == tour_type)]


@tours_router.post("", dependencies=[Depends(EDITORS)])
async def create_tour(put_tour: PutTour, workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                      svc=Depends(get_event_service)):
    svc = _service(svc)
    if not put_tour.group:
        put_tour.group = workspace_id
    elif put_tour.group != workspace_id:
        raise HTTPException(status_code=400, detail="Tour group must match workspace_id")
    with event_errors():
        # A client-sent id is ignored: the old code honoured it, a fresh uuid can never collide or be guessed.
        event = svc.create(tour_body(put_tour, only_set=False), account_id, on_calendar=False, notify=False,
                           allow_bookers=True)
    return to_tour_item(event, _images(svc))


@tours_router.get("/{tour_id}", dependencies=[Depends(ACCOUNT_MEMBERS)])
async def get_tour(tour_id: str, account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    return to_tour_item(_tour(svc, tour_id, account_id), _images(svc))


@tours_router.put("/{tour_id}", dependencies=[Depends(EDITORS)])
async def update_tour(tour_id: str, put_tour: PutTour, workspace_id: str = Query(...),
                      account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _tour(svc, tour_id, account_id, workspace_id)
    with event_errors():
        svc.update(event["id"], account_id, keep_friendly(tour_body(put_tour, only_set=True), event),
                   allow_bookers=True)
    return {"updated_tour_id": tour_id}


@tours_router.delete("/{tour_id}", dependencies=[Depends(EDITORS)])
async def delete_tour(tour_id: str, workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                      svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _tour(svc, tour_id, account_id, workspace_id)
    if is_match(event):
        raise HTTPException(status_code=409, detail=MATCH_DELETE_DETAIL)
    with event_errors():
        svc.delete(event["id"], account_id)
    return {"deleted_tour_id": tour_id}


@tours_router.post("/{tour_id}/generate-presigned-urls", dependencies=[Depends(EDITORS)])
async def generate_tour_presigned_urls(tour_id: str, files: list[FileSpec] = Body(..., embed=False),
                                       workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                                       svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _tour(svc, tour_id, account_id, workspace_id)
    with event_errors():
        try:
            urls = svc.presign_images(event["id"], account_id, files)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=f"Error generating presigned URLs: {str(e)}")
    return {"urls": urls}


@tours_router.post("/{tour_id}/add_images", dependencies=[Depends(EDITORS)])
async def add_tour_images(tour_id: str, file_names: list[str] = Body(..., embed=False),
                          workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                          svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _tour(svc, tour_id, account_id, workspace_id)
    with event_errors():
        return {"added_images": svc.add_images(event["id"], account_id, file_names)}


@tours_router.patch("/{tour_id}/bookers/{booker_id}", dependencies=[Depends(EDITORS)])
async def update_booker_property(tour_id: str, booker_id: str, patch_property: PatchProperty,
                                 workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                                 svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _tour(svc, tour_id, account_id, workspace_id)
    with event_errors():
        bookers = svc.patch_booker(event["id"], account_id, booker_id, patch_property.name, patch_property.value)
    return {"updated_booker_properties": to_tour_item({"id": event["id"], "bookers": bookers},
                                                       _images(svc))["bookers"]}


# ── /club-tournaments/{tournament_id}/matches ──

def _competition(svc, tournament_id: str, workspace_id: str, account_id: str) -> None:
    competition = svc.competitions.get(tournament_id, account_id)
    if not competition or competition.get("workspace_id") != workspace_id:
        raise HTTPException(status_code=404, detail="Tournament not found")


def _match(svc, tournament_id: str, match_id: str, workspace_id: str, account_id: str) -> dict[str, Any]:
    """A match of a competition of this workspace. The competition decides the workspace (a match whose calendar
    event was moved to another workspace by the legacy PUT /calendar stays a match of its competition)."""
    competition = svc.competitions.get(tournament_id, account_id)
    event = svc.get(match_id, account_id)
    if (not competition or competition.get("workspace_id") != workspace_id or not event or not is_match(event)
            or event.get("competition_id") != tournament_id):
        raise HTTPException(status_code=404, detail="Match not found")
    return event


@matches_router.get("", dependencies=[Depends(MATCH_READERS)])
async def list_matches(tournament_id: str, workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                       svc=Depends(get_event_service)):
    svc = _service(svc)
    _competition(svc, tournament_id, workspace_id, account_id)
    return [to_match_item(e) for e in svc.repo.list_by_competition(tournament_id, account_id) if is_match(e)]


@matches_router.post("", dependencies=[Depends(MANAGERS)])
async def create_match(tournament_id: str, body: MatchIn, workspace_id: str = Query(...),
                       account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    _competition(svc, tournament_id, workspace_id, account_id)
    with event_errors():
        validate_match_date(body.date)
        # A competition match that is not on the calendar had no details record in the old model.
        event = svc.create(match_create_body(workspace_id, tournament_id, body.date, body.rival), account_id,
                           on_calendar=False, notify=False, has_details=False)
    return to_match_item(event)


@matches_router.put("/{match_id}", dependencies=[Depends(MANAGERS)])
async def update_match(tournament_id: str, match_id: str, body: MatchIn, workspace_id: str = Query(...),
                       account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _match(svc, tournament_id, match_id, workspace_id, account_id)
    with event_errors():
        validate_match_date(body.date)
        event = svc.update(event["id"], account_id, match_update_body(event, body.date, body.rival))
    return to_match_item(event)


@matches_router.delete("/{match_id}", dependencies=[Depends(MANAGERS)])
async def delete_match(tournament_id: str, match_id: str, workspace_id: str = Query(...),
                       account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _match(svc, tournament_id, match_id, workspace_id, account_id)
    with event_errors():
        # As before: a calendar event (and its tour) stays, no longer a match of the competition.
        svc.remove_from_competition(event["id"], account_id)
    return {"deleted_match_id": match_id}


@matches_router.put("/{match_id}/lineup", dependencies=[Depends(MANAGERS)])
async def save_lineup(tournament_id: str, match_id: str, body: LineupIn, workspace_id: str = Query(...),
                      account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _match(svc, tournament_id, match_id, workspace_id, account_id)
    with event_errors():
        event = svc.save_lineup(event["id"], account_id, [e.model_dump() for e in body.entries])
    return to_match_item(event)


@matches_router.patch("/{match_id}/lineup/{roster_entry_id}", dependencies=[Depends(MANAGERS)])
async def patch_lineup_entry_stat(tournament_id: str, match_id: str, roster_entry_id: str,
                                  body: LineupEntryStatPatch, workspace_id: str = Query(...),
                                  account_id: str = Depends(get_account_id), svc=Depends(get_event_service)):
    svc = _service(svc)
    event = _match(svc, tournament_id, match_id, workspace_id, account_id)
    with event_errors():
        event = svc.patch_lineup_entry_stat(event["id"], account_id, roster_entry_id, body.name, body.value)
    return to_match_item(event)
