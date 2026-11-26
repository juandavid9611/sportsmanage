"""The OLD per-person event wire, served from the Participation rows for the compatibility window P1 -> P2 (plan
participation-fold-in, section 4 "Compat"): an old web bundle still reads the event maps `participants`, `bookers`
and `lineup` and still writes through the two old `{name, value}` patch routes. Deleted in P2 with
core/participation_compat.py, once the log line below has been silent for a day.

Every response this module serves logs at WARNING `legacy event wire served route=<template> account=<id>` (ids
only, never people), the measure of the P2 gate: at most once per (route template, account) per minute and Lambda
container (an in-memory dedupe), so the log volume stays small while any old-wire use still shows in every hour.
"""
import logging
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.events import EDITORS, MANAGERS, _in_workspace, _service, event_errors
from api.schemas.club_tournaments import LineupEntryStatPatch
from api.schemas.events import BookerFieldPatch
from auth import get_account_id
from core.participation_compat import legacy_maps
from di import get_event_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/events", tags=["events"])


DEDUPE_SECONDS = 60.0
_last_logged: dict[tuple[str, str], float] = {}
_lock = threading.Lock()
_clock = time.monotonic


def _reset_dedupe_for_tests() -> None:
    with _lock:
        _last_logged.clear()


def served(route: str, account_id: str) -> None:
    """Log one old-wire answer (deduplicated per route template and account for DEDUPE_SECONDS)."""
    key, now = (route, str(account_id)), _clock()
    with _lock:
        last = _last_logged.get(key)
        if last is not None and now - last < DEDUPE_SECONDS:
            return
        _last_logged[key] = now
    logger.warning("legacy event wire served route=%s account=%s", route, account_id)


def with_legacy_maps(view: dict[str, Any], item: dict[str, Any], rows: list[dict[str, Any]], *, route: str,
                     account_id: str) -> dict[str, Any]:
    """An event view plus the old maps rendered from the event's rows."""
    served(route, account_id)
    return {**view, **legacy_maps(item, rows)}


def legacy_list(svc, items: list[dict[str, Any]], rows: dict[str, list[dict[str, Any]]], cursor: str | None, *,
                account_id: str) -> dict[str, Any]:
    """`GET /events` without `include`: the event views with the old maps instead of `participations`."""
    served("/events", account_id)
    return {"items": [{**svc.view(i, participations=False), **legacy_maps(i, rows.get(i["id"], []))} for i in items],
            "next_cursor": cursor}


# ── the two old patch routes (aliases of PATCH /events/{id}/participations/{person_id}) ──

@router.patch("/{event_id}/bookers/{user_id}", dependencies=[Depends(EDITORS)])
async def patch_event_attendance_entry(event_id: str, user_id: str, body: BookerFieldPatch,
                                       workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                                       svc=Depends(get_event_service)):
    """The old attendance patch `{name, value}` of a user (`approved` -> `attended`); answers the old map."""
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    served("/events/{event_id}/bookers/{user_id}", account_id)
    with event_errors():
        entries = svc.patch_booker(event_id, account_id, user_id, body.name, body.value)
    if entries is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return {"bookers": entries}


@router.patch("/{event_id}/lineup/{roster_entry_id}", dependencies=[Depends(MANAGERS)])
async def patch_event_lineup_entry(event_id: str, roster_entry_id: str, body: LineupEntryStatPatch,
                                   workspace_id: str = Query(...), account_id: str = Depends(get_account_id),
                                   svc=Depends(get_event_service)):
    """The old stat patch `{name, value}` of a called-up player by roster entry; answers the event view with the
    old maps."""
    svc = _service(svc)
    _in_workspace(svc, event_id, account_id, workspace_id)
    with event_errors():
        item = svc.patch_lineup_entry_stat(event_id, account_id, roster_entry_id, body.name, body.value)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    rows = svc.rows_of(item)
    return with_legacy_maps(svc.view(item, rows), item, rows, route="/events/{event_id}/lineup/{roster_entry_id}",
                            account_id=account_id)
