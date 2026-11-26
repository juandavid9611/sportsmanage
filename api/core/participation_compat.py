"""The OLD per-person wire, rendered from the Participation rows (plan participation-fold-in, section 4 "Compat").
Pure functions only. Lives for the compatibility window P1 -> P2 (an old web bundle still reads and writes the old
shapes) and is deleted in P2 with its routes; new code never uses it.

The old wire had three maps on the event: `participants` (user id -> name: who signed up), `bookers` (user id -> the
old attendance entry, camelCase) and `lineup` (`{entries, saved_at}`: the call-up, with per-entry stats). The rows
hold the same facts once; this module renders the maps back and translates the old `{name, value}` patches and
the old lineup `status` values.
"""
from typing import Any, Iterable

from core.participation import (
    COUNTERS, ParticipationError, has_attendance, is_guest, _int,
)

# Old lineup status -> stored call-up status.
LEGACY_STATUS = {"titular": "starter", "suplente": "sub", "": ""}
_STATUS_OF = {"starter": "titular", "sub": "suplente"}
# Old patch field name (attendance entry or lineup stat) -> row field.
LEGACY_FIELDS = {"approved": "attended", "late": "late", "yellowCard": "yellow_card", "redCard": "red_card",
                 "mvp": "mvp", "goals": "goals", "assists": "assists"}
# Row field -> old attendance entry key.
_ENTRY_KEYS = (("approved", "attended"), ("late", "late"), ("yellowCard", "yellow_card"), ("redCard", "red_card"),
               ("mvp", "mvp"))
_LINEUP_STATS = ("goals", "assists", "mvp", "late", "yellow_card", "red_card")


def _attendance_entry(row: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {"id": row.get("user_id"), "name": row.get("name") or "", "avatarUrl": None, "guests": 1}
    for key, name in _ENTRY_KEYS:
        entry[key] = bool(row.get(name))
    for counter in COUNTERS:
        entry[counter] = _int(row.get(counter))
    return entry


def _lineup_entry(row: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {"roster_entry_id": row["roster_entry_id"], "called_up": bool(row.get("called_up")),
                             "status": _STATUS_OF.get(row.get("lineup_status") or "", ""),
                             "minutes": _int(row.get("minutes"))}
    for stat in _LINEUP_STATS:
        entry[stat] = _int(row.get(stat)) if stat in COUNTERS else bool(row.get(stat))
    return entry


def legacy_maps(event: dict[str, Any], rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """The old `participants`, `bookers` and (only once a call-up was saved: `lineup_saved_at`) `lineup` of one event
    from its rows. A user's lineup entry carries the row's stats (one copy: the attendance value, plan D8); entries
    are ordered by roster entry id."""
    rows = sorted(rows, key=lambda r: str(r.get("id")))
    users = [r for r in rows if not is_guest(r) and r.get("user_id")]
    out: dict[str, Any] = {
        "participants": {r["user_id"]: r.get("name") or "" for r in users if r.get("rsvp") == "yes"},
        "bookers": {r["user_id"]: _attendance_entry(r) for r in users if has_attendance(r)},
    }
    if event.get("lineup_saved_at"):
        entries = [_lineup_entry(r) for r in rows if r.get("roster_entry_id")]
        out["lineup"] = {"entries": sorted(entries, key=lambda e: e["roster_entry_id"]),
                         "saved_at": event["lineup_saved_at"]}
    return out


def _parse_bool(value: Any) -> bool:
    """The old lenient flag parsing ("true", "1", "yes", "y", "t" are true; anything else false)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y", "t"}
    if isinstance(value, (int, float)):
        return bool(value)
    return False


def legacy_patch(name: str, value: Any) -> dict[str, Any]:
    """The partial patch body of one old `{name, value}` patch (attendance entry or lineup stat)."""
    field = LEGACY_FIELDS.get(name)
    if field is None:
        raise ParticipationError(f"Property {name} not found")
    if field in COUNTERS:
        try:
            return {field: int(str(value).strip())}
        except (TypeError, ValueError):
            raise ParticipationError(f"Invalid integer value for {name}: {value}")
    return {field: _parse_bool(value)}


# The names the old lineup stat patch accepted (no attendance field).
LEGACY_LINEUP_STATS = ("goals", "assists", "mvp", "late", "yellowCard", "redCard")


def legacy_lineup_patch(name: str, value: Any) -> dict[str, Any]:
    """The partial patch body of one old lineup stat patch `{name, value}`: the stats only, as the old route."""
    if name not in LEGACY_LINEUP_STATS:
        raise ParticipationError(f"Property {name} not found")
    return legacy_patch(name, value)


def legacy_lineup_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """A lineup body entry with the old `status` (titular | suplente | "") turned into `lineup_status`; an explicit
    `lineup_status` wins."""
    out = {k: v for k, v in entry.items() if k != "status"}
    if not out.get("lineup_status"):
        status = entry.get("status") or ""
        if status not in LEGACY_STATUS:
            raise ParticipationError(f"Invalid lineup status '{status}'")
        out["lineup_status"] = LEGACY_STATUS[status]
    return out
