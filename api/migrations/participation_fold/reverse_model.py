"""The rollback of the fold (plan participation-fold-in, P1.7 `reverse_fold.py`). Pure functions only.

Two parts:
  1. The event maps (`participants`, `bookers`, `lineup` on the ClubEvent item) are what the OLD code reads. They
     stayed frozen since the fold, so a person whose row still equals the fold of the maps (the fold target) is
     untouched: the maps keep that person exactly as stored. In the default mode the people the app changed after
     the unfreeze are written back into the maps from their rows: a row that differs from its target, a row the
     maps do not hold (a new sign-up, a new call-up), and a target whose row is gone (a withdrawal deleted it).
     The maps and a mark (`participation_reversed_since` = --since) go in ONE event write, before any row: on a
     rerun an event with the mark is final and only its rows are finished from the maps (`maps_final`), so a
     half-done run never reads its own old-layout rows as app changes. A differing row whose `updated_at` is
     before --since is written back too (nothing else writes between the
     fold and the unfreeze, so it is an app write) and listed as `changed_before_since` for the operator. `lineup.saved_at` follows `lineup_saved_at` (the lineup map of an event that
     left its competition, no `competition_id` any more, is removed). An event already in the old layout (a rerun)
     is left as it is. With `rows_only` (a rollback while still frozen,
     when the users could not write) the maps are never changed (the event gets the mark only), and a row that is
     neither its fold target nor its old-layout row, or a target whose row is gone, is listed as
     `app_written_rows` (an app write or delete this mode would undo; a create a crashed fold never wrote looks the
     same). An event with a mark of another --since is listed as `foreign_mark`; on a marked event a row stamped
     after the mark's run is listed as `app_written_after_partial`.
  2. The old row layout is rebuilt from the (final) maps with the frozen legacy rules: one attendance row
     `{event_id}#{user_id}` per dict entry of `bookers` (`legacy_rows.from_booker`), one `lineup#<club_match_id>#
     <roster entry>` row per lineup entry (`legacy_rows.plan_lineup_rows`); every other row of the event (sign-up
     only, call-up only, guest rows) is deleted, since the old readers would miscount it. `lineup_saved_at` is
     removed from the event. Rows whose event is gone are left alone and listed.
Stored rows that already equal the old layout (ignoring created_at/updated_at) are not written, so a rerun writes 0.
"""
import copy
from dataclasses import dataclass, field
from typing import Any, Iterable

from migrations.participation_fold import fold_model
from migrations.participation_fold.common import to_plain
from migrations.participation_fold.legacy_rows import STAT_FIELDS, from_booker, plan_lineup_rows

_STAMPS = ("created_at", "updated_at")
# Set on the event, in the same write as its maps, by a default-mode reverse: the event's maps are final for that
# rollback (--since), so a rerun only finishes its rows from them (never reads its old-layout rows as app changes).
REVERSED_MARK = fold_model.ROLLBACK_MARKS[0]  # "participation_reversed_since"
# The time of the run that set the mark: a row stamped after it was written by someone else (P1 serving while the
# rollback was half done), never by the rollback.
REVERSED_AT = fold_model.ROLLBACK_MARKS[1]  # "participation_reversed_at"
# (old attendance entry key, row field)
_ENTRY_FIELDS = (("approved", "attended"), ("late", "late"), ("yellowCard", "yellow_card"), ("redCard", "red_card"),
                 ("mvp", "mvp"), ("goals", "goals"), ("assists", "assists"))
_STATUS_OF = {"starter": "titular", "sub": "suplente"}


