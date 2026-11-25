"""The OLD wire shapes rendered from the canonical Event, and the old request bodies parsed into Event bodies
(plan remove-tour-term, R2.5). Pure functions only. Deleted in R4 with the legacy routes.

The three old views of one Event:
- a `/calendar` item when it is on the calendar (`calendar_event_id`: the legacy Calendar id, or its own id for an
  event created after the migration), `start`/`end` as epoch milliseconds (D11);
- a `/tours` item when it has what a Tour held (`has_tour`), `available.startDate/endDate` epoch ms, `tourGuides`
  from `staff`, image keys as public URLs (URLs pass through);
- a club match item when it is a competition match (`club_match_id`): `date` is the America/Bogota date of
  `start_at`, `rival` the opponent, the lineup in camelCase.
`account_id` stays in the calendar and tour items: the old routes returned it.
"""
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from pydantic import BaseModel

from core.events import BOGOTA, has_details

# ── the old request bodies (moved from api/schemas/calendar.py and api/schemas/tours.py, unchanged) ──

class PutCalendarEvent(BaseModel):
    id: str
    allDay: bool | None = None
    color: str | None = None
    location: str | None = None
    description: str | None
    start: int | str
    end: int | str
    title: str
    category: str | None
    createTour: bool | None = True
    group: str
    tourId: str | None = None
    # Club match linked to this event. On update, "" unlinks (None means "leave as is").
    clubMatchId: str | None = None


class ParticipationRequest(BaseModel):
    value: bool


class PutTour(BaseModel):
    id: str | None = None
    name: str | None = None
    images: list[str] | None = None
    publish: str | None = None
    services: list[str] | None = None
    available: dict | None = None
    tourGuides: list[str] | None = None
    bookers: dict | None = None
    content: str | None = None
    tags: list[str] | None = None
    location: str | None = None
    scores: dict | None = None
    createdAt: str | None = None
    calendarEventId: str | None = None
    group: str | None = None
    eventType: str | None = None


class PatchProperty(BaseModel):
    name: str
    value: str


D8_LINK_DETAIL = "Vincular partidos ya no es necesario: un partido es un evento."


