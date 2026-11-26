"""ParticipationService over a fake repo (plan participation-fold-in P1.3): the freeze on every write, the optimistic
retry (3 attempts, then ParticipationConflict), the D4 roster lookup, the call-up transaction, the roster cascades,
no names in the logs. The row rules themselves are tests/test_participation_core.py's."""
import logging

import pytest

from core.participation import Op, ParticipationError
from repositories.ddb_transactions import TransactionConflict
from services.event_writes import EventWrites, WritesFrozen
from services.participation_service import MAX_ATTEMPTS, ParticipationConflict, ParticipationService

NOW = "2026-11-25T10:00:00+00:00"
ANA = {"sub": "u1", "name": "Ana Secreta"}
EVENT = {"id": "e1", "account_id": "acc1", "workspace_id": "ws1", "type": "match", "competition_id": "ct1",
         "has_details": True}
TRAINING = {"id": "t1", "account_id": "acc1", "workspace_id": "ws1", "type": "training", "has_details": True}


class FakeRepo:
    """In-memory rows with the repo's write semantics (seen = the row as read)."""

    def __init__(self, rows=()):
        self.rows = {r["id"]: dict(r) for r in rows}
        self.applied, self.transactions, self.fail_applies, self.fail_transact = [], [], 0, False
        self.concurrent = None  # a write by someone else, made once between the service's read and its write

    def _race(self):
        if self.concurrent is not None:
            change, self.concurrent = self.concurrent, None
            change(self.rows)

    def _still(self, pid, account_id, seen):
        return seen == "unchecked" or (self.get_consistent(pid, account_id) or None) == (seen or None)

    def get_many_consistent(self, pids, account_id):
        return {pid: row for pid in pids if (row := self.get_consistent(pid, account_id))}

    def get_consistent(self, pid, account_id):
        row = self.rows.get(pid)
        return dict(row) if row and row["account_id"] == account_id else None

    def list_by_event(self, event_id, account_id):
        return [dict(r) for r in self.rows.values() if r["event_id"] == event_id and r["account_id"] == account_id]

    def rows_for_events(self, event_ids, account_id):
        return {e: self.list_by_event(e, account_id) for e in event_ids}

    def _write(self, pid, op):
        if op.delete:
            self.rows.pop(pid, None)
            return
        row = self.rows.setdefault(pid, {"id": pid, "created_at": op.set["updated_at"]})
        row.update(op.set)
        for name in op.remove:
            row.pop(name, None)

    def apply(self, pid, account_id, op, *, seen="unchecked"):
        self.applied.append((pid, op))
        self._race()
        if self.fail_applies:
            self.fail_applies -= 1
            return False
        if not self._still(pid, account_id, seen):
            return False
        self._write(pid, op)
        return True

    def transact(self, ops, event_update=None):
        self.transactions.append((ops, event_update))
        self._race()
        if self.fail_transact or not all(self._still(pid, account, rest[0] if rest else "unchecked")
                                         for pid, account, _, *rest in ops):
            raise TransactionConflict(["ConditionalCheckFailed"])
        for pid, _, op, *_ in ops:
            self._write(pid, op)

    def delete_all_of_event(self, event_id, account_id):
        gone = [pid for pid, r in self.rows.items() if r["event_id"] == event_id and r["account_id"] == account_id]
        for pid in gone:
            del self.rows[pid]
        return len(gone)


class FakeRoster:
    def __init__(self, entries=()):
        self.entries = list(entries)
        self.user_lookups = 0

    def list_by_user(self, user_id, account_id):
        self.user_lookups += 1
        return [e for e in self.entries if e.get("user_id") == user_id and e["account_id"] == account_id]

    def list_by_tournament(self, tournament_id, account_id):
        return [e for e in self.entries if e["tournament_id"] == tournament_id and e["account_id"] == account_id]


ROSTER = [{"id": "r1", "account_id": "acc1", "tournament_id": "ct1", "user_id": "u1"},
          {"id": "r2", "account_id": "acc1", "tournament_id": "ct1", "guest_name": "Invitado"},
          {"id": "r9", "account_id": "acc1", "tournament_id": "ct9", "user_id": "u1"}]


def service(rows=(), roster=ROSTER):
    repo = FakeRepo(rows)
    return ParticipationService(repo, roster=FakeRoster(roster), writes=EventWrites(), clock=lambda: NOW), repo


@pytest.fixture(autouse=True)
def unfrozen(monkeypatch):
    monkeypatch.delenv("EVENT_WRITES", raising=False)


# ── sign-up ──