@dataclass
class ReversePlan:
    event_writes: list[dict[str, Any]]   # {"id", "set": {map: value}, "remove": [attrs]}
    row_puts: list[dict[str, Any]]       # old-layout items to put (created_at kept from the stored row)
    row_deletes: list[str]               # ids
    notes: dict[str, list[str]] = field(default_factory=dict)
    changed_people: list[str] = field(default_factory=list)  # row ids rewritten into the maps
    rows_by_event: dict[str, list[str]] = field(default_factory=dict)  # event id -> ids of its row puts/deletes


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def _since(row: dict[str, Any], cut: str, to_utc) -> bool:
    stamp = to_utc(row.get("updated_at")) if row.get("updated_at") else None
    return stamp is not None and stamp >= cut


def _attendance_entry(existing: Any, row: dict[str, Any]) -> dict[str, Any]:
    """The old attendance entry of a row; the extra keys of an existing entry (id, avatarUrl, guests) are kept."""
    entry = dict(existing) if isinstance(existing, dict) else {
        "id": row["user_id"], "name": "", "avatarUrl": None, "guests": 1}
    for key, name in _ENTRY_FIELDS:
        entry[key] = _int(row.get(name)) if name in ("goals", "assists") else bool(row.get(name))
    if row.get("name"):
        entry["name"] = row["name"]
    return entry


def _lineup_entry(existing: dict[str, Any] | None, row: dict[str, Any]) -> dict[str, Any]:
    entry = dict(existing or {})
    entry.update({"roster_entry_id": row["roster_entry_id"], "called_up": bool(row.get("called_up")),
                  "status": _STATUS_OF.get(row.get("lineup_status") or "", ""), "minutes": _int(row.get("minutes"))})
    for stat in STAT_FIELDS:
        entry[stat] = _int(row.get(stat)) if stat in ("goals", "assists") else bool(row.get(stat))
    return entry


def _rewrite_person(maps: dict[str, Any], person: str, row: dict[str, Any] | None, target: dict[str, Any] | None,
                    keep_lineup: bool, notes: dict[str, list[str]], rid: str) -> None:
    """Write one person's facts back into the maps (row None = the person is gone)."""
    participants, bookers, lineup = maps["participants"], maps["bookers"], maps.get("lineup")
    guest = (row or target or {}).get("guest") is True
    if not guest:
        if row and row.get("rsvp") == "yes":
            participants[person] = row.get("name") or participants.get(person) or ""
        else:
            participants.pop(person, None)
        if row and "attended" in row:
            bookers[person] = _attendance_entry(bookers.get(person), row)
        else:
            bookers.pop(person, None)
    old_entry_id = (target or {}).get("roster_entry_id")
    new_entry_id = (row or {}).get("roster_entry_id")
    if lineup is None:
        if new_entry_id:
            notes["call_up_not_restored"].append(rid)  # no saved call-up: the old wire never showed it
        return
    entries = lineup["entries"]
    position = next((i for i, e in enumerate(entries) if isinstance(e, dict)
                     and e.get("roster_entry_id") in {old_entry_id, new_entry_id} - {None}), None)
    existing = entries[position] if position is not None else None
    if position is not None:
        entries.pop(position)
    if new_entry_id and keep_lineup:
        entry = _lineup_entry(existing if (existing or {}).get("roster_entry_id") == new_entry_id else None, row)
        entries.insert(position if position is not None else len(entries), entry)


def _old_rows(event: dict[str, Any], maps: dict[str, Any], roster_by_id: dict[str, dict], now: str
              ) -> list[dict[str, Any]]:
    rows = [from_booker(event, uid, entry, now) for uid, entry in sorted(maps["bookers"].items())
            if isinstance(entry, dict)]
    if maps.get("lineup") and event.get("club_match_id"):
        match = {"id": event["club_match_id"], "account_id": event["account_id"], "lineup": maps["lineup"]}
        if event.get("competition_id"):
            match["tournament_id"] = event["competition_id"]
        rows += plan_lineup_rows(match, roster_by_id, event["id"], now)
    return rows