def _plain(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def epoch_ms(iso: Any) -> int | None:
    if not isinstance(iso, str) or not iso:
        return None
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def bogota_date(iso: Any) -> str | None:
    if not isinstance(iso, str) or not iso:
        return None
    return datetime.fromisoformat(iso).astimezone(BOGOTA).date().isoformat()


def on_calendar(event: dict[str, Any]) -> bool:
    return bool(event.get("calendar_event_id"))


# Old category values the old web bundle may still send, and how the Event stores them.
_LEGACY_CATEGORY_IN = {"money": "other"}


def legacy_category(event: dict[str, Any]) -> Any:
    """The category the old web bundle understands: it has no `friendly`, so a friendly renders as a match."""
    category = event.get("category")
    return "match" if category == "friendly" else category


def _category_in(body: dict[str, Any]) -> dict[str, Any]:
    if body.get("category") in _LEGACY_CATEGORY_IN:
        body["category"] = _LEGACY_CATEGORY_IN[body["category"]]
    return body


def keep_friendly(body: dict[str, Any], stored: dict[str, Any]) -> dict[str, Any]:
    """An old-bundle update of a friendly sends back "match" (the bundle shows a friendly as a match): that never
    turns the friendly into a match. Any other category in the body applies (friendly -> training works)."""
    if body.get("category") == "match" and stored.get("category") == "friendly":
        body.pop("category")
    return body


def has_tour(event: dict[str, Any]) -> bool:
    """Whether the old model had a details record for this event: the stored `has_details` marker."""
    return has_details(event)


def is_match(event: dict[str, Any]) -> bool:
    return bool(event.get("club_match_id"))


# ── Event -> old items ──

def to_calendar_item(event: dict[str, Any]) -> dict[str, Any]:
    """The `GET /calendar` item (CalendarService._map_calendar_event shape)."""
    return _plain({
        "id": event.get("calendar_event_id") or event["id"],
        "account_id": event.get("account_id"),
        "title": event.get("title"),
        "category": legacy_category(event),
        "start": epoch_ms(event.get("start_at")),
        "end": epoch_ms(event.get("end_at")),
        "allDay": bool(event.get("all_day")),
        "group": event.get("workspace_id"),
        "location": event.get("location"),
        "description": event.get("description"),
        "color": event.get("color"),
        "participants": event.get("participants") or {},
        "createTour": True,
        "tourId": event["id"] if has_tour(event) else None,
        "clubMatchId": event.get("club_match_id"),
    })


def to_tour_item(event: dict[str, Any], image_url: Callable[[str], str]) -> dict[str, Any]:
    """The `/tours` item (TourService._map_tour shape)."""
    available = {"startDate": epoch_ms(event.get("start_at")), "endDate": epoch_ms(event.get("end_at"))}
    return _plain({
        "id": event["id"],
        "account_id": event.get("account_id"),
        "name": event.get("title"),
        "images": [image_url(key) for key in event.get("images") or []],
        "publish": event.get("publish"),
        "services": event.get("services"),
        "available": available,
        "tourGuides": event.get("staff"),
        "bookers": event.get("bookers") or {},
        "content": event.get("content"),
        "tags": event.get("tags"),
        "location": event.get("location"),
        "scores": event.get("scores"),
        "createdAt": event.get("created_at"),
        "calendarEventId": event.get("calendar_event_id"),
        "eventType": legacy_category(event),
        "group": event.get("workspace_id"),
    })


def to_match_item(event: dict[str, Any]) -> dict[str, Any]:
    """The club match item (ClubTournamentService._map_match shape)."""
    lineup = event.get("lineup")
    return _plain({
        "id": event.get("club_match_id"),
        "tournamentId": event.get("competition_id"),
        "date": bogota_date(event.get("start_at")),
        "rival": event.get("opponent"),
        "calendarEventId": event.get("calendar_event_id"),
        "lineup": {
            "entries": [
                {
                    "rosterEntryId": e["roster_entry_id"],
                    "calledUp": e["called_up"],
                    "status": e.get("status", ""),
                    "minutes": e.get("minutes", 0),
                    "goals": e.get("goals", 0),
                    "assists": e.get("assists", 0),
                    "mvp": e.get("mvp", False),
                    "late": e.get("late", False),
                    "yellowCard": e.get("yellow_card", False),
                    "redCard": e.get("red_card", False),
                }
                for e in lineup["entries"]
            ],
            "savedAt": lineup.get("saved_at"),
        } if lineup else None,
    })


# ── old request bodies -> Event bodies ──

_CALENDAR_FIELDS = {"title": "title", "category": "category", "start": "start_at", "end": "end_at",
                    "allDay": "all_day", "location": "location", "description": "description", "color": "color",
                    "group": "workspace_id"}
_TOUR_FIELDS = {"name": "title", "images": "images", "publish": "publish", "services": "services",
                "tourGuides": "staff", "bookers": "bookers", "content": "content", "tags": "tags",
                "location": "location", "scores": "scores", "eventType": "category", "group": "workspace_id"}


def calendar_body(put, *, only_set: bool) -> dict[str, Any]:
    """A PutCalendarEvent as an Event body. `id`, `participants`, `createTour`, `tourId` and `clubMatchId` are not
    event fields (the link is handled by the route). `only_set` keeps only what the client sent (the old update)."""
    data = put.model_dump(exclude_unset=only_set, exclude_none=True)
    return _category_in({target: data[source] for source, target in _CALENDAR_FIELDS.items() if source in data})


def tour_body(put, *, only_set: bool) -> dict[str, Any]:
    """A PutTour as an Event body (`tourGuides` -> `staff`, `available` -> start/end). `id`, `createdAt` and
    `calendarEventId` are not event fields."""
    data = put.model_dump(exclude_unset=only_set, exclude_none=True)
    body = {target: data[source] for source, target in _TOUR_FIELDS.items() if source in data}
    available = data.get("available") if isinstance(data.get("available"), dict) else {}
    for source, target in (("startDate", "start_at"), ("endDate", "end_at")):
        if available.get(source) is not None:
            body[target] = available[source]
    return _category_in(body)


def match_create_body(workspace_id: str, competition_id: str, match_date: str, rival: str) -> dict[str, Any]:
    """POST /club-tournaments/{id}/matches: a match event, all day at the given date (midnight America/Bogota)."""
    rival = rival.strip()
    return {"workspace_id": workspace_id, "title": rival, "opponent": rival, "category": "match",
            "start_at": match_date, "all_day": True, "competition_id": competition_id}


def match_update_body(event: dict[str, Any], match_date: str, rival: str) -> dict[str, Any]:
    """PUT /club-tournaments/{id}/matches/{match_id}: the rival and the date. An all-day (or undated) match moves to
    midnight of the new date; a timed one keeps its America/Bogota time of day (and its duration). The title follows
    the rival only when the event is not on the calendar (the old update never touched the calendar title)."""
    rival = rival.strip()
    body: dict[str, Any] = {"opponent": rival}
    if not on_calendar(event):
        body["title"] = rival
    start = event.get("start_at")
    if event.get("all_day") or not start:
        body["start_at"] = match_date
        return body
    local = datetime.fromisoformat(start).astimezone(BOGOTA)
    moved = datetime.combine(datetime.fromisoformat(match_date).date(), local.timetz())
    delta = moved - local
    body["start_at"] = moved.isoformat()
    if event.get("end_at"):
        body["end_at"] = (datetime.fromisoformat(event["end_at"]) + delta).isoformat()
    return body
