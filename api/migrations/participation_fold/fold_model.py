"""The fold of the per-person event data into one Participation row per (event, person) (plan participation-fold-in,
section 3). Pure functions only: no table is read or written here.

Per ClubEvent item, with the roster entries by id and the stored Participation rows:
  1. `participants[uid]` (legacy RSVP map) -> row(uid): `rsvp = "yes"`, `name`.
  2. `bookers[uid]` (legacy attendance map; non-dict values are listed and skipped) -> row(uid): `attended` (from
     `approved`), `late`, the five stats, `name`; `rsvp = "yes"` when uid is in `participants`, else `"no"` (D2).
  3. `lineup.entries[*]` whose roster entry exists and belongs to the event's competition (others are listed as
     `orphan_lineup_entry` and dropped) -> row(person): the call-up fields; stats: with an attendance entry, every
     differing stat is a conflict resolved by the decisions (default: the attendance value, D8); without one, the
     lineup stats. A guest (roster entry without a user) is `guest#<roster entry>`, `guest: true`, `name`.
  4. `lineup.saved_at` -> `lineup_saved_at` on the event (an event write when it differs).
  5. Stored rows that the target does not hold are deleted: `lineup#...` rows, rows of a missing event
     (`orphan_row`), rows of a person the maps no longer have (`stale_row`). Drift between a stored row and the
     attendance map is reported (`booker_row_drift`, field names); the maps win. A deleted `lineup#` row that differs
     from what the old mirror derives from its lineup map entry, holds attributes the mirror never wrote
     (`extra:<name>`) or has no entry is reported (`lineup_row_drift`): its data is only in the export after the fold.
Absent values are omitted (never None). `created_at`/`updated_at` are added only to the writes, so the targets and
the digest do not depend on the time of the run.
"""
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from migrations.participation_fold.common import to_plain
from migrations.participation_fold.legacy_rows import (
    LINEUP_FIELDS, LINEUP_SOURCE, STAT_FIELDS, STATUS, _core, _int, booker_core, guest_user_id, participation_core,
    plan_lineup_rows,
)

# Every attribute the fold decides on a row (the unified row of section 2, without the timestamps).
ROW_FIELDS = (
    "id", "account_id", "workspace_id", "event_id", "user_id", "guest", "name", "rsvp", "attended", "late",
    "roster_entry_id", "called_up", "lineup_status", "minutes", "goals", "assists", "yellow_card", "red_card", "mvp",
)
# Written by the old mirrors, not any more: removed from a kept row.
RETIRED_FIELDS = ("source", "club_match_id", "competition_id")
# Set on an event by reverse_fold (reverse_model.REVERSED_MARK / REVERSED_AT); removed by a re-fold.
ROLLBACK_MARKS = ("participation_reversed_since", "participation_reversed_at")
DECISION_SIDES = ("booker", "lineup")  # D8: the attendance (Reportes) value or the lineup (Convocatoria) value
NOTE_KINDS = (
    "name_mismatch", "non_dict_booker", "booker_without_details", "orphan_lineup_entry", "orphan_row", "stale_row",
    "duplicate_person", "booker_row_drift", "lineup_row_drift", "attendance_id_mismatch", "malformed_map", "event_without_account", "account_mismatch",
    "unused_decision",
)
COUNT_KINDS = ("rsvp_only", "booker_only", "rsvp_and_booker", "lineup_merged_into_booker",
               "lineup_user_without_booker", "guest")


@dataclass
class FoldPlan:
    targets: dict[str, dict[str, Any]]          # row id -> the row the fold wants (no timestamps)
    creates: list[dict[str, Any]]               # new rows (target + created_at/updated_at)
    updates: list[dict[str, Any]]               # {"id", "account_id", "set", "remove"} on stored rows
    deletes: list[dict[str, Any]]               # {"id", "account_id", "reason"}
    event_writes: list[dict[str, Any]]          # {"id", "account_id", "set": {"lineup_saved_at"}}
    conflicts: list[dict[str, Any]]             # one per (pair, field), see _conflicts
    notes: dict[str, list[str]]                 # kind -> ids (and field names), never values
    counts: dict[str, int]
    decisions: dict[str, Any] = field(default_factory=dict)  # the normalized decisions used
    missing_decisions: list[str] = field(default_factory=list)  # conflict pairs without an explicit decision


