"""ParticipationRepo on moto (plan participation-fold-in P1.2): one conditional write per row, the optimistic check,
the call-up transaction, tenant refusal, the filter of the old call-up rows on every read."""
import pytest

import repositories.participation_repo_ddb as repo_module
from core.participation import Op
from core.participation_legacy import from_booker
from repositories.ddb_session import club_event_table, participation_table
from repositories.ddb_transactions import TransactionConflict
from repositories.participation_repo_ddb import ParticipationRepo

NOW = "2026-11-24T10:00:00"
LATER = "2026-11-24T11:00:00"
IDENTITY = {"account_id": "acc1", "workspace_id": "ws1", "event_id": "e1", "user_id": "u1"}


@pytest.fixture
def repo(finance_db):
    return ParticipationRepo()


def stored(pid):
    return participation_table().get_item(Key={"id": pid}, ConsistentRead=True).get("Item")


def create(repo, pid="e1#u1", **fields):
    assert repo.apply(pid, "acc1", Op(set={**IDENTITY, "updated_at": NOW, **fields}))


# ── apply ──

def test_apply_creates_a_row_with_its_identity_and_sets_created_at_once(repo):
    create(repo, rsvp="yes", attended=True)
    assert repo.apply("e1#u1", "acc1", Op(set={"goals": 2, "updated_at": LATER}, remove=("attended",)))
    row = stored("e1#u1")
    assert row["created_at"] == NOW and row["updated_at"] == LATER and row["goals"] == 2
    assert row["rsvp"] == "yes" and "attended" not in row


def test_an_op_without_the_identity_never_creates_a_row(repo):
    assert repo.apply("e1#u1", "acc1", Op(set={"goals": 1, "updated_at": NOW})) is False
    assert stored("e1#u1") is None


def test_another_accounts_row_is_refused_and_invisible(repo):
    create(repo, goals=0)
    assert repo.apply("e1#u1", "acc2", Op(set={**IDENTITY, "account_id": "acc2", "goals": 9,
                                               "updated_at": LATER})) is False
    assert repo.apply("e1#u1", "acc2", Op(set={"goals": 9, "updated_at": LATER})) is False
    assert repo.apply("e1#u1", "acc2", Op(delete=True)) is False
    assert stored("e1#u1")["goals"] == 0
    assert repo.get("e1#u1", "acc2") is None and repo.get_consistent("e1#u1", "acc2") is None
    with pytest.raises(ValueError):
        repo.apply("e1#u1", "acc1", Op(set={**IDENTITY, "account_id": "acc2", "updated_at": LATER}))


def test_a_delete_of_a_missing_row_is_fine(repo):
    assert repo.apply("e1#nobody", "acc1", Op(delete=True)) is True
    create(repo)
    repo.delete("e1#u1", "acc1")
    assert stored("e1#u1") is None


def test_ops_are_checked_before_writing(repo):
    for op in (Op(set={"goals": 1}), Op(set={"goals": None, "updated_at": NOW}),
               Op(set={"created_at": NOW, "updated_at": NOW}), Op(set={"id": "x", "updated_at": NOW})):
        with pytest.raises(ValueError):
            repo.apply("e1#u1", "acc1", op)


def test_the_optimistic_check_needs_the_row_as_read(repo):
    assert repo.apply("e1#u1", "acc1", Op(set={**IDENTITY, "updated_at": NOW}), seen=None) is True
    assert repo.apply("e1#u1", "acc1", Op(set={**IDENTITY, "updated_at": LATER}), seen=None) is False
    row = repo.get_consistent("e1#u1", "acc1")
    assert repo.apply("e1#u1", "acc1", Op(set={"goals": 1, "updated_at": LATER}), seen=row) is True
    assert repo.apply("e1#u1", "acc1", Op(set={"goals": 2, "updated_at": LATER}), seen=row) is False  # stale
    assert repo.apply("e1#u1", "acc1", Op(delete=True), seen=row) is False
    assert repo.apply("e1#u1", "acc1", Op(delete=True), seen=repo.get_consistent("e1#u1", "acc1")) is True
    assert stored("e1#u1") is None


def test_the_optimistic_check_of_a_row_without_a_stamp(repo):
    participation_table().put_item(Item={"id": "e1#u1", **IDENTITY})
    row = repo.get_consistent("e1#u1", "acc1")
    assert repo.apply("e1#u1", "acc1", Op(set={"goals": 1, "updated_at": NOW}), seen=row) is True
    assert repo.apply("e1#u1", "acc1", Op(set={"goals": 2, "updated_at": NOW}), seen=row) is False


# ── transaction ──

