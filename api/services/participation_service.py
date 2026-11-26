"""Every per-person read and write of a club event, on the Participation rows (plan participation-fold-in P1.3).

The rules are core/participation.py's; this service reads what they need, writes what they decide and keeps the
writes safe: every write first checks EventWrites (the freeze), a sign-up or a patch reads its row strongly
consistent and writes it only if it is still that version (optimistic, up to 3 attempts, then
ParticipationConflict -> 409), and a call-up save is ONE transaction with the event's `lineup_saved_at`.

Events are given in stored form (already resolved and tenant-checked by the caller); every repo call carries the
event's account. Logs name ids only, never people.
"""
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from core.participation import (
    ParticipationError, attendance_by_event, call_up_clear_changes, lineup_changes, participation_id, patch_change,
    person_id, rename_guest_changes, rsvp_change, strip_entry_changes,
)
from repositories.ddb_transactions import TransactionConflict

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3          # a sign-up or a patch: the read and the write of one row
CASCADE_ATTEMPTS = 2      # a call-up save or a cascade: the first try, then once more with a fresh read
EVENT_READ_LIMIT = 25     # a reader over more events reads the account's rows once instead of one query per event


class ParticipationConflict(Exception):
    """The row kept changing while writing (HTTP 409): the caller retries."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ParticipationService:
    def __init__(self, repo, *, roster, writes, clock: Callable[[], str] = _utc_now) -> None:
        self.repo = repo        # ParticipationRepo
        self.roster = roster    # ClubRosterRepo: get, list_by_tournament, list_by_user
        self.writes = writes    # EventWrites
        self._clock = clock

    # ── reads ──

    def for_event(self, event: dict[str, Any], account_id: str) -> list[dict[str, Any]]:
        return self.repo.list_by_event(event["id"], account_id)

    def for_events(self, events: Iterable[dict[str, Any]], account_id: str) -> dict[str, list[dict[str, Any]]]:
        return self.repo.rows_for_events([e["id"] for e in events], account_id)

    def attendance_by_event(self, events: Iterable[dict[str, Any]],
                            account_id: str) -> dict[str, dict[str, dict[str, Any]]]:
        """The attendance records of these events (the only rows the readers count), `{event_id: {user_id: row}}`.
        Up to EVENT_READ_LIMIT events: their rows by event; more (a whole history): one read of the account's rows,
        as the readers did before."""
        ids = list(dict.fromkeys(e["id"] for e in events))
        if not ids:
            return {}
        if len(ids) <= EVENT_READ_LIMIT:
            rows = [r for event_rows in self.repo.rows_for_events(ids, account_id).values() for r in event_rows]
        else:
            rows = self.repo.list_by_account(account_id)
        return attendance_by_event(rows, ids)

    def rows_after(self,event: dict[str, Any], account_id: str, written: Iterable[str]) -> list[dict[str, Any]]:
        """The event's rows right after a write: the index read, with the written rows read fresh (the index is
        eventually consistent)."""
        rows = {r["id"]: r for r in self.for_event(event, account_id)}
        for pid in written:
            fresh = self.repo.get_consistent(pid, account_id)
            if fresh is None:
                rows.pop(pid, None)
            else:
                rows[pid] = fresh
        return [rows[pid] for pid in sorted(rows)]

    def _roster_entry_of(self, event: dict[str, Any], user_id: str, account_id: str) -> dict[str, Any] | None:
        """The user's roster entry in the event's competition (D4), only for a competition match."""
        competition_id = event.get("competition_id")
        if event.get("type") != "match" or not competition_id:
            return None
        entries = [e for e in self.roster.list_by_user(user_id, account_id)
                   if e.get("tournament_id") == competition_id and e.get("account_id") == account_id]
        return sorted(entries, key=lambda e: e["id"])[0] if entries else None

    # ── writes ──

    def _write_row(self, event: dict[str, Any], account_id: str, pid: str,
                   decide: Callable[[dict[str, Any] | None], Any], attempts: int = MAX_ATTEMPTS) -> dict[str, Any] | None:
        """Read the row strongly consistent, let `decide` return the op (None = nothing to do) and write it only if
        the row is still the version read. Returns the row as stored after."""
        for _ in range(attempts):
            row = self.repo.get_consistent(pid, account_id)
            op = decide(row)
            if op is None:
                return row
            if self.repo.apply(pid, account_id, op, seen=row):
                return None if op.delete else self.repo.get_consistent(pid, account_id)
        logger.warning("participation write conflict: event %s, %s attempts", event["id"], attempts)
        raise ParticipationConflict("La asistencia cambió mientras se guardaba, intenta de nuevo.")

    def rsvp(self, event: dict[str, Any], user: dict[str, Any], value: bool) -> list[dict[str, Any]]:
        """A sign-up answer (D2; the D4 call-up rule for a rostered user of a competition match). Returns the
        event's rows after it."""
        self.writes.check()
        account_id = event["account_id"]
        user_id = (user or {}).get("sub")
        if not user_id or not (user or {}).get("name"):
            raise ParticipationError("User ID and User Name must be provided.")
        pid = participation_id(event["id"], user_id)
        roster_entry = self._roster_entry_of(event, user_id, account_id) if value is True else None
        now = self._clock()

        def decide(row):
            op = rsvp_change(row, event, user, value, now, roster_entry=roster_entry)
            if op is not None and value is False and not op.delete and "attended" not in op.remove:
                logger.info("participate: a user withdrew from event %s and keeps his record (recorded data)",
                            event["id"])
            return op

        self._write_row(event, account_id, pid, decide)
        return self.rows_after(event, account_id, [pid])

    def patch(self, event: dict[str, Any], person: str, body: dict[str, Any], *,
              require_called_up: bool = False) -> dict[str, Any]:
        """Set some attendance/stat fields of one person's row (core.participation.patch_change rules). Returns the
        row after it. `require_called_up`: the old lineup stat patch (the person must be called up; a called-up user
        needs no attendance record, the stat is stored on his row)."""
        self.writes.check()
        account_id = event["account_id"]
        pid = participation_id(event["id"], person)
        roster_entry = None
        if not person.startswith("guest#") and "attended" in (body or {}):
            roster_entry = self._roster_entry_of(event, person, account_id)
        now = self._clock()

        def decide(row):
            return patch_change(row, body, roster_entry, now=now, call_up_stat=require_called_up)

        return self._write_row(event, account_id, pid, decide)

    def save_lineup(self, event: dict[str, Any], entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Save the call-up of a competition match (D4) in ONE transaction with the event's `lineup_saved_at` (a
        match is "registrada" from then on). Stats are untouched. Returns the event's rows after it."""
        self.writes.check()
        account_id = event["account_id"]
        competition_id = event.get("competition_id")
        if not competition_id:
            raise ParticipationError("This event is not a match of a competition")
        roster_by_id = {r["id"]: r for r in self.roster.list_by_tournament(competition_id, account_id)
                        if r.get("account_id") == account_id}
        now = self._clock()
        sent = [participation_id(event["id"], person_id(roster_by_id[e["roster_entry_id"]].get("user_id"),
                                                        e["roster_entry_id"]))
                for e in entries if e.get("roster_entry_id") in roster_by_id]
        for attempt in range(CASCADE_ATTEMPTS):
            # Decide from strongly consistent reads of every row involved (the index only says which rows exist)
            # and condition every action on the version read: a row that changed meanwhile is never lost.
            rows = self._fresh_rows(event, account_id, sent)
            ops = lineup_changes(event, rows.values(), entries, roster_by_id, now)
            if len(ops) + 1 > 100:
                raise ParticipationError("This lineup changes too many players at once")
            try:
                self.repo.transact([(pid, account_id, op, rows.get(pid)) for pid, op in ops],
                                   {"id": event["id"], "account_id": account_id,
                                    "set": {"lineup_saved_at": now, "updated_at": now, "app_written_at": now}})
                return self.rows_after(event, account_id, [pid for pid, _ in ops])
            except TransactionConflict as exc:
                if attempt + 1 == CASCADE_ATTEMPTS:
                    logger.warning("lineup save conflict: event %s", event["id"])
                    raise ParticipationConflict(
                        "La convocatoria cambió mientras se guardaba, intenta de nuevo.") from exc
        raise AssertionError("unreachable")

    def _fresh_rows(self, event: dict[str, Any], account_id: str, extra: Iterable[str] = ()) -> dict[str, Any]:
        """`{row id: row}` of the event's rows (the index read plus `extra` ids), each read strongly consistent."""
        pids = [r["id"] for r in self.for_event(event, account_id)] + list(extra)
        return self.repo.get_many_consistent(pids, account_id)

    def _cascade(self, event: dict[str, Any], change: Callable[[list[dict[str, Any]]], list]) -> bool:
        """Apply `change` (rows -> [(row id, op)]) to the event's rows, one conditional write per row: each row is
        re-read strongly consistent, decided and written only while it is still that version (once more on a lost
        race, then ParticipationConflict). True when a row was written."""
        account_id = event["account_id"]
        decided: list[Any] = []

        def decide(row):
            ops = change([row]) if row is not None else []
            decided.append(ops[0][1] if ops else None)
            return decided[-1]

        for pid in [pid for pid, _ in change(self.for_event(event, account_id))]:
            self._write_row(event, account_id, pid, decide, attempts=CASCADE_ATTEMPTS)
        return any(op is not None for op in decided)

    def strip_roster_entry(self, events: Iterable[dict[str, Any]], roster_entry_id: str) -> list[str]:
        """A roster entry leaves its competition: its call-ups go from these events (its guest rows are deleted).
        Returns the ids of the events changed."""
        self.writes.check()
        now = self._clock()
        return [event["id"] for event in events
                if self._cascade(event, lambda rows: strip_entry_changes(rows, roster_entry_id, now))]

    def rename_guest(self, events: Iterable[dict[str, Any]], roster_entry_id: str, name: str) -> list[str]:
        """A guest was renamed in the roster: the name on its rows follows. Returns the ids of the events changed."""
        self.writes.check()
        now = self._clock()
        return [event["id"] for event in events
                if self._cascade(event, lambda rows: rename_guest_changes(rows, roster_entry_id, name, now))]

    def clear_call_ups(self, event: dict[str, Any]) -> None:
        """A match left its competition: every call-up of the event goes (guest rows are deleted)."""
        self.writes.check()
        now = self._clock()
        self._cascade(event, lambda rows: call_up_clear_changes(rows, now))

    def delete_event_rows(self, event: dict[str, Any]) -> int:
        """Every row of a deleted event (call after deleting the event: an orphan row is invisible to readers)."""
        self.writes.check()
        return self.repo.delete_all_of_event(event["id"], event["account_id"])
