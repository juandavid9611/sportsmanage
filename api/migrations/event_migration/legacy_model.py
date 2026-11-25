"""The OLD event model (Calendar + Tour + ClubMatch) and its translation to the canonical Event. Pure functions only.

Used by the one-off migration into the `ClubEvent` table (plan remove-tour-term, M.1) and by its rollback. The
grouping and pairing rules are the ones the Event read model used (moved here from the old core/events.py):

- Sources pair only when BOTH pointers agree (calendar.tour_id == tour.id and tour.calendar_event_id == calendar.id;
  calendar.club_match_id == match.id and match.calendar_event_id == calendar.id), in the same account.
- Ids (D3): the tour id when a tour backs the event, else "cal_<calendar id>", else "cm_<match id>".
- Precedence (D12): scheduling from Calendar, then Tour, then ClubMatch; scores and the detail fields from Tour;
  opponent, competition and lineup from ClubMatch. Absent values are omitted, never stored as None (they key sparse
  indexes), and empty strings are omitted for the index keys.

What a group loses in one record is reported, never silently decided: `link_anomalies` lists one-sided and dangling
pointers and the paired sources that disagree (`divergent_*`), `unknown_attributes` the stored attributes this module
does not map.
"""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable

from core.events import BOGOTA, CATEGORIES, event_type, to_utc_iso, training_title

# Bump when build_event changes what it builds: the digest covers it, so --refresh rewrites the copies of an older
# version (that have no app write). 2 = the owner decisions D14 and D15 (generated training titles, four
# categories with friendly, money -> other).
BUILD_VERSION = 2

CAL_PREFIX = "cal_"
MATCH_PREFIX = "cm_"

# Stored attributes of the old items that map to the Event (section 2 of the plan). Anything else is reported.
CALENDAR_ATTRIBUTES = frozenset({
    "id", "account_id", "title", "event_start", "event_end", "all_day", "event_location", "category", "color",
    "description", "participants", "user_group", "create_tour", "tour_id", "club_match_id",
})
TOUR_ATTRIBUTES = frozenset({
    "id", "account_id", "tour_name", "images", "publish", "services", "available", "tour_guides", "bookers",
    "content", "tags", "event_location", "scores", "created_at", "calendar_event_id", "event_type", "user_group",
    # Written by the old CalendarService.update through TourService.update_attributes(group=...) (a key-mapping slip:
    # it should have been user_group). Always equal to the calendar's group; dropped.
    "group",
})
MATCH_ATTRIBUTES = frozenset({
    "id", "account_id", "workspace_id", "tournament_id", "date", "rival", "calendar_event_id", "lineup",
    "created_at", "updated_at",
})
KNOWN_ATTRIBUTES = {"calendar": CALENDAR_ATTRIBUTES, "tour": TOUR_ATTRIBUTES, "match": MATCH_ATTRIBUTES}

# Dropped on purpose (section 2): pairing pointers and flags with no meaning in one record. `invert` rebuilds the
# pointers of a fully paired group; a one-sided or dangling pointer is lost (it is in the exports and the anomalies).
DROPPED = {"calendar": ("create_tour", "tour_id", "club_match_id"), "tour": ("calendar_event_id", "group"),
           "match": ("calendar_event_id",)}

# Attributes the copy and the app own on the Event (never derived from the sources).
MIGRATION_ATTRIBUTES = ("migrated_at", "migration_digest")


@dataclass(frozen=True)
class Sources:
    """The source items that make one event (any of them may be None)."""
    calendar: dict | None = None
    tour: dict | None = None
    match: dict | None = None

    def items(self) -> dict[str, dict | None]:
        return {"calendar": self.calendar, "tour": self.tour, "match": self.match}


# ── Pairing and grouping (unchanged from the old read model) ──

def _same_account(a: dict, b: dict) -> bool:
    return a.get("account_id") == b.get("account_id")


