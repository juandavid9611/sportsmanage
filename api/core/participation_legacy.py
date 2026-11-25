"""INTERIM (plan participation-fold-in, P1): the step-1 mirror rules of the legacy event attendance map, moved here
unchanged from the old `core/participation.py` when that module became the unified row core. Only the callers that
P1.5/P1.6 port or delete still import it (the old mirror, the step-1 scripts, `ParticipationReads`, insights and
`merge_events.py`); it is deleted with the last of them. New code uses `core/participation.py`.

Step 1 mirrored the bookers into it (`event_id` = the event id) so analytics can later read it instead of the
whole-map `bookers`. Pure functions only. The id is deterministic, so every write is idempotent.
"""

from typing import Any, Iterable

# (Participation field, booker key)
_FLAGS = (("attended", "approved"), ("late", "late"), ("yellow_card", "yellowCard"), ("red_card", "redCard"),
          ("mvp", "mvp"))
_COUNTERS = (("goals", "goals"), ("assists", "assists"))
CORE_FIELDS = tuple(name for name, _ in _FLAGS + _COUNTERS)

# Rows mirrored from Event.bookers carry no `source` (step 1). Other sources (the lineup mirror, step 3) set one and
# are never read, compared, repaired or deleted as bookers.
BOOKER_SOURCE = "booker"


def is_booker_row(item: dict[str, Any]) -> bool:
    return (item.get("source") or BOOKER_SOURCE) == BOOKER_SOURCE


def counts_as_attendance(item: dict[str, Any]) -> bool:
    """INTERIM (P1): the rows the old readers may count. Since P1 writes sign-up-only, call-up-only and guest rows
    without `source`, a row counts only when it is also an attendance record (`attended` present), the rule of
    core/participation.has_attendance the readers adopt in P1.5."""
    return is_booker_row(item) and item.get("attended") is not None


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


def _bookers(event: dict[str, Any] | None) -> dict[str, Any]:
    bookers = (event or {}).get("bookers")
    return bookers if isinstance(bookers, dict) else {}


def booker_changes(before: dict[str, Any] | None, after: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    """`(upsert user ids, delete user ids)` between two stored versions of an event (None = it does not exist).
    A user is upserted when it is new or its mirrored fields or name changed."""
    old, new = _bookers(before), _bookers(after)
    upserts = []
    for user_id, booker in new.items():
        if not isinstance(booker, dict):
            continue
        previous = old.get(user_id)
        if (
            not isinstance(previous, dict)
            or booker_core(booker) != booker_core(previous)
            or booker.get("name") != previous.get("name")
        ):
            upserts.append(user_id)
    deletes = [user_id for user_id in old if user_id not in new]
    return upserts, deletes


def plan_backfill(events: Iterable[dict[str, Any]], now: str) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """`(items, skipped)`: the Participation of every booker of every event, and the `(event_id, user_id)` of
    bookers that are not a dict (reported, never guessed)."""
    items: list[dict[str, Any]] = []
    skipped: list[tuple[str, str]] = []
    for event in events:
        for user_id, booker in _bookers(event).items():
            if isinstance(booker, dict):
                items.append(from_booker(event, user_id, booker, now))
            else:
                skipped.append((event["id"], user_id))
    return items, skipped


def compare(events: Iterable[dict[str, Any]], participations: Iterable[dict[str, Any]]) -> dict[str, list]:
    """Drift between `Event.bookers` (the source of truth in step 1) and the stored Participations."""
    expected: dict[str, dict[str, Any]] = {}
    for event in events:
        for user_id, booker in _bookers(event).items():
            if isinstance(booker, dict):
                expected[participation_id(event["id"], user_id)] = booker_core(booker)
    actual = {p["id"]: participation_core(p) for p in participations if is_booker_row(p)}
    different = []
    for pid in sorted(expected.keys() & actual.keys()):
        diff = {f: (expected[pid][f], actual[pid][f]) for f in CORE_FIELDS if expected[pid][f] != actual[pid][f]}
        if diff:
            different.append((pid, diff))
    return {
        "missing": sorted(expected.keys() - actual.keys()),
        "extra": sorted(actual.keys() - expected.keys()),
        "different": different,
    }


def plan_repair(
    events: list[dict[str, Any]], participations: list[dict[str, Any]], now: str
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """`(upserts, deletes)` that make the Participations match `Event.bookers`: the items to upsert (missing and
    different rows) and the `(id, account_id)` of the extra rows to delete (account taken from the stored row)."""
    drift = compare(events, participations)
    to_upsert = set(drift["missing"]) | {pid for pid, _ in drift["different"]}
    upserts = []
    for event in events:
        for user_id, booker in _bookers(event).items():
            if isinstance(booker, dict) and participation_id(event["id"], user_id) in to_upsert:
                upserts.append(from_booker(event, user_id, booker, now))
    stored = {p["id"]: p.get("account_id", "") for p in participations}
    deletes = [(pid, stored[pid]) for pid in drift["extra"]]
    return upserts, deletes


def fresh_upsert(fresh_event: dict[str, Any] | None, user_id: str, now: str) -> dict[str, Any] | None:
    """The item to upsert for one user from a FRESH read of the event, or None (skip) when the event is gone or
    the user's booker is gone or not a dict."""
    booker = _bookers(fresh_event).get(user_id)
    if not isinstance(booker, dict):
        return None
    return from_booker(fresh_event, user_id, booker, now)


def delete_still_valid(fresh_event: dict[str, Any] | None, user_id: str) -> bool:
    """True when a FRESH read of the event still has this user as a dict booker: the Participation is valid and
    must not be deleted."""
    return isinstance(_bookers(fresh_event).get(user_id), dict)


def same_environment(event_table_name: str | None, participation_table_name: str | None) -> bool:
    """Both tables belong to the same stack: either both are dev (`-dev-` in the name) or neither is."""
    return ("-dev-" in (event_table_name or "")) == ("-dev-" in (participation_table_name or ""))


def booker_from_participation(item: dict[str, Any]) -> dict[str, Any]:
    """A booker-shaped dict (the keys the readers use) rebuilt from a stored Participation."""
    core = participation_core(item)
    return {
        "id": item.get("user_id"),
        "name": item.get("name") or "",
        "avatarUrl": None,
        "approved": core["attended"],
        "late": core["late"],
        "yellowCard": core["yellow_card"],
        "redCard": core["red_card"],
        "mvp": core["mvp"],
        "goals": core["goals"],
        "assists": core["assists"],
    }


def bookers_by_event(participations: Iterable[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """`{event_id: {user_id: booker}}`, each event's bookers ordered by user id so results are deterministic."""
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    ordered = sorted(participations, key=lambda p: (str(p.get("event_id") or ""), str(p.get("user_id") or "")))
    for item in ordered:
        event_id, user_id = item.get("event_id"), item.get("user_id")
        if not event_id or not user_id or not counts_as_attendance(item):
            continue
        grouped.setdefault(event_id, {})[user_id] = booker_from_participation(item)
    return grouped


def with_participation_bookers(events: Iterable[dict[str, Any]],
                               participations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copies of the events whose `bookers` come from Participation (an event with no rows gets `{}`).
    The input events are never mutated."""
    by_event = bookers_by_event(participations)
    return [{**event, "bookers": by_event.get(event.get("id"), {})} for event in events]