def conflict_key(event_id: str, person_id: str) -> str:
    """The key of a conflicting pair in the decisions file: the id of the pair's row."""
    return f"{event_id}#{person_id}"


def row_id(event_id: str, person_id: str) -> str:
    return f"{event_id}#{person_id}"


def _map(item: dict[str, Any], name: str, notes: dict[str, list[str]]) -> dict[str, Any]:
    value = item.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        notes["malformed_map"].append(f"{item['id']} {name}")
        return {}
    return value


def normalize_decisions(decisions: dict[str, Any] | None) -> dict[str, Any]:
    """`{key: "booker" | "lineup" | {field: "booker" | "lineup"}}`; anything else raises ValueError."""
    out: dict[str, Any] = {}
    for key, value in (decisions or {}).items():
        if isinstance(value, str) and value in DECISION_SIDES:
            out[key] = value
        elif isinstance(value, dict) and value and all(
                f in STAT_FIELDS and v in DECISION_SIDES for f, v in value.items()):
            out[key] = dict(sorted(value.items()))
        else:
            raise ValueError(f"invalid decision for {key}: use \"booker\", \"lineup\" or {{<stat>: <side>}}")
    return out


def _side(decision: Any, stat: str) -> str:
    if isinstance(decision, dict):
        return decision.get(stat, "booker")
    return decision or "booker"


def _lineup_stats(entry: dict[str, Any]) -> dict[str, Any]:
    return {stat: _int(entry.get(stat)) if stat in ("goals", "assists") else bool(entry.get(stat))
            for stat in STAT_FIELDS}


def _event_rows(item: dict[str, Any], roster_by_id: dict[str, dict], decisions: dict[str, Any],
                notes: dict[str, list[str]], counts: dict[str, int], conflicts: list[dict[str, Any]]) -> dict:
    """The target rows of one event, by person id."""
    event_id = item["id"]
    base = {"account_id": item["account_id"], "event_id": event_id}
    if item.get("workspace_id"):
        base["workspace_id"] = item["workspace_id"]
    people: dict[str, dict[str, Any]] = {}

    def row(person_id: str) -> dict[str, Any]:
        if person_id not in people:
            people[person_id] = {"id": row_id(event_id, person_id), **base, "user_id": person_id}
        return people[person_id]

    participants = _map(item, "participants", notes)
    for user_id, name in participants.items():
        target = row(user_id)
        target["rsvp"] = "yes"
        if isinstance(name, str) and name:
            target["name"] = name

    attendance: dict[str, dict[str, Any]] = {}
    for user_id, entry in _map(item, "bookers", notes).items():
        if not isinstance(entry, dict):
            notes["non_dict_booker"].append(row_id(event_id, user_id))
            continue
        attendance[user_id] = entry
        if entry.get("id") != user_id:  # the old web keys its attendance grid by it; compat renders the user id
            notes["attendance_id_mismatch"].append(row_id(event_id, user_id))
        target = row(user_id)
        target.update(booker_core(entry))
        target["rsvp"] = "yes" if user_id in participants else "no"
        if entry.get("name"):
            if target.get("name") and target["name"] != entry["name"]:
                notes["name_mismatch"].append(target["id"])
            target["name"] = entry["name"]
        counts["rsvp_and_booker" if user_id in participants else "booker_only"] += 1
        if item.get("has_details") is not True:
            notes["booker_without_details"].append(target["id"])
    counts["rsvp_only"] += sum(1 for user_id in participants if user_id not in attendance)

    lineup = _map(item, "lineup", notes)
    entries = lineup.get("entries") or []
    if not isinstance(entries, list):
        notes["malformed_map"].append(f"{event_id} lineup.entries")
        entries = []
    called: set[str] = set()
    for index, entry in enumerate(entries):
        roster_entry_id = entry.get("roster_entry_id") if isinstance(entry, dict) else None
        roster = roster_by_id.get(roster_entry_id) if roster_entry_id else None
        if not roster_entry_id:
            notes["orphan_lineup_entry"].append(f"{event_id}#entry{index}")
            continue
        if roster is None or not item.get("competition_id") or roster.get("tournament_id") != item[
                "competition_id"]:
            notes["orphan_lineup_entry"].append(f"{event_id}#{roster_entry_id}")
            continue
        user_id = roster.get("user_id")
        person_id = user_id or guest_user_id(roster_entry_id)
        if person_id in called:
            notes["duplicate_person"].append(row_id(event_id, person_id))
            continue
        called.add(person_id)
        target = row(person_id)
        target.update({"roster_entry_id": roster_entry_id, "called_up": bool(entry.get("called_up")),
                       "lineup_status": STATUS.get(entry.get("status") or "", ""),
                       "minutes": _int(entry.get("minutes"))})
        stats = _lineup_stats(entry)
        if not user_id:
            target["guest"] = True
            if roster.get("guest_name"):
                target["name"] = roster["guest_name"]
            target.update(stats)
            counts["guest"] += 1
        elif user_id in attendance:
            counts["lineup_merged_into_booker"] += 1
            key = conflict_key(event_id, person_id)
            for stat in STAT_FIELDS:
                if stats[stat] == target[stat]:
                    continue
                side = _side(decisions.get(key), stat)
                conflicts.append({"key": key, "event_id": event_id, "person_id": person_id, "field": stat,
                                  "booker": target[stat], "lineup": stats[stat], "called_up": target["called_up"],
                                  "decision": side, "explicit": key in decisions,
                                  "review": bool(stats[stat]) and not target[stat]})
                if side == "lineup":
                    target[stat] = stats[stat]
        else:
            target.update(stats)
            counts["lineup_user_without_booker"] += 1
    return people


