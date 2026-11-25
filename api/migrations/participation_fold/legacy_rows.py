"""Frozen copies of the legacy Participation row rules (plan participation-fold-in, P0.1). Pure functions only.

Verbatim copies, taken at develop @ 2744acd, of `core/participation.py` (`booker_core`, `participation_core`,
`from_booker`: the rows mirrored from the event's `bookers` map) and `core/lineups.py` (`plan_lineup_rows`,
`stat_conflicts`, `STATUS`: the `lineup#<club_match_id>#<roster entry>` rows). The fold, its report and the rollback
(`reverse_fold.py`) need them after P1 deletes the originals; do not change them, they describe stored data.
"""
from typing import Any, Iterable

# ── core/participation.py ──

# (Participation field, legacy booker key)
_FLAGS = (("attended", "approved"), ("late", "late"), ("yellow_card", "yellowCard"), ("red_card", "redCard"),
          ("mvp", "mvp"))
_COUNTERS = (("goals", "goals"), ("assists", "assists"))
CORE_FIELDS = tuple(name for name, _ in _FLAGS + _COUNTERS)


def participation_id(event_id: str, user_id: str) -> str:
    return f"{event_id}#{user_id}"


def _to_int(value: Any) -> int:
    """Counter coercion: falsy -> 0, numeric (int, Decimal, "3") -> int (Decimal("1.5") truncates to 1, True is 1),
    anything that is not a whole number ("abc", "1.5", [], {}) -> 0 instead of raising."""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def booker_core(booker: dict[str, Any] | None) -> dict[str, Any]:
    """The mirrored fields of a booker, with the defaults every reader has always assumed (False / 0).
    DynamoDB hands numbers back as Decimal, so values are coerced."""
    booker = booker if isinstance(booker, dict) else {}
    core: dict[str, Any] = {}
    for name, key in _FLAGS:
        core[name] = bool(booker.get(key))
    for name, key in _COUNTERS:
        core[name] = _to_int(booker.get(key))
    return core


def participation_core(item: dict[str, Any]) -> dict[str, Any]:
    """The same fields read back from a stored Participation item."""
    core: dict[str, Any] = {}
    for name, _ in _FLAGS:
        core[name] = bool(item.get(name))
    for name, _ in _COUNTERS:
        core[name] = _to_int(item.get(name))
    return core


def from_booker(event: dict[str, Any], user_id: str, booker: dict[str, Any], now: str) -> dict[str, Any]:
    """The Participation item for one booker of an event (event in stored form)."""
    item: dict[str, Any] = {
        "id": participation_id(event["id"], user_id),
        "account_id": event["account_id"],
        "event_id": event["id"],
        "user_id": user_id,
        **booker_core(booker),
        "created_at": now,
        "updated_at": now,
    }
    if booker.get("name"):
        item["name"] = booker["name"]
    if event.get("calendar_event_id"):
        item["calendar_event_id"] = event["calendar_event_id"]
    return item


# ── core/lineups.py ──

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