def test_a_transaction_writes_rows_and_the_event_together(repo):
    club_event_table().put_item(Item={"id": "e1", "account_id": "acc1", "lineup_saved_at": "old"})
    create(repo, "e1#guest#r9", guest=True)
    repo.transact([("e1#u1", "acc1", Op(set={**IDENTITY, "called_up": True, "updated_at": NOW})),
                   ("e1#guest#r9", "acc1", Op(delete=True))],
                  {"id": "e1", "account_id": "acc1", "set": {"updated_at": NOW, "lineup_saved_at": NOW}})
    assert stored("e1#u1")["called_up"] is True and stored("e1#guest#r9") is None
    assert club_event_table().get_item(Key={"id": "e1"})["Item"]["lineup_saved_at"] == NOW
    repo.transact([], {"id": "e1", "account_id": "acc1", "remove": ["lineup_saved_at"]})
    assert "lineup_saved_at" not in club_event_table().get_item(Key={"id": "e1"})["Item"]


def test_a_transaction_on_a_missing_or_foreign_event_writes_nothing(repo):
    club_event_table().put_item(Item={"id": "e1", "account_id": "acc2"})
    for event_id in ("e1", "nope"):
        with pytest.raises(TransactionConflict):
            repo.transact([("e1#u1", "acc1", Op(set={**IDENTITY, "updated_at": NOW}))],
                          {"id": event_id, "account_id": "acc1", "set": {"lineup_saved_at": NOW}})
    assert stored("e1#u1") is None


def test_a_transaction_holds_at_most_100_actions(repo):
    ops = [(f"e1#u{i}", "acc1", Op(set={**IDENTITY, "user_id": f"u{i}", "updated_at": NOW})) for i in range(100)]
    with pytest.raises(ValueError):
        repo.transact(ops, {"id": "e1", "account_id": "acc1", "set": {"lineup_saved_at": NOW}})
    assert participation_table().scan()["Count"] == 0


# ── reads ──

def lineup_row(pid="lineup#m1#r2", event_id="e1", **over):
    return {"id": pid, "source": "lineup", "account_id": "acc1", "event_id": event_id, "user_id": "guest#r2",
            "club_match_id": "m1", **over}


def test_reads_never_return_the_old_call_up_rows(repo):
    create(repo)
    participation_table().put_item(Item=lineup_row())
    assert repo.get("lineup#m1#r2", "acc1") is None and repo.get_consistent("lineup#m1#r2", "acc1") is None
    assert [r["id"] for r in repo.list_by_event("e1", "acc1")] == ["e1#u1"]
    assert [r["id"] for r in repo.list_by_account("acc1")] == ["e1#u1"]
    assert repo.list_by_user("guest#r2", "acc1") == []
    assert [r["id"] for r in repo.rows_for_events(["e1"], "acc1")["e1"]] == ["e1#u1"]


def test_lists_by_event_user_and_account_are_tenant_scoped(repo):
    create(repo)
    create(repo, "e1#u2", user_id="u2")
    create(repo, "e2#u1", event_id="e2")
    participation_table().put_item(Item={"id": "e9#u1", **IDENTITY, "event_id": "e9", "account_id": "acc2"})
    assert sorted(i["id"] for i in repo.list_by_event("e1", "acc1")) == ["e1#u1", "e1#u2"]
    assert sorted(i["id"] for i in repo.list_by_user("u1", "acc1")) == ["e1#u1", "e2#u1"]
    assert len(repo.list_by_account("acc1")) == 3
    assert repo.list_by_event("e9", "acc1") == []


@pytest.mark.parametrize("limit", [25, 1])
def test_rows_for_events_by_event_or_by_account_give_the_same_answer(repo, monkeypatch, limit):
    monkeypatch.setattr(repo_module, "EVENT_QUERY_LIMIT", limit)
    create(repo)
    create(repo, "e1#u2", user_id="u2")
    create(repo, "e2#u1", event_id="e2")
    out = repo.rows_for_events(["e1", "e3", "e1"], "acc1")
    assert sorted(out) == ["e1", "e3"] and out["e3"] == []
    assert sorted(r["id"] for r in out["e1"]) == ["e1#u1", "e1#u2"]
    assert repo.rows_for_events([], "acc1") == {}


def test_delete_all_of_event_deletes_every_row_of_that_event_in_that_account(repo):
    create(repo)
    create(repo, "e2#u1", event_id="e2")
    participation_table().put_item(Item=lineup_row())
    assert repo.delete_all_of_event("e1", "acc2") == 0
    assert repo.delete_all_of_event("e1", "acc1") == 2
    assert sorted(i["id"] for i in participation_table().scan()["Items"]) == ["e2#u1"]


# ── the interim writers of the old mirrors (deleted with their callers in P1.5/P1.6) ──

def item(event_id="event_1", user_id="u1", account_id="acc1", **attendance):
    return from_booker({"id": event_id, "account_id": account_id}, user_id, {"approved": True, "name": "Ana",
                                                                           **attendance}, NOW)


def test_upsert_creates_and_updates_keeping_created_at_and_refuses_another_account(repo):
    repo.upsert(item(goals=0))
    repo.upsert({**item(goals=3), "created_at": LATER, "updated_at": LATER})
    row = stored("event_1#u1")
    assert row["goals"] == 3 and row["created_at"] == NOW and row["updated_at"] == LATER
    from botocore.exceptions import ClientError
    with pytest.raises(ClientError):
        repo.upsert(item(account_id="other", goals=9))