def test_a_sign_up_writes_the_row_optimistically_and_answers_the_rows_after(caplog):
    svc, repo = service()
    with caplog.at_level(logging.INFO):
        rows = svc.rsvp(EVENT, ANA, True)
    assert [r["id"] for r in rows] == ["e1#u1"] and rows[0]["rsvp"] == "yes" and rows[0]["attended"] is True
    assert rows[0]["called_up"] is True and rows[0]["roster_entry_id"] == "r1"  # D4: r1 of ct1, not r9 of ct9
    rows = svc.rsvp(EVENT, ANA, False)  # D2: the call-up stays (coach-managed), the attendance record goes
    assert rows[0]["rsvp"] == "no" and "attended" not in rows[0] and rows[0]["called_up"] is True
    svc2, repo2 = service()
    svc2.rsvp(TRAINING, ANA, True)
    assert svc2.rsvp(TRAINING, ANA, False) == [] and repo2.rows == {}
    assert "Ana" not in caplog.text


def test_the_roster_is_only_looked_up_for_a_competition_match():
    svc, repo = service()
    svc.rsvp(TRAINING, ANA, True)
    assert svc.roster.user_lookups == 0 and "called_up" not in repo.rows["t1#u1"]


def test_a_lost_race_is_retried_with_a_fresh_read_then_a_conflict():
    svc, repo = service()
    repo.fail_applies = MAX_ATTEMPTS - 1
    svc.rsvp(EVENT, ANA, True)
    assert len(repo.applied) == MAX_ATTEMPTS and repo.rows["e1#u1"]["rsvp"] == "yes"
    repo.fail_applies = MAX_ATTEMPTS
    with pytest.raises(ParticipationConflict):
        svc.rsvp({**EVENT, "id": "e2"}, ANA, True)
    assert "e2#u1" not in repo.rows


def test_a_withdrawal_with_recorded_data_keeps_the_row_and_logs_ids_only(caplog):
    svc, repo = service([{"id": "e1#u1", "account_id": "acc1", "event_id": "e1", "user_id": "u1", "name": "Ana",
                          "rsvp": "yes", "attended": True, "goals": 2, "updated_at": "t0"}])
    with caplog.at_level(logging.INFO):
        svc.rsvp(EVENT, ANA, False)
    assert repo.rows["e1#u1"]["rsvp"] == "no" and repo.rows["e1#u1"]["goals"] == 2
    assert "e1" in caplog.text and "Ana" not in caplog.text


def test_a_user_without_id_or_name_is_refused_before_any_read():
    svc, repo = service()
    with pytest.raises(ParticipationError):
        svc.rsvp(EVENT, {"sub": "u1"}, True)
    assert repo.applied == []


# ── patch ──

def stored_user(**over):
    return {"id": "e1#u1", "account_id": "acc1", "event_id": "e1", "user_id": "u1", "rsvp": "yes",
            "attended": True, "updated_at": "t0", **over}


def test_a_patch_answers_the_row_after_and_applies_d4_only_when_attendance_changes():
    svc, repo = service([stored_user()])
    assert svc.patch(EVENT, "u1", {"goals": 3})["goals"] == 3 and svc.roster.user_lookups == 0
    row = svc.patch(EVENT, "u1", {"attended": False})
    assert row["called_up"] is False and row["roster_entry_id"] == "r1" and row["minutes"] == 0


def test_the_old_lineup_stat_patch_needs_a_call_up():
    svc, _ = service([stored_user()])
    with pytest.raises(ParticipationError, match="not called up"):
        svc.patch(EVENT, "u1", {"goals": 1}, require_called_up=True)
    svc, _ = service([stored_user(called_up=True)])
    assert svc.patch(EVENT, "u1", {"goals": 1}, require_called_up=True)["goals"] == 1


def test_another_accounts_row_is_not_found():
    svc, _ = service([stored_user(account_id="acc2")])
    with pytest.raises(ParticipationError):
        svc.patch(EVENT, "u1", {"goals": 1})


# ── call-up ──

def test_a_call_up_save_is_one_transaction_with_the_saved_mark():
    svc, repo = service([stored_user(roster_entry_id="r1", called_up=True)])
    rows = svc.save_lineup(EVENT, [{"roster_entry_id": "r2", "called_up": True, "lineup_status": "sub"}])
    (ops, event_update), = repo.transactions
    assert sorted(pid for pid, _, _, _ in ops) == ["e1#guest#r2", "e1#u1"]
    assert all(account == "acc1" for _, account, _, _ in ops)
    seen = {pid: seen for pid, _, _, seen in ops}
    assert seen["e1#guest#r2"] is None and seen["e1#u1"]["updated_at"] == "t0"  # every action is conditioned
    assert event_update == {"id": "e1", "account_id": "acc1",
                            "set": {"lineup_saved_at": NOW, "updated_at": NOW, "app_written_at": NOW}}
    assert {r["id"]: r.get("called_up") for r in rows} == {"e1#guest#r2": True, "e1#u1": None}


def test_a_call_up_save_needs_a_competition_match_and_a_lost_transaction_is_a_conflict():
    svc, repo = service()
    with pytest.raises(ParticipationError):
        svc.save_lineup(TRAINING, [])
    repo.fail_transact = True
    with pytest.raises(ParticipationConflict):
        svc.save_lineup(EVENT, [{"roster_entry_id": "r1", "called_up": True}])
    assert repo.rows == {}