def _instant(value: Any):
    from datetime import datetime, timezone
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _has_set(value: Any) -> bool:
    if isinstance(value, (set, frozenset)):
        return True
    if isinstance(value, dict):
        return any(_has_set(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_set(v) for v in value)
    return False


def _same(desired: dict[str, Any], stored: dict[str, Any]) -> bool:
    strip = lambda item: {k: v for k, v in to_plain(item).items() if k not in _STAMPS}  # noqa: E731
    return strip(desired) == strip(stored)


def _reversed(event: dict[str, Any], maps: dict[str, Any], stored_rows: dict[str, dict],
              roster_by_id: dict[str, dict], now: str) -> bool:
    """Whether the event is already in the old layout (a rerun): no `lineup_saved_at` and its rows are exactly the
    old rows of its maps. Its rows are then the old mirror, not people the app changed."""
    if "lineup_saved_at" in event:
        return False
    desired = {item["id"]: item for item in _old_rows(event, maps, roster_by_id, now)}
    return desired.keys() == stored_rows.keys() and all(_same(desired[k], stored_rows[k]) for k in desired)


def build(events: Iterable[dict[str, Any]], roster_by_id: dict[str, dict[str, Any]], rows: Iterable[dict[str, Any]],
          decisions: dict[str, Any] | None, cut: str, now: str, *, rows_only: bool = False,
          to_utc=lambda v: v) -> ReversePlan:
    """The rollback plan for the whole tables. `cut` is --since as a UTC ISO string; `to_utc` normalizes a stamp."""
    events = [e for e in events if e.get("account_id")]
    rows = list(rows)
    fold = fold_model.build(copy.deepcopy(events), roster_by_id, rows, decisions, now)
    by_event: dict[str, list[dict]] = {}
    for row in rows:
        by_event.setdefault(row.get("event_id"), []).append(row)
    notes: dict[str, list[str]] = {"call_up_not_restored": [], "lineup_without_match_id": [], "orphan_row": [],
                                   "changed_before_since": [], "app_written_rows": [], "maps_final": [],
                                   "foreign_mark": [], "app_written_after_partial": []}
    event_ids = {e["id"] for e in events}
    notes["orphan_row"] = sorted(str(r.get("id")) for r in rows if r.get("event_id") not in event_ids)
    event_writes, puts, deletes, changed = [], [], [], []
    rows_of: dict[str, list[str]] = {}
    for event in sorted(events, key=lambda e: e["id"]):
        stored_maps = {"participants": event.get("participants") if isinstance(event.get("participants"), dict)
                       else {},
                       "bookers": event.get("bookers") if isinstance(event.get("bookers"), dict) else {}}
        if isinstance(event.get("lineup"), dict):
            stored_maps["lineup"] = event["lineup"]
        if _has_set(stored_maps):  # to_plain would turn a DynamoDB set into a list, which the old code never wrote
            raise ValueError(f"a DynamoDB set in the maps of event {event['id']}: fix it by hand before reversing")
        maps = to_plain(copy.deepcopy(stored_maps))
        if "lineup" in maps and not isinstance(maps["lineup"].get("entries"), list):
            maps["lineup"]["entries"] = []
        event_rows = {r["id"]: r for r in by_event.get(event["id"], []) if not str(r["id"]).startswith("lineup#")}
        targets = {rid: t for rid, t in fold.targets.items() if t["event_id"] == event["id"]}
        stored_rows = {r["id"]: r for r in by_event.get(event["id"], [])}
        if event.get(REVERSED_MARK) and event[REVERSED_MARK] != cut:
            notes["foreign_mark"].append(f"{event['id']} mark={event[REVERSED_MARK]}")  # reverse_fold refuses
        final = event.get(REVERSED_MARK) == cut
        if final:
            notes["maps_final"].append(event["id"])
            marked_at = _instant(event.get(REVERSED_AT))
            desired_final = {item["id"]: item for item in _old_rows(event, maps, roster_by_id, now)}
            for rid, row in sorted(stored_rows.items()):
                if rid in desired_final and _same(desired_final[rid], row):
                    continue  # already its old-layout row (written by a run of this rollback, whatever its stamp)
                stamp = _instant(row.get("updated_at")) if row.get("updated_at") else None
                if marked_at is None or (stamp is not None and stamp > marked_at):
                    notes["app_written_after_partial"].append(rid)
            # An attendance row of the final maps that is gone: the API deleted it between the runs (a withdrawal).
            # Sign-up-only and guest rows cannot be checked: the first run deletes them itself.
            notes["app_written_after_partial"] += [f"{rid} (gone)" for rid in sorted(desired_final)
                                                   if not rid.startswith("lineup#") and rid not in stored_rows]
        if rows_only and not final:
            # The maps are not changed: a row that is neither its fold target nor its old-layout row is an app
            # write this mode would overwrite (listed; reverse_fold refuses unless told to discard them).
            desired_now = {item["id"]: item for item in _old_rows(event, maps, roster_by_id, now)}
            for rid, row in sorted(event_rows.items()):
                target = targets.get(rid)
                if target is not None and not any(fold_model._diff(target, row)):
                    continue
                if rid in desired_now and _same(desired_now[rid], row):
                    continue
                notes["app_written_rows"].append(rid)
            # A fold target whose row is gone: an app withdrawal (or a create a crashed fold never wrote).
            notes["app_written_rows"] += [f"{rid} (gone)" for rid in sorted(targets) if rid not in event_rows]
        elif not final and not _reversed(event, maps, stored_rows, roster_by_id, now):
            saved_at = event.get("lineup_saved_at")
            if saved_at:
                maps.setdefault("lineup", {"entries": []})["saved_at"] = saved_at
            elif "lineup" in maps and not event.get("competition_id"):
                maps.pop("lineup")  # the event left its competition after the unfreeze
            for rid in sorted(set(event_rows) | set(targets)):
                row, target = event_rows.get(rid), targets.get(rid)
                if row is not None and target is not None:
                    sets, removes = fold_model._diff(target, row)
                    if not (sets or removes):
                        continue
                    if not _since(row, cut, to_utc):
                        # Nothing writes between the fold and the unfreeze and the reconcile proved the rows equal
                        # their targets, so a difference is an app write: written back, and listed (a stop rule).
                        notes["changed_before_since"].append(rid)
                person = (row or target)["user_id"]
                _rewrite_person(maps, person, row, target, True, notes, rid)
                changed.append(rid)
        mark = not final
        if maps != to_plain(stored_maps) or "lineup_saved_at" in event or mark:
            write = {"id": event["id"], "account_id": event["account_id"], "set": {}, "remove": []}
            if mark:
                write["set"].update({REVERSED_MARK: cut, REVERSED_AT: now})
            for name in ("participants", "bookers", "lineup"):
                if name in maps and maps[name] != to_plain(stored_maps.get(name)):
                    write["set"][name] = maps[name]
                elif name not in maps and name in event:
                    write["remove"].append(name)
            if "lineup_saved_at" in event:
                write["remove"].append("lineup_saved_at")
            event_writes.append(write)
        if maps.get("lineup", {}).get("entries") and not event.get("club_match_id"):
            notes["lineup_without_match_id"].append(event["id"])
        desired = {item["id"]: item for item in _old_rows(event, maps, roster_by_id, now)}
        for rid, item in sorted(desired.items()):
            stored = stored_rows.get(rid)
            if stored is not None and _same(item, stored):
                continue
            if stored is not None and stored.get("created_at"):
                item = {**item, "created_at": stored["created_at"]}
            puts.append(item)
            rows_of.setdefault(event["id"], []).append(item["id"])
        gone = sorted(rid for rid in stored_rows if rid not in desired)
        deletes += gone
        rows_of.setdefault(event["id"], []).extend(gone)
    return ReversePlan(event_writes=event_writes, row_puts=puts, row_deletes=deletes,
                       notes={k: sorted(v) for k, v in notes.items()}, changed_people=sorted(changed),
                       rows_by_event=rows_of)