def tour_paired(calendar: dict | None, tour: dict | None) -> bool:
    return bool(
        calendar and tour and _same_account(calendar, tour)
        and calendar.get("tour_id") == tour.get("id") and tour.get("calendar_event_id") == calendar.get("id")
    )


def match_paired(calendar: dict | None, match: dict | None) -> bool:
    return bool(
        calendar and match and _same_account(calendar, match)
        and calendar.get("club_match_id") == match.get("id") and match.get("calendar_event_id") == calendar.get("id")
    )


def event_id_for(sources: Sources) -> str | None:
    if sources.tour:
        return sources.tour["id"]
    if sources.calendar:
        return CAL_PREFIX + sources.calendar["id"]
    if sources.match:
        return MATCH_PREFIX + sources.match["id"]
    return None


def origin(sources: Sources) -> str:
    """The dry-run bucket of a group: `calendar` (has a calendar event), `detail_only` (a tour with no calendar
    event) or `match_only`."""
    return "calendar" if sources.calendar else "detail_only" if sources.tour else "match_only"


def group_all(calendars: Iterable[dict], tours: Iterable[dict], matches: Iterable[dict]) -> list[Sources]:
    """Every source in exactly one group."""
    tours_by_id = {t["id"]: t for t in tours if t.get("id")}
    matches_by_id = {m["id"]: m for m in matches if m.get("id")}
    used_tours: set[str] = set()
    used_matches: set[str] = set()
    groups: list[Sources] = []
    for calendar in calendars:
        if not calendar.get("id"):
            continue
        tour = tours_by_id.get(calendar.get("tour_id"))
        tour = tour if tour_paired(calendar, tour) else None
        match = matches_by_id.get(calendar.get("club_match_id"))
        match = match if match_paired(calendar, match) else None
        groups.append(Sources(calendar, tour, match))
        if tour:
            used_tours.add(tour["id"])
        if match:
            used_matches.add(match["id"])
    groups += [Sources(tour=t) for tid, t in tours_by_id.items() if tid not in used_tours]
    groups += [Sources(match=m) for mid, m in matches_by_id.items() if mid not in used_matches]
    return groups


def _bogota_date(raw: Any) -> str | None:
    iso = to_utc_iso(raw)
    return datetime.fromisoformat(iso).astimezone(BOGOTA).date().isoformat() if iso else None


