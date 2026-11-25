"""Event: one record per club event (training, match, other), the unified read model of Calendar, Tour and ClubMatch.

Step 2 of the entity re-architecture mirrors the three source tables into the `Event` table. They stay the source of
truth until a read switch: Calendar for scheduling (title, start, end, workspace, location, type) and the card fields
(description, color, the RSVP list), Tour for results (scores; per-person facts are in Participation), ClubMatch for the
opponent and the competition. Pure functions only.

Identity: an event backed by a tour has the TOUR id (Participation already uses the tour id as `event_id`). A calendar
event with no paired tour is "cal_<calendar id>"; a club match with no paired calendar event is "cm_<match id>".
Sources pair only when BOTH pointers agree (calendar.tour_id == tour.id and tour.calendar_event_id == calendar.id;
calendar.club_match_id == match.id and match.calendar_event_id == calendar.id), so the grouping is the same whichever
source a change starts from.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo

BOGOTA = ZoneInfo("America/Bogota")  # naive dates are club-local, as in the insights and votation readers
CAL_PREFIX = "cal_"
MATCH_PREFIX = "cm_"

# Everything the mirror derives, compared by the reconcile (not `synced_at` or `created_at`).
EVENT_FIELDS = (
    "account_id", "origin", "type", "category", "title", "start_at", "end_at", "all_day", "workspace_id", "location",
    "scores", "opponent", "competition_id", "tour_id", "calendar_event_id", "club_match_id",
    # Step 2 web reads, from Calendar only: what the overview's next-events list shows.
    "description", "color", "participants",
)
# Removed from the stored item when a refresh no longer derives them (for example the opponent after an unlink).
OPTIONAL_FIELDS = tuple(f for f in EVENT_FIELDS if f not in ("account_id", "origin", "type", "all_day"))

# (kind, id) -> the stored source item of the caller's account, or None. kind is "calendar", "tour" or "match".
Getter = Callable[[str, str], "dict[str, Any] | None"]


@dataclass(frozen=True)
class Sources:
    """The source items that make one event (any of them may be None)."""
    calendar: dict | None = None
    tour: dict | None = None
    match: dict | None = None


def to_utc_iso(raw: Any) -> str | None:
    """An instant as an ISO-8601 UTC string with whole seconds, from what the sources store: epoch seconds or
    milliseconds (number, Decimal or numeric string), an ISO string (naive = America/Bogota) or a date "YYYY-MM-DD"
    (midnight America/Bogota). None when absent or unreadable."""
    if raw is None or isinstance(raw, bool) or raw == "":
        return None
    try:
        number = float(raw)
        if number > 1e10:
            number /= 1000.0
        return datetime.fromtimestamp(number, tz=timezone.utc).replace(microsecond=0).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    try:
        parsed = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=BOGOTA)
        return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    except (ValueError, OverflowError):  # unreadable, or an instant that does not exist in UTC (year 1 / 9999)
        return None


def event_type(category: Any) -> str:
    """`training` and `match` are kept; everything else (money, other, missing) is `other`."""
    return category if category in ("training", "match") else "other"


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


def candidate_ids(*, calendar_ids: Iterable[str | None] = (), tour_ids: Iterable[str | None] = (),
                  match_ids: Iterable[str | None] = ()) -> set[str]:
    """Every event id that a set of touched sources may have had (the refresh deletes the ones no longer derived)."""
    ids = {t for t in tour_ids if t}
    ids |= {CAL_PREFIX + c for c in calendar_ids if c}
    ids |= {MATCH_PREFIX + m for m in match_ids if m}
    return ids


def _first(*values: Any) -> Any:
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def _scores(tour: dict) -> dict[str, int] | None:
    scores = tour.get("scores")
    if not isinstance(scores, dict):
        return None
    return {"home": _int(scores.get("home")), "away": _int(scores.get("away"))}


def _participants(calendar: dict) -> dict[str, str] | None:
    """The RSVP list of a calendar event (user id -> name). None (omitted) when empty or malformed."""
    raw = calendar.get("participants")
    if not isinstance(raw, dict) or not raw:
        return None
    # Only string names are kept (a missing name stays an empty string); anything else is malformed and dropped.
    names = {str(k): "" if v is None else v for k, v in raw.items() if v is None or isinstance(v, str)}
    return names or None


def _text(value: Any) -> str | None:
    """A free text of the calendar event: a non-blank string, else None (omitted)."""
    return value if isinstance(value, str) and value.strip() else None


def build_event(sources: Sources, now: str) -> dict[str, Any] | None:
    """The Event of a group of paired sources (None when the group is empty). Calendar wins for scheduling, then
    Tour, then ClubMatch; scores come from Tour; opponent and competition from ClubMatch. Absent values are omitted,
    never stored as None (they key sparse indexes)."""
    event_id = event_id_for(sources)
    if event_id is None:
        return None
    c, t, m = sources.calendar or {}, sources.tour or {}, sources.match or {}
    available = t.get("available") if isinstance(t.get("available"), dict) else {}
    category = _first(c.get("category"), t.get("event_type"), "match" if m else None)
    item = {
        "id": event_id,
        "account_id": (c or t or m)["account_id"],
        "origin": "calendar" if c else "tour_only" if t else "match_only",
        "type": event_type(category),
        "category": category,
        "title": _first(c.get("title"), t.get("tour_name"), m.get("rival")),
        "start_at": to_utc_iso(_first(c.get("event_start"), available.get("startDate"), m.get("date"))),
        "end_at": to_utc_iso(_first(c.get("event_end"), available.get("endDate"))),
        "all_day": bool(c.get("all_day")) if c else not t,  # a match-only event has a date, no time
        "workspace_id": _first(c.get("user_group"), t.get("user_group"), m.get("workspace_id")),
        "location": _first(c.get("event_location"), t.get("event_location")),
        "scores": _scores(t) if t else None,
        "opponent": _first(m.get("rival")),
        "competition_id": _first(m.get("tournament_id")),
        "tour_id": t.get("id"),
        "calendar_event_id": c.get("id"),
        "club_match_id": m.get("id"),
        "description": _text(c.get("description")),
        "color": _text(c.get("color")),
        "participants": _participants(c),
        "synced_at": now,
    }
    return {k: v for k, v in item.items() if v is not None and v != ""}


def _from_calendar(get: Getter, calendar: dict | None) -> Sources:
    if not calendar:
        return Sources()
    tour = get("tour", calendar["tour_id"]) if calendar.get("tour_id") else None
    match = get("match", calendar["club_match_id"]) if calendar.get("club_match_id") else None
    return Sources(
        calendar,
        tour if tour_paired(calendar, tour) else None,
        match if match_paired(calendar, match) else None,
    )


def resolve(get: Getter, *, calendar_id: str | None = None, tour_id: str | None = None,
            match_id: str | None = None) -> Sources:
    """The group one source belongs to, from fresh reads (pass exactly one id). Empty when the source is gone."""
    if calendar_id:
        return _from_calendar(get, get("calendar", calendar_id))
    if tour_id:
        tour = get("tour", tour_id)
        if not tour:
            return Sources()
        calendar = get("calendar", tour["calendar_event_id"]) if tour.get("calendar_event_id") else None
        return _from_calendar(get, calendar) if tour_paired(calendar, tour) else Sources(tour=tour)
    if match_id:
        match = get("match", match_id)
        if not match:
            return Sources()
        calendar = get("calendar", match["calendar_event_id"]) if match.get("calendar_event_id") else None
        return _from_calendar(get, calendar) if match_paired(calendar, match) else Sources(match=match)
    return Sources()


def group_all(calendars: Iterable[dict], tours: Iterable[dict], matches: Iterable[dict]) -> list[Sources]:
    """Every source in exactly one group, with the same pairing rule as `resolve` (backfill and reconcile)."""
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


def _plain(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def event_core(item: dict[str, Any]) -> dict[str, Any]:
    return {f: _plain(item.get(f)) for f in EVENT_FIELDS}


def compare(expected: Iterable[dict[str, Any]], stored: Iterable[dict[str, Any]]) -> dict[str, list]:
    """Drift between the events derived from the sources and the stored Event rows."""
    exp = {e["id"]: event_core(e) for e in expected}
    act = {s["id"]: event_core(s) for s in stored}
    different = []
    for event_id in sorted(exp.keys() & act.keys()):
        diff = {f: (exp[event_id][f], act[event_id][f]) for f in EVENT_FIELDS if exp[event_id][f] != act[event_id][f]}
        if diff:
            different.append((event_id, diff))
    return {
        "missing": sorted(exp.keys() - act.keys()),
        "extra": sorted(act.keys() - exp.keys()),
        "different": different,
    }


def source_ids(item: dict[str, Any]) -> dict[str, list[str]]:
    """The source ids an event (stored or derived) names, plus the one its id encodes: what a repair refreshes."""
    calendar_ids = [item["calendar_event_id"]] if item.get("calendar_event_id") else []
    tour_ids = [item["tour_id"]] if item.get("tour_id") else []
    match_ids = [item["club_match_id"]] if item.get("club_match_id") else []
    event_id = item.get("id") or ""
    if event_id.startswith(CAL_PREFIX):
        calendar_ids.append(event_id[len(CAL_PREFIX):])
    elif event_id.startswith(MATCH_PREFIX):
        match_ids.append(event_id[len(MATCH_PREFIX):])
    elif event_id:
        tour_ids.append(event_id)
    return {"calendar_ids": sorted(set(calendar_ids)), "tour_ids": sorted(set(tour_ids)),
            "match_ids": sorted(set(match_ids))}


def link_anomalies(calendars: Iterable[dict], tours: Iterable[dict], matches: Iterable[dict]) -> dict[str, list[str]]:
    """The broken or one-sided links between the sources, and paired sources that disagree. Report only."""
    calendars, tours, matches = list(calendars), list(tours), list(matches)
    cal_by_id = {c["id"]: c for c in calendars if c.get("id")}
    tour_by_id = {t["id"]: t for t in tours if t.get("id")}
    match_by_id = {m["id"]: m for m in matches if m.get("id")}
    out: dict[str, list[str]] = {key: [] for key in (
        "tour_without_calendar", "tour_dangling_calendar", "tour_calendar_one_sided",
        "calendar_without_tour", "calendar_dangling_tour", "calendar_tour_one_sided",
        "match_dangling_calendar", "match_calendar_one_sided", "calendar_dangling_match", "calendar_match_one_sided",
        "divergent_start", "divergent_workspace", "divergent_type",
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
            if cal.get("user_group") != tour.get("user_group"):
                out["divergent_workspace"].append(cal["id"])
            if event_type(cal.get("category")) != event_type(tour.get("event_type")):
                out["divergent_type"].append(cal["id"])
        if match_ref and match_ref not in match_by_id:
            out["calendar_dangling_match"].append(cal["id"])
        elif match_ref and not match_paired(cal, match_by_id[match_ref]):
            out["calendar_match_one_sided"].append(cal["id"])
    return {key: sorted(ids) for key, ids in out.items()}


def derive_all(calendars: Iterable[dict], tours: Iterable[dict], matches: Iterable[dict], now: str) -> list[dict]:
    """Every event the sources imply (backfill and reconcile)."""
    return [build_event(group, now) for group in group_all(calendars, tours, matches)]


def same_environment(*table_names: str | None) -> bool:
    """All tables belong to the same stack: either every name is dev (`-dev-`) or none is."""
    flags = {"-dev-" in (name or "") for name in table_names}
    return len(flags) <= 1


# ── Read views (GET /events, the /calendar shadow, compare_events_api.py) ──

# What GET /events returns of an Event: what the mirror derives minus the tenant. Never the sync timestamps or the
# attributes the mirror does not own (for example `archived`).
PUBLIC_FIELDS = ("id",) + tuple(f for f in EVENT_FIELDS if f != "account_id")

# The fields of a calendar item the overview's next-events list reads (web sections/overview/app/next-events.jsx).
NEXT_EVENTS_FIELDS = ("id", "title", "start", "location", "description", "color", "participants")


def public_event(item: dict[str, Any]) -> dict[str, Any]:
    return {f: _plain(item[f]) for f in PUBLIC_FIELDS if item.get(f) is not None}


def calendar_view(event: dict[str, Any]) -> dict[str, Any]:
    """An Event in the shape of a GET /calendar item (the fields the web list screens read). `tourId` and
    `clubMatchId` are the PAIRED ids only: a one-sided pointer of the calendar item is not carried."""
    return {
        "id": event.get("calendar_event_id"),
        "title": event.get("title"),
        "start": event.get("start_at"),
        "end": event.get("end_at"),
        "allDay": bool(event.get("all_day")),
        "group": event.get("workspace_id"),
        "location": event.get("location"),
        "description": event.get("description"),
        "color": event.get("color"),
        "category": event.get("category"),
        "tourId": event.get("tour_id"),
        "clubMatchId": event.get("club_match_id"),
        "participants": _plain(event.get("participants") or {}),
    }


def _blank(value: Any) -> Any:
    """title and location: build_event keeps them as stored unless None or empty (`_first`), so does this."""
    return None if value is None or value == "" else value


def next_events_projection(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Calendar-shaped items reduced to what next-events reads, normalized so both sources compare equal: the start
    as UTC ISO with whole seconds, blank texts as None, participants as a plain map of strings. Items with no
    readable start are left out (the Event index does not hold them and next-events never shows them)."""
    out = []
    for item in items:
        start = to_utc_iso(item.get("start"))
        if start is None:
            continue
        out.append({
            "id": item.get("id"),
            "title": _blank(item.get("title")),
            "start": start,
            "location": _blank(item.get("location")),
            "description": _text(item.get("description")),
            "color": _text(item.get("color")),
            "participants": _participants(item) or {},
        })
    return sorted(out, key=lambda row: (row["start"], str(row["id"])))


def diff_by_id(left: Iterable[dict[str, Any]], right: Iterable[dict[str, Any]]) -> dict[str, list]:
    """Rows keyed by `id`: missing on the right, extra on the right, and the FIELD NAMES that differ (never values)."""
    a = {row["id"]: row for row in left}
    b = {row["id"]: row for row in right}
    different = []
    for row_id in sorted(a.keys() & b.keys(), key=str):
        fields = sorted(f for f in a[row_id].keys() | b[row_id].keys() if a[row_id].get(f) != b[row_id].get(f))
        if fields:
            different.append((row_id, fields))
    return {"missing": sorted(a.keys() - b.keys(), key=str), "extra": sorted(b.keys() - a.keys(), key=str),
            "different": different}