def test_create_if_absent_never_overwrites(repo):
    assert repo.create_if_absent(item(goals=5)) is True
    assert repo.create_if_absent(item(goals=0)) is False
    assert stored("event_1#u1")["goals"] == 5


def test_list_by_match_and_delete_by_event_keep_their_old_meaning(repo):
    repo.upsert(item("event_1", "u1"))
    participation_table().put_item(Item=lineup_row(event_id="event_1"))
    participation_table().put_item(Item=lineup_row("lineup#m1#r9", account_id="other"))
    assert [i["id"] for i in repo.list_by_match("m1", "acc1")] == ["lineup#m1#r2"]
    assert repo.delete_by_event("event_1", "acc1") == 1
    assert sorted(i["id"] for i in participation_table().scan()["Items"]) == ["lineup#m1#r2", "lineup#m1#r9"]


# ── Part A fix wave: every transaction action is conditioned on the row as read ──

def test_a_transaction_action_on_a_row_changed_since_it_was_read_writes_nothing(repo):
    club_event_table().put_item(Item={"id": "e1", "account_id": "acc1"})
    create(repo, "e1#guest#r9", guest=True, roster_entry_id="r9")
    seen = repo.get_consistent("e1#guest#r9", "acc1")
    assert repo.apply("e1#guest#r9", "acc1", Op(set={"name": "Nuevo", "updated_at": LATER}))  # a concurrent write
    with pytest.raises(TransactionConflict):
        repo.transact([("e1#guest#r9", "acc1", Op(delete=True), seen)],
                      {"id": "e1", "account_id": "acc1", "set": {"lineup_saved_at": NOW}})
    assert stored("e1#guest#r9")["name"] == "Nuevo"
    assert "lineup_saved_at" not in club_event_table().get_item(Key={"id": "e1"})["Item"]


def test_a_transaction_create_of_a_row_that_appeared_meanwhile_writes_nothing(repo):
    club_event_table().put_item(Item={"id": "e1", "account_id": "acc1"})
    create(repo, rsvp="yes")  # a sign-up the index read did not see yet
    with pytest.raises(TransactionConflict):
        repo.transact([("e1#u1", "acc1", Op(set={**IDENTITY, "called_up": True, "updated_at": LATER}), None)],
                      {"id": "e1", "account_id": "acc1", "set": {"lineup_saved_at": NOW}})
    assert "called_up" not in stored("e1#u1")
    repo.transact([("e1#u1", "acc1", Op(set={"called_up": True, "updated_at": LATER}),
                    repo.get_consistent("e1#u1", "acc1"))])
    assert stored("e1#u1")["called_up"] is True and stored("e1#u1")["rsvp"] == "yes"


def test_get_many_consistent_is_tenant_scoped_hides_old_rows_and_batches(repo):
    for i in range(105):
        create(repo, f"e1#u{i}", user_id=f"u{i}")
    participation_table().put_item(Item={"id": "e1#x", **IDENTITY, "account_id": "acc2"})
    participation_table().put_item(Item=lineup_row())
    got = repo.get_many_consistent([f"e1#u{i}" for i in range(105)] + ["e1#x", "lineup#m1#r2", "e1#none"], "acc1")
    assert sorted(got) == sorted(f"e1#u{i}" for i in range(105))
    assert repo.get_many_consistent([], "acc1") == {}


def test_rows_for_many_events_query_each_event_in_parallel_never_the_whole_account(repo, monkeypatch, caplog):
    import logging
    for i in range(30):
        create(repo, f"e{i}#u1", event_id=f"e{i}")
    create(repo, "other#u1", event_id="other")
    monkeypatch.setattr(ParticipationRepo, "list_by_account", lambda *a: pytest.fail("whole account read"))
    with caplog.at_level(logging.INFO, logger="repositories.participation_repo_ddb"):
        out = repo.rows_for_events([f"e{i}" for i in range(30)] + ["missing"], "acc1")
    assert len(out) == 31 and out["missing"] == [] and all(out[f"e{i}"][0]["id"] == f"e{i}#u1" for i in range(30))
    assert "participation rows read events=31 queries=31 rows=30" in caplog.text


def test_rows_for_many_events_hide_old_rows_and_other_accounts(repo):
    events = [f"e{i}" for i in range(30)]
    participation_table().put_item(Item=lineup_row(event_id="e3"))
    participation_table().put_item(Item={"id": "e4#u1", **IDENTITY, "event_id": "e4", "account_id": "acc2"})
    create(repo, "e5#u1", event_id="e5")
    out = repo.rows_for_events(events, "acc1")
    assert out["e3"] == [] and out["e4"] == [] and [r["id"] for r in out["e5"]] == ["e5#u1"]


def test_rows_for_too_many_events_are_refused(repo, monkeypatch):
    monkeypatch.setattr(repo_module, "MAX_EVENTS_PER_READ", 3)
    with pytest.raises(ValueError):
        repo.rows_for_events(["a", "b", "c", "d"], "acc1")