def link_anomalies(calendars: Iterable[dict], tours: Iterable[dict], matches: Iterable[dict]) -> dict[str, list[str]]:
    """The broken or one-sided links between the sources, and paired sources that disagree (the value the Event
    keeps follows D12; the other one is lost). Ids only; report only."""
    calendars, tours, matches = list(calendars), list(tours), list(matches)
    cal_by_id = {c["id"]: c for c in calendars if c.get("id")}
    tour_by_id = {t["id"]: t for t in tours if t.get("id")}
    match_by_id = {m["id"]: m for m in matches if m.get("id")}
    out: dict[str, list[str]] = {key: [] for key in (
        "tour_without_calendar", "tour_dangling_calendar", "tour_calendar_one_sided",
        "calendar_without_tour", "calendar_dangling_tour", "calendar_tour_one_sided",
        "match_dangling_calendar", "match_calendar_one_sided", "calendar_dangling_match", "calendar_match_one_sided",
        "divergent_start", "divergent_end", "divergent_workspace", "divergent_type", "divergent_title",
        "divergent_location", "divergent_match_date", "divergent_match_workspace",
    )}
    for tour in tour_by_id.values():
        ref = tour.get("calendar_event_id")
        if not ref:
            out["tour_without_calendar"].append(tour["id"])
        elif ref not in cal_by_id:
            out["tour_dangling_calendar"].append(tour["id"])
        elif not tour_paired(cal_by_id[ref], tour):
            out["tour_calendar_one_sided"].append(tour["id"])
    for match in match_by_id.values():
        ref = match.get("calendar_event_id")
        if ref and ref not in cal_by_id:
            out["match_dangling_calendar"].append(match["id"])
        elif ref and not match_paired(cal_by_id[ref], match):
            out["match_calendar_one_sided"].append(match["id"])
    for cal in cal_by_id.values():
        tour_ref, match_ref = cal.get("tour_id"), cal.get("club_match_id")
        if not tour_ref:
            out["calendar_without_tour"].append(cal["id"])
        elif tour_ref not in tour_by_id:
            out["calendar_dangling_tour"].append(cal["id"])
        elif not tour_paired(cal, tour_by_id[tour_ref]):
            out["calendar_tour_one_sided"].append(cal["id"])
        else:
            tour = tour_by_id[tour_ref]
            available = tour.get("available") if isinstance(tour.get("available"), dict) else {}
            if to_utc_iso(cal.get("event_start")) != to_utc_iso(available.get("startDate")):
                out["divergent_start"].append(cal["id"])
            if to_utc_iso(cal.get("event_end")) != to_utc_iso(available.get("endDate")):
                out["divergent_end"].append(cal["id"])
            if cal.get("user_group") != tour.get("user_group"):
                out["divergent_workspace"].append(cal["id"])
            if event_type(cal.get("category")) != event_type(tour.get("event_type")):
                out["divergent_type"].append(cal["id"])
            # A training's title is generated from its start (owner decision 1): its titles never diverge.
            if event_type(cal.get("category")) != "training" and _first(cal.get("title")) != _first(tour.get("tour_name")):
                out["divergent_title"].append(cal["id"])
            if _first(cal.get("event_location")) != _first(tour.get("event_location")):
                out["divergent_location"].append(cal["id"])
        if match_ref and match_ref not in match_by_id:
            out["calendar_dangling_match"].append(cal["id"])
        elif match_ref and not match_paired(cal, match_by_id[match_ref]):
            out["calendar_match_one_sided"].append(cal["id"])
        elif match_ref:
            match = match_by_id[match_ref]
            if _bogota_date(cal.get("event_start")) != match.get("date"):
                out["divergent_match_date"].append(cal["id"])
            if cal.get("user_group") != match.get("workspace_id"):
                out["divergent_match_workspace"].append(cal["id"])
    return {key: sorted(ids) for key, ids in out.items()}


def unknown_attributes(sources: Sources) -> dict[str, list[str]]:
    """Stored attributes of the group that the Event does not map (names only; they survive in the exports)."""
    out = {}
    for kind, item in sources.items().items():
        extra = sorted(set(item or {}) - KNOWN_ATTRIBUTES[kind])
        if extra:
            out[kind] = extra
    return out


def same_environment(*table_names: str | None) -> bool:
    """All tables belong to the same stack: either every name is dev (`-dev-`) or none is."""
    flags = {"-dev-" in (name or "") for name in table_names}
    return len(flags) <= 1


# ── Old group -> canonical Event ──

def _first(*values: Any) -> Any:
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _if(value: Any, kind: type | tuple[type, ...]) -> Any:
    return value if isinstance(value, kind) else None


def _instant(value: Any) -> datetime:
    """Sort key for the sources' created_at (mixed formats): naive values were written by Lambda (UTC) clocks."""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return datetime.max.replace(tzinfo=timezone.utc)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _earliest(*values: Any) -> Any:
    present = [v for v in values if isinstance(v, str) and v]
    return min(present, key=_instant) if present else None


def _blank(value: Any) -> bool:
    return not (isinstance(value, str) and value.strip())