def test_a_call_up_of_an_entry_of_another_competition_is_refused():
    svc, repo = service()
    with pytest.raises(ParticipationError):
        svc.save_lineup(EVENT, [{"roster_entry_id": "r9", "called_up": True}])
    assert repo.transactions == []


# ── cascades ──

def guest_row(event_id="e1"):
    return {"id": f"{event_id}#guest#r2", "account_id": "acc1", "event_id": event_id, "user_id": "guest#r2",
            "guest": True, "name": "Invitado", "roster_entry_id": "r2", "called_up": True, "updated_at": "t0"}


def test_strip_rename_clear_and_delete_rows():
    svc, repo = service([guest_row("e1"), guest_row("e2"), stored_user(roster_entry_id="r1", called_up=True)])
    events = [EVENT, {**EVENT, "id": "e2"}]
    assert svc.rename_guest(events, "r2", "Nuevo") == ["e1", "e2"]
    assert repo.rows["e2#guest#r2"]["name"] == "Nuevo"
    assert svc.strip_roster_entry(events, "r2") == ["e1", "e2"] and set(repo.rows) == {"e1#u1"}
    svc.clear_call_ups(EVENT)
    assert "called_up" not in repo.rows["e1#u1"] and repo.rows["e1#u1"]["rsvp"] == "yes"
    assert svc.delete_event_rows(EVENT) == 1 and repo.rows == {}


# ── the freeze ──

def test_every_write_is_refused_while_frozen_and_nothing_is_written(monkeypatch):
    svc, repo = service([stored_user(roster_entry_id="r1", called_up=True), guest_row()])
    before = {k: dict(v) for k, v in repo.rows.items()}
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    for write in (lambda: svc.rsvp(EVENT, ANA, False), lambda: svc.patch(EVENT, "u1", {"goals": 1}),
                  lambda: svc.save_lineup(EVENT, []), lambda: svc.strip_roster_entry([EVENT], "r2"),
                  lambda: svc.rename_guest([EVENT], "r2", "x"), lambda: svc.clear_call_ups(EVENT),
                  lambda: svc.delete_event_rows(EVENT)):
        with pytest.raises(WritesFrozen):
            write()
    assert repo.rows == before and repo.applied == [] and repo.transactions == []
    assert [r["id"] for r in svc.for_event(EVENT, "acc1")] and svc.for_events([EVENT], "acc1")["e1"]


def test_ops_written_are_plain_ops():
    svc, repo = service()
    svc.rsvp(EVENT, ANA, True)
    assert all(isinstance(op, Op) for _, op in repo.applied)


# ── Part A fix wave: a row changed between the read and the write is never deleted or overwritten ──

def signs_up(rows):
    rows["e1#u1"].update({"rsvp": "yes", "attended": True, "updated_at": "t1"})


def test_a_call_up_save_never_deletes_a_row_that_signed_up_meanwhile():
    svc, repo = service([stored_user(rsvp=None, attended=None, roster_entry_id="r1", called_up=True)])
    repo.concurrent = signs_up
    svc.save_lineup(EVENT, [])  # the save read u1 as call-up only (to delete); u1 signed up before the write
    assert len(repo.transactions) == 2  # the conflict was retried with a fresh read
    assert repo.rows["e1#u1"]["rsvp"] == "yes" and "called_up" not in repo.rows["e1#u1"]


def test_a_call_up_save_that_keeps_losing_is_a_conflict():
    svc, repo = service([stored_user(rsvp=None, attended=None, roster_entry_id="r1", called_up=True)])
    repo.fail_transact = True
    with pytest.raises(ParticipationConflict):
        svc.save_lineup(EVENT, [])
    assert len(repo.transactions) == 2 and "e1#u1" in repo.rows


def test_a_roster_strip_never_deletes_a_row_that_signed_up_meanwhile():
    svc, repo = service([stored_user(rsvp=None, attended=None, roster_entry_id="r1", called_up=True)])
    repo.concurrent = signs_up
    assert svc.strip_roster_entry([EVENT], "r1") == ["e1"]
    assert repo.rows["e1#u1"]["rsvp"] == "yes" and "roster_entry_id" not in repo.rows["e1#u1"]


def test_leaving_the_competition_never_deletes_a_row_that_signed_up_meanwhile():
    svc, repo = service([stored_user(rsvp=None, attended=None, roster_entry_id="r1", called_up=True)])
    repo.concurrent = signs_up
    svc.clear_call_ups(EVENT)
    assert repo.rows["e1#u1"]["rsvp"] == "yes" and "called_up" not in repo.rows["e1#u1"]


def test_a_cascade_that_keeps_losing_is_a_conflict():
    svc, repo = service([guest_row()])
    repo.fail_applies = 2
    with pytest.raises(ParticipationConflict):
        svc.strip_roster_entry([EVENT], "r2")
    assert "e1#guest#r2" in repo.rows
