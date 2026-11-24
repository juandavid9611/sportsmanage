"""The generic subject of a charge (a PaymentRequest row): what the money is for.

Step 4 of the re-architecture replaces the finance-only `tournament_id` link with a subject, indexed by the sparse
`subject_index` on `subject_key` = "{subject_type}#{subject_id}". Manual charges carry no key (not indexed).
Precedence (one subject per charge): finance tournament link, then the caller's explicit subject, then the order,
then manual. Pure functions only.
"""
import os
from typing import Any, Callable, Iterable

SUBJECT_TYPES = ("finance_tournament", "tournament", "order", "manual", "competition", "event", "team_fee")
SUBJECT_FIELDS = ("subject_type", "subject_id", "subject_key")
FINE_CATEGORY = "tournament_fine"

Subject = tuple[str, "str | None"]


def subject_writes_enabled() -> bool:
    """Kill switch: CHARGE_SUBJECT_WRITES=off stops writing the subject attributes (unset/other = on)."""
    return os.environ.get("CHARGE_SUBJECT_WRITES", "").strip().lower() != "off"


def subject_key(subject_type: str, subject_id: str | None) -> str | None:
    return f"{subject_type}#{subject_id}" if subject_id else None


def subject_attrs(subject_type: str, subject_id: str | None = None) -> dict[str, Any]:
    """The stored attributes of a subject. `manual` has no id and no key; every other type needs an id."""
    if subject_type not in SUBJECT_TYPES:
        raise ValueError(f"unknown subject_type {subject_type!r}")
    if subject_type == "manual":
        if subject_id:
            raise ValueError("a manual subject has no id")
        return {"subject_type": "manual"}
    if not subject_id:
        raise ValueError(f"subject_type {subject_type!r} needs a subject_id")
    return {"subject_type": subject_type, "subject_id": subject_id, "subject_key": subject_key(subject_type, subject_id)}


def derive_subject(item: dict[str, Any], explicit: Subject | None = None) -> Subject:
    """The subject of a charge from its stored fields and the caller's explicit subject (ignored without an id)."""
    if item.get("tournament_id"):
        return "finance_tournament", item["tournament_id"]
    if explicit and explicit[1]:
        return explicit[0], explicit[1]
    if item.get("order_id"):
        return "order", item["order_id"]
    return "manual", None


def stored_subject(row: dict[str, Any]) -> tuple[str | None, str | None]:
    return row.get("subject_type"), row.get("subject_id")


def _explicit_of(row: dict[str, Any]) -> Subject | None:
    """A stored subject that only the caller could know (not derivable from tournament_id / order_id)."""
    stype, sid = stored_subject(row)
    return (stype, sid) if stype not in (None, "finance_tournament", "order", "manual") and sid else None


def subject_update(raw: dict[str, Any], new_tournament_id: str | None) -> tuple[dict[str, Any], list[str]]:
    """`(sets, removes)` for the subject when the finance tournament link of `raw` becomes `new_tournament_id`
    (None = unlinked). A field is never in both."""
    after = {k: v for k, v in raw.items() if k != "tournament_id"}
    if new_tournament_id:
        after["tournament_id"] = new_tournament_id
    sets = subject_attrs(*derive_subject(after, _explicit_of(raw)))
    removes = [f for f in SUBJECT_FIELDS if f not in sets and f in raw]
    return sets, removes


def expected_subject(row: dict[str, Any], resolve_fine: Callable[[dict[str, Any]], str | None]) -> Subject | None:
    """What the subject of an existing row should be. None = a card fine whose tournament cannot be resolved any
    more (event or match deleted): unverifiable, never reported as drift."""
    if row.get("tournament_id"):
        return "finance_tournament", row["tournament_id"]
    if row.get("category") == FINE_CATEGORY and row.get("reference"):
        tournament_id = resolve_fine(row)
        return ("tournament", tournament_id) if tournament_id else None
    if row.get("order_id"):
        return "order", row["order_id"]
    return "manual", None


def plan_subject_backfill(rows: Iterable[dict[str, Any]], resolve_fine) -> dict[str, Any]:
    """Create-only plan: `updates` [(id, attrs)] for rows without `subject_type`; unresolved fines become manual
    (listed in `unresolved_fines`, so the reconcile treats a later explicit value as unverifiable, not drift)."""
    updates: list[tuple[str, dict[str, Any]]] = []
    counts: dict[str, int] = {}
    unresolved: list[str] = []
    already = 0
    for row in rows:
        if row.get("subject_type"):
            already += 1
            continue
        subject = expected_subject(row, resolve_fine)
        if subject is None:
            unresolved.append(row["id"])
            subject = ("manual", None)
        updates.append((row["id"], subject_attrs(*subject)))
        counts[subject[0]] = counts.get(subject[0], 0) + 1
    return {"updates": updates, "counts": counts, "unresolved_fines": unresolved, "already": already}


def compare_subjects(rows: Iterable[dict[str, Any]], resolve_fine) -> dict[str, list]:
    """Drift between the subject each row should have and the stored one (including a stale `subject_key`)."""
    missing, different, unverifiable = [], [], []
    for row in rows:
        if not row.get("subject_type"):
            missing.append(row["id"])
            continue
        expected = expected_subject(row, resolve_fine)
        if expected is None:
            unverifiable.append(row["id"])
            continue
        stored = stored_subject(row)
        if stored != expected or row.get("subject_key") != subject_key(*expected):
            different.append((row["id"], expected, stored))
    return {"missing": sorted(missing), "different": sorted(different), "unverifiable": sorted(unverifiable)}


def same_environment(*table_names: str | None) -> bool:
    """All tables belong to the same stack: all dev (`-dev-` in the name) or none."""
    return len({"-dev-" in (name or "") for name in table_names}) <= 1


def make_fine_resolver(get_event, get_match, get_tournament) -> Callable[[dict[str, Any]], str | None]:
    """`resolve(row) -> tournament id | None` for a card fine: reference (match event id) -> match -> tournament,
    accepted only when the tournament belongs to the charge's account. Lookups are cached (scripts resolve many)."""
    cache: dict[str, str | None] = {}

    def tournament_of_event(event_id: str) -> str | None:
        if event_id not in cache:
            event = get_event(event_id) or {}
            match = get_match(event["match_id"]) if event.get("match_id") else None
            cache[event_id] = (match or {}).get("tournament_id")
        return cache[event_id]

    def resolve(row: dict[str, Any]) -> str | None:
        reference = row.get("reference")
        tournament_id = tournament_of_event(reference) if reference else None
        if not tournament_id:
            return None
        tournament = get_tournament(tournament_id) or {}
        account_id = row.get("account_id")
        return tournament_id if account_id and tournament.get("account_id") == account_id else None

    return resolve