def classify(sources: Sources) -> tuple[str, str | None, Any, list[str]]:
    """(category, title, description, notes) of a group under the owner decisions D14 and D15:
    - the category is one of match, training, friendly, other: `money` and unknown values become other
      (`category_mapped`); a match whose typed title says "amistoso" becomes a friendly (`friendly_reclassified`);
      a training that says it is only listed (`amistoso_in_training`);
    - a training's title is generated from its start; the typed title (the calendar's, else the tour name of a
      training with no calendar event), when not generic ("Entrenamiento") and not the generated one, moves to an
      empty description (`description_from_title`), else it is lost and listed (`title_not_preserved`)."""
    c, t, m = sources.calendar or {}, sources.tour or {}, sources.match or {}
    available = t.get("available") if isinstance(t.get("available"), dict) else {}
    notes: list[str] = []
    raw = _first(c.get("category"), t.get("event_type"), "match" if m else None)
    category = raw if raw in CATEGORIES else "other"
    if raw is not None and raw != category:
        notes.append("category_mapped")
    typed = _first(c.get("title"), t.get("tour_name"), m.get("rival"))
    description = c.get("description")
    amistoso = isinstance(typed, str) and "amistoso" in typed.lower()
    if category == "match" and amistoso:
        category = "friendly"
        notes.append("friendly_reclassified")
    if category != "training":
        return category, typed, description, notes
    if amistoso:
        notes.append("amistoso_in_training")
    title = training_title(_first(c.get("event_start"), available.get("startDate"), m.get("date")))
    calendar_title = c.get("title") if c else t.get("tour_name")
    if (isinstance(calendar_title, str) and calendar_title.strip().lower() not in ("entrenamiento", "")
            and calendar_title.strip() != title):
        if _blank(description):
            description = calendar_title.strip()
            notes.append("description_from_title")
        else:
            notes.append("title_not_preserved")
    return category, title, description, notes


def migration_notes(sources: Sources) -> list[str]:
    """What the build decided for this group that the owner sees in the dry run (keys of `classify`)."""
    return classify(sources)[3]


def build_event(sources: Sources, now: str) -> dict[str, Any] | None:
    """The canonical Event item of one group of paired sources (None when the group is empty)."""
    return build_event_with_notes(sources, now)[0]


def build_event_with_notes(sources: Sources, now: str) -> tuple[dict[str, Any] | None, list[str]]:
    """The Event item and the owner-decision notes of one group, classifying it once."""
    event_id = event_id_for(sources)
    if event_id is None:
        return None, []
    c, t, m = sources.calendar or {}, sources.tour or {}, sources.match or {}
    available = t.get("available") if isinstance(t.get("available"), dict) else {}
    category, title, description, notes = classify(sources)
    item = {
        "id": event_id,
        "account_id": (c or t or m)["account_id"],
        "workspace_id": _first(c.get("user_group"), t.get("user_group"), m.get("workspace_id")),
        "type": event_type(category),
        "category": category,
        "title": title,
        "start_at": to_utc_iso(_first(c.get("event_start"), available.get("startDate"), m.get("date"))),
        "end_at": to_utc_iso(_first(c.get("event_end"), available.get("endDate"))),
        "all_day": bool(c.get("all_day")) if c else not t,  # a match-only event has a date, no time
        "location": _first(c.get("event_location"), t.get("event_location")),
        "description": description,
        "color": c.get("color"),
        "participants": _if(c.get("participants"), dict),
        "bookers": _if(t.get("bookers"), dict),
        "scores": _if(t.get("scores"), dict),
        "images": _if(t.get("images"), list),
        "services": _if(t.get("services"), list),
        "content": t.get("content"),
        "tags": _if(t.get("tags"), list),
        "publish": t.get("publish"),
        "staff": _if(t.get("tour_guides"), list),
        "opponent": _first(m.get("rival")),
        "competition_id": _first(m.get("tournament_id")),
        "lineup": _if(m.get("lineup"), dict),
        "calendar_event_id": _first(c.get("id")),
        "club_match_id": _first(m.get("id")),
        "has_details": bool(t),
        "created_at": _earliest(t.get("created_at"), m.get("created_at")) or now,
        "updated_at": now,
        "migrated_at": now,
        "migration_digest": digest(sources),
    }
    return {k: v for k, v in item.items() if v is not None}, notes