def _diff(target: dict[str, Any], stored: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    plain = to_plain(stored)
    sets = {f: v for f, v in target.items() if f != "id" and plain.get(f) != v}
    removes = sorted(f for f in (*ROW_FIELDS, *RETIRED_FIELDS) if f in stored and f not in target)
    return sets, removes


_LINEUP_BOOKKEEPING = {"id", "source", "created_at", "updated_at"}


def mirrored_lineup(event: dict[str, Any], roster_by_id: dict[str, dict]) -> dict[str, dict[str, Any]]:
    """The `lineup#` rows the old mirror derived from the event's lineup map, by id (legacy_rows.plan_lineup_rows)."""
    lineup = event.get("lineup") if isinstance(event.get("lineup"), dict) else None
    if not lineup or not event.get("club_match_id") or not isinstance(lineup.get("entries"), list):
        return {}
    match = {"id": event["club_match_id"], "account_id": event.get("account_id"), "lineup": lineup}
    if event.get("competition_id"):
        match["tournament_id"] = event["competition_id"]
    entries = [e for e in lineup["entries"] if isinstance(e, dict)]
    return {r["id"]: r for r in plan_lineup_rows({**match, "lineup": {**lineup, "entries": entries}}, roster_by_id,
                                                 event["id"], "")}


def build(events: Iterable[dict[str, Any]], roster_by_id: dict[str, dict[str, Any]],
          rows: Iterable[dict[str, Any]], decisions: dict[str, Any] | None, now: str) -> FoldPlan:
    """The fold plan for the whole tables (events and rows as stored, roster entries by id)."""
    decisions = normalize_decisions(decisions)
    notes: dict[str, list[str]] = {kind: [] for kind in NOTE_KINDS}
    counts: dict[str, int] = {kind: 0 for kind in COUNT_KINDS}
    conflicts: list[dict[str, Any]] = []
    targets: dict[str, dict[str, Any]] = {}
    event_writes: list[dict[str, Any]] = []
    attendance_of: dict[str, dict[str, Any]] = {}  # row id -> its legacy attendance entry (drift report)
    events_by_id: dict[str, dict[str, Any]] = {}
    for item in sorted(events, key=lambda e: str(e.get("id"))):
        events_by_id[item["id"]] = item
        if not item.get("account_id"):
            notes["event_without_account"].append(item["id"])
            continue
        people = _event_rows(item, roster_by_id, decisions, notes, counts, conflicts)
        for target in people.values():
            targets[target["id"]] = target
        bookers = item.get("bookers") if isinstance(item.get("bookers"), dict) else {}
        for user_id, entry in bookers.items():
            if isinstance(entry, dict):
                attendance_of[row_id(item["id"], user_id)] = entry
        lineup = item.get("lineup") if isinstance(item.get("lineup"), dict) else {}
        saved_at = lineup.get("saved_at")
        marks = sorted(m for m in ROLLBACK_MARKS if m in item)  # a re-fold after a rollback clears its marks
        if (saved_at and item.get("lineup_saved_at") != saved_at) or marks:
            write = {"id": item["id"], "account_id": item["account_id"], "set": {}}
            if saved_at and item.get("lineup_saved_at") != saved_at:
                write["set"]["lineup_saved_at"] = saved_at
            if marks:
                write["remove"] = marks
            event_writes.append(write)

    creates, updates, deletes = [], [], []
    stored_ids = set()
    for stored in sorted(rows, key=lambda r: str(r.get("id"))):
        rid = stored.get("id")
        stored_ids.add(rid)
        owner = events_by_id.get(stored.get("event_id"))
        account_id = stored.get("account_id", "")
        if owner is None:
            notes["orphan_row"].append(rid)
            deletes.append({"id": rid, "account_id": account_id, "reason": "orphan_row"})
        elif not owner.get("account_id"):
            continue  # its event is skipped (listed): its rows are left alone
        elif stored.get("source") == LINEUP_SOURCE or str(rid).startswith(f"{LINEUP_SOURCE}#"):
            deletes.append({"id": rid, "account_id": account_id, "reason": "lineup_row"})
            # The fold deletes it: data only this row holds (it drifted from its lineup map entry) would be lost.
            expected = mirrored_lineup(owner, roster_by_id).get(rid)
            if expected is None:
                notes["lineup_row_drift"].append(f"{rid} fields=['no_lineup_entry']")
            else:
                actual = _core(to_plain(stored))
                drift = [f for f, v in _core(expected).items() if f != "account_id" and actual[f] != v]
                # Attributes the old mirror never wrote are held only by this row: listed by name.
                drift += [f"extra:{f}" for f in sorted(set(stored) - set(LINEUP_FIELDS) - _LINEUP_BOOKKEEPING)]
                if drift:
                    notes["lineup_row_drift"].append(f"{rid} fields={drift}")
        elif rid not in targets:
            notes["stale_row"].append(rid)
            deletes.append({"id": rid, "account_id": account_id, "reason": "stale_row"})
        else:
            if rid in attendance_of:
                expected, actual = booker_core(attendance_of[rid]), participation_core(stored)
                drift = [f for f in expected if expected[f] != actual[f]]
                if drift:
                    notes["booker_row_drift"].append(f"{rid} fields={drift}")
            if account_id != owner["account_id"]:
                notes["account_mismatch"].append(rid)
            sets, removes = _diff(targets[rid], stored)
            if sets or removes:
                updates.append({"id": rid, "account_id": targets[rid]["account_id"],
                                "set": {**sets, "updated_at": now}, "remove": removes})
    for rid in sorted(targets):
        if rid not in stored_ids:
            creates.append({**targets[rid], "created_at": now, "updated_at": now})

    used = {c["key"] for c in conflicts}
    notes["unused_decision"] = sorted(k for k in decisions if k not in used)
    notes = {kind: sorted(ids) for kind, ids in notes.items()}
    conflicts.sort(key=lambda c: (c["key"], STAT_FIELDS.index(c["field"])))
    counts.update({
        "events": len(events_by_id), "target_rows": len(targets), "creates": len(creates), "updates": len(updates),
        "deletes": len(deletes), "event_writes": len(event_writes),
        "conflict_pairs": len(used), "conflict_fields": len(conflicts),
        "review_fields": sum(1 for c in conflicts if c["review"]),
    })
    for reason in ("lineup_row", "orphan_row", "stale_row"):
        counts[f"deletes_{reason}"] = sum(1 for d in deletes if d["reason"] == reason)
    return FoldPlan(targets=targets, creates=creates, updates=updates, deletes=deletes, event_writes=event_writes,
                    conflicts=conflicts, notes=notes, counts=counts, decisions=decisions,
                    missing_decisions=sorted(used - decisions.keys()))


def canonical(plan: FoldPlan) -> dict[str, Any]:
    """What the digest covers: the target rows, the deletes, the event writes and the decisions."""
    return {
        "targets": [plan.targets[rid] for rid in sorted(plan.targets)],
        "deletes": sorted(d["id"] for d in plan.deletes),
        "event_writes": sorted((w["id"], w["set"].get("lineup_saved_at"), *([w["remove"]] if w.get("remove") else []))
                               for w in plan.event_writes),
        "decisions": plan.decisions,
    }


def digest(plan: FoldPlan) -> str:
    """sha256 of the canonical JSON of the plan (stable under key order and the time of the run)."""
    text = json.dumps(to_plain(canonical(plan)), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
