"""Lineup rows in Participation: a club match's call-up (called up, starter or sub, minutes) and the stats recorded
on it, one row per lineup entry (step 3 of the entity re-architecture). Pure functions only.

`ClubMatch.lineup` stays the source of truth; these rows are a mirror with `source = "lineup"`, invisible to every
booker reader (core/participation.is_booker_row). The id is keyed by the MATCH (`lineup#<match id>#<roster entry
id>`), not by the event, because a match's event id changes when it is linked to or unlinked from a calendar event;
`event_id` is re-derived on every sync. A guest (a roster entry without a user) gets `user_id = "guest#<roster entry
id>"`, so the row stays in the event and user indexes; Cognito user ids never contain "#".
"""
from typing import Any, Iterable

LINEUP_SOURCE = "lineup"
STATUS = {"titular": "starter", "suplente": "sub"}
# Compared by the reconcile (everything the mirror derives).
LINEUP_FIELDS = (
    "account_id", "event_id", "club_match_id", "roster_entry_id", "competition_id", "user_id", "guest", "name",
    "called_up", "lineup_status", "minutes", "goals", "assists", "mvp", "late", "yellow_card", "red_card",
)
STAT_FIELDS = ("goals", "assists", "mvp", "late", "yellow_card", "red_card")


def lineup_row_id(match_id: str, roster_entry_id: str) -> str:
    return f"{LINEUP_SOURCE}#{match_id}#{roster_entry_id}"


def guest_user_id(roster_entry_id: str) -> str:
    return f"guest#{roster_entry_id}"


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def plan_lineup_rows(match: dict[str, Any], roster_by_id: dict[str, dict[str, Any]], event_id: str,
                     now: str) -> list[dict[str, Any]]:
    """The lineup rows of one stored match. Entries whose roster entry no longer exists are skipped."""
    rows = []
    lineup = match.get("lineup") if isinstance(match.get("lineup"), dict) else {}
    for entry in lineup.get("entries") or []:
        roster_entry_id = entry.get("roster_entry_id") if isinstance(entry, dict) else None
        roster = roster_by_id.get(roster_entry_id) if roster_entry_id else None
        if roster is None:
            continue
        user_id = roster.get("user_id")
        row = {
            "id": lineup_row_id(match["id"], roster_entry_id),
            "source": LINEUP_SOURCE,
            "account_id": match["account_id"],
            "event_id": event_id,
            "club_match_id": match["id"],
            "roster_entry_id": roster_entry_id,
            "user_id": user_id or guest_user_id(roster_entry_id),
            "guest": not user_id,
            "called_up": bool(entry.get("called_up")),
            "lineup_status": STATUS.get(entry.get("status") or "", ""),
            "minutes": _int(entry.get("minutes")),
            "goals": _int(entry.get("goals")),
            "assists": _int(entry.get("assists")),
            "mvp": bool(entry.get("mvp")),
            "late": bool(entry.get("late")),
            "yellow_card": bool(entry.get("yellow_card")),
            "red_card": bool(entry.get("red_card")),
            "created_at": now,
            "updated_at": now,
        }
        if match.get("tournament_id"):
            row["competition_id"] = match["tournament_id"]
        if not user_id and roster.get("guest_name"):
            row["name"] = roster["guest_name"]
        rows.append(row)
    return rows


def _core(row: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for field in LINEUP_FIELDS:
        value = row.get(field)
        if field in ("minutes", "goals", "assists"):
            value = _int(value)
        elif field in ("guest", "called_up", "mvp", "late", "yellow_card", "red_card"):
            value = bool(value)
        out[field] = value
    return out


def lineup_drift(planned: Iterable[dict[str, Any]], stored: Iterable[dict[str, Any]]) -> dict[str, list]:
    exp = {r["id"]: _core(r) for r in planned}
    act = {r["id"]: _core(r) for r in stored if r.get("source") == LINEUP_SOURCE}
    different = []
    for row_id in sorted(exp.keys() & act.keys()):
        diff = {f: (exp[row_id][f], act[row_id][f]) for f in LINEUP_FIELDS if exp[row_id][f] != act[row_id][f]}
        if diff:
            different.append((row_id, diff))
    return {"missing": sorted(exp.keys() - act.keys()), "extra": sorted(act.keys() - exp.keys()),
            "different": different}


def stat_conflicts(lineup_rows: Iterable[dict[str, Any]],
                   booker_rows: Iterable[dict[str, Any]]) -> list[tuple[str, str, list[str]]]:
    """`(event_id, user_id, fields)` where a called-up USER's lineup stats differ from their booker row of the same
    event (the two copies a linked match has today). Report only: neither side is changed."""
    bookers = {(r.get("event_id"), r.get("user_id")): r for r in booker_rows
               if (r.get("source") or "booker") == "booker"}
    out = []
    for row in lineup_rows:
        if row.get("guest") or not row.get("called_up"):
            continue
        booker = bookers.get((row.get("event_id"), row.get("user_id")))
        if booker is None:
            continue
        fields = [f for f in STAT_FIELDS if _core(row)[f] != _core(booker)[f]]
        if fields:
            out.append((row["event_id"], row["user_id"], fields))
    return sorted(out)