def _canonical(value: Any) -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else str(value.normalize())
    if isinstance(value, float):
        return int(value) if value.is_integer() else repr(value)
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_canonical(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value


# The digest covers the source items and BUILD_VERSION, not the build code itself: bump BUILD_VERSION with every
# change to what build_event builds, so --refresh rewrites the copies of the older build.
def digest(sources: Sources) -> str:
    """sha256 of the canonical JSON of the group's source items (stable across reads: Decimal and int compare
    equal, keys sorted). Guards the delta refresh: an unchanged group has the same digest."""
    payload = json.dumps({"build_version": BUILD_VERSION, "sources": _canonical(sources.items())}, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ── Canonical Event -> old items (the rollback copy) ──

def _epoch_ms(iso: Any) -> int | None:
    if not isinstance(iso, str) or not iso:
        return None
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def _local_date(iso: Any) -> str | None:
    if not isinstance(iso, str) or not iso:
        return None
    return datetime.fromisoformat(iso).astimezone(BOGOTA).date().isoformat()


def _clean(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if v is not None}


def _old_category(event: dict[str, Any]) -> Any:
    """The old model has no friendly: it was a match."""
    return "match" if event.get("category") == "friendly" else event.get("category")


def invert(event: dict[str, Any]) -> Sources:
    """The Calendar, Tour and ClubMatch items an Event stands for (for the rollback copy into the old tables).

    From the markers only, never from the id (no phantom items):
    - Calendar: when the event has a `calendar_event_id` (that id);
    - Tour: when `has_details` is True (the tour id IS the event id);
    - ClubMatch: when the event has a `club_match_id` (that id).
    Pointers between the rebuilt items are set both ways (they pair again). Dates go back as epoch milliseconds
    (D11) and the match date as the America/Bogota date of `start_at`."""
    event_id = event["id"]
    account_id = event["account_id"]
    calendar_id = event.get("calendar_event_id")
    tour_id = event_id if event.get("has_details") is True else None
    match_id = event.get("club_match_id")
    start_ms, end_ms = _epoch_ms(event.get("start_at")), _epoch_ms(event.get("end_at"))

    calendar = _clean({
        "id": calendar_id,
        "account_id": account_id,
        "title": event.get("title"),
        "event_start": start_ms,
        "event_end": end_ms,
        "all_day": bool(event.get("all_day")),
        "event_location": event.get("location"),
        "category": _old_category(event),
        "color": event.get("color"),
        "description": event.get("description"),
        "participants": event.get("participants"),
        "user_group": event.get("workspace_id"),
        "create_tour": True,
        "tour_id": tour_id,
        "club_match_id": match_id,
    }) if calendar_id else None

    available = _clean({"startDate": start_ms, "endDate": end_ms})
    tour = _clean({
        "id": tour_id,
        "account_id": account_id,
        "tour_name": event.get("title"),
        "images": event.get("images"),
        "publish": event.get("publish"),
        "services": event.get("services"),
        "available": available or None,
        "tour_guides": event.get("staff"),
        "bookers": event.get("bookers"),
        "content": event.get("content"),
        "tags": event.get("tags"),
        "event_location": event.get("location"),
        "scores": event.get("scores"),
        "created_at": event.get("created_at"),
        "calendar_event_id": calendar_id,
        "event_type": _old_category(event),
        "user_group": event.get("workspace_id"),
    }) if tour_id else None

    match = _clean({
        "id": match_id,
        "account_id": account_id,
        "workspace_id": event.get("workspace_id"),
        "tournament_id": event.get("competition_id"),
        "date": _local_date(event.get("start_at")),
        "rival": event.get("opponent"),
        "calendar_event_id": calendar_id,
        "lineup": event.get("lineup"),
        "created_at": event.get("created_at"),
        "updated_at": event.get("updated_at"),
    }) if match_id else None
    return Sources(calendar, tour, match)
