"""Participation: one record per (event, person), the single home of a person's attendance and match stats.

Step 1 mirrors `Tour.bookers` into it (the tour id is the event id) so analytics can later read it instead of the
whole-map `bookers`. Pure functions only. The id is deterministic, so every write is idempotent.
"""

from typing import Any, Iterable

# (Participation field, booker key)
_FLAGS = (("attended", "approved"), ("late", "late"), ("yellow_card", "yellowCard"), ("red_card", "redCard"),
          ("mvp", "mvp"))
_COUNTERS = (("goals", "goals"), ("assists", "assists"))
CORE_FIELDS = tuple(name for name, _ in _FLAGS + _COUNTERS)


def participation_id(event_id: str, user_id: str) -> str:
    return f"{event_id}#{user_id}"


def booker_core(booker: dict[str, Any] | None) -> dict[str, Any]:
    """The mirrored fields of a booker, with the defaults every reader has always assumed (False / 0).
    DynamoDB hands numbers back as Decimal, so values are coerced."""
    booker = booker if isinstance(booker, dict) else {}
    core: dict[str, Any] = {}
    for name, key in _FLAGS:
        core[name] = bool(booker.get(key))
    for name, key in _COUNTERS:
        core[name] = int(booker.get(key) or 0)
    return core


def participation_core(item: dict[str, Any]) -> dict[str, Any]:
    """The same fields read back from a stored Participation item."""
    core: dict[str, Any] = {}
    for name, _ in _FLAGS:
        core[name] = bool(item.get(name))
    for name, _ in _COUNTERS:
        core[name] = int(item.get(name) or 0)
    return core


def from_booker(tour: dict[str, Any], user_id: str, booker: dict[str, Any], now: str) -> dict[str, Any]:
    """The Participation item for one booker of a tour (tour in stored form)."""
    item: dict[str, Any] = {
        "id": participation_id(tour["id"], user_id),
        "account_id": tour["account_id"],
        "event_id": tour["id"],
        "user_id": user_id,
        **booker_core(booker),
        "created_at": now,
        "updated_at": now,
    }
    if booker.get("name"):
        item["name"] = booker["name"]
    if tour.get("calendar_event_id"):
        item["calendar_event_id"] = tour["calendar_event_id"]
    return item


def _bookers(tour: dict[str, Any] | None) -> dict[str, Any]:
    bookers = (tour or {}).get("bookers")
    return bookers if isinstance(bookers, dict) else {}


def booker_changes(before: dict[str, Any] | None, after: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    """`(upsert user ids, delete user ids)` between two stored versions of a tour (None = it does not exist).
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


def plan_backfill(tours: Iterable[dict[str, Any]], now: str) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """`(items, skipped)`: the Participation of every booker of every tour, and the `(tour_id, user_id)` of
    bookers that are not a dict (reported, never guessed)."""
    items: list[dict[str, Any]] = []
    skipped: list[tuple[str, str]] = []
    for tour in tours:
        for user_id, booker in _bookers(tour).items():
            if isinstance(booker, dict):
                items.append(from_booker(tour, user_id, booker, now))
            else:
                skipped.append((tour["id"], user_id))
    return items, skipped


def compare(tours: Iterable[dict[str, Any]], participations: Iterable[dict[str, Any]]) -> dict[str, list]:
    """Drift between `Tour.bookers` (the source of truth in step 1) and the stored Participations."""
    expected: dict[str, dict[str, Any]] = {}
    for tour in tours:
        for user_id, booker in _bookers(tour).items():
            if isinstance(booker, dict):
                expected[participation_id(tour["id"], user_id)] = booker_core(booker)
    actual = {p["id"]: participation_core(p) for p in participations}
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
    tours: list[dict[str, Any]], participations: list[dict[str, Any]], now: str
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """`(upserts, deletes)` that make the Participations match `Tour.bookers`: the items to upsert (missing and
    different rows) and the `(id, account_id)` of the extra rows to delete (account taken from the stored row)."""
    drift = compare(tours, participations)
    to_upsert = set(drift["missing"]) | {pid for pid, _ in drift["different"]}
    upserts = []
    for tour in tours:
        for user_id, booker in _bookers(tour).items():
            if isinstance(booker, dict) and participation_id(tour["id"], user_id) in to_upsert:
                upserts.append(from_booker(tour, user_id, booker, now))
    stored = {p["id"]: p.get("account_id", "") for p in participations}
    deletes = [(pid, stored[pid]) for pid in drift["extra"]]
    return upserts, deletes
