import pytest
from botocore.exceptions import ClientError

from core.participation_legacy import from_booker
from repositories.participation_repo_ddb import ParticipationRepo

NOW = "2026-11-24T10:00:00"
LATER = "2026-11-24T11:00:00"


def item(event_id="event_1", user_id="u1", account_id="acc1", **booker):
    event = {"id": event_id, "account_id": account_id}
    base = {"approved": True, "name": "Ana"}
    base.update(booker)
    return from_booker(event, user_id, base, NOW)


@pytest.fixture
def repo(finance_db):
    return ParticipationRepo()


def test_upsert_creates_and_updates_keeping_created_at(repo):
    repo.upsert(item(goals=0))
    changed = item(goals=3)
    changed["created_at"] = LATER
    changed["updated_at"] = LATER
    repo.upsert(changed)
    stored = repo.get("event_1#u1", "acc1")
    assert stored["goals"] == 3
    assert stored["created_at"] == NOW
    assert stored["updated_at"] == LATER


def test_create_if_absent_never_overwrites(repo):
    assert repo.create_if_absent(item(goals=5)) is True
    assert repo.create_if_absent(item(goals=0)) is False
    assert repo.get("event_1#u1", "acc1")["goals"] == 5


def test_get_is_tenant_scoped(repo):
    repo.upsert(item())
    assert repo.get("event_1#u1", "other") is None


def test_upsert_cannot_take_over_another_accounts_row(repo):
    repo.upsert(item(account_id="acc1"))
    hijack = item(account_id="other", goals=9)
    with pytest.raises(ClientError) as exc:
        repo.upsert(hijack)
    assert exc.value.response["Error"]["Code"] == "ConditionalCheckFailedException"
    assert repo.get("event_1#u1", "acc1")["goals"] == 0


def test_delete_is_idempotent_and_tenant_scoped(repo):
    repo.upsert(item())
    repo.delete("event_1#u1", "other")
    assert repo.get("event_1#u1", "acc1") is not None
    repo.delete("event_1#u1", "acc1")
    repo.delete("event_1#u1", "acc1")
    assert repo.get("event_1#u1", "acc1") is None


def test_lists_by_event_user_and_account(repo):
    repo.upsert(item("event_1", "u1"))
    repo.upsert(item("event_1", "u2"))
    repo.upsert(item("event_2", "u1"))
    repo.upsert(item("event_9", "u1", account_id="other"))
    assert sorted(i["id"] for i in repo.list_by_event("event_1", "acc1")) == ["event_1#u1", "event_1#u2"]
    assert sorted(i["id"] for i in repo.list_by_user("u1", "acc1")) == ["event_1#u1", "event_2#u1"]
    assert len(repo.list_by_account("acc1")) == 3
    assert repo.list_by_event("event_9", "acc1") == []


def test_delete_by_event_removes_only_that_event_in_that_account(repo):
    repo.upsert(item("event_1", "u1"))
    repo.upsert(item("event_1", "u2"))
    repo.upsert(item("event_2", "u1"))
    assert repo.delete_by_event("event_1", "other") == 0
    assert repo.delete_by_event("event_1", "acc1") == 2
    assert [i["id"] for i in repo.list_by_account("acc1")] == ["event_2#u1"]


def test_delete_by_event_keeps_rows_of_other_sources(repo):
    repo.upsert(item("event_1", "u1"))
    repo.upsert({**item("event_1", "u2"), "id": "lineup#m1#r2", "source": "lineup"})
    assert repo.delete_by_event("event_1", "acc1") == 1
    assert [i["id"] for i in repo.list_by_event("event_1", "acc1")] == ["lineup#m1#r2"]


def test_list_by_match_returns_only_lineup_rows_of_that_match_and_account(repo):
    repo.upsert(item("event_1", "u1"))  # a booker row: no club_match_id, not indexed
    lineup = {**item("event_1", "u2"), "id": "lineup#m1#r2", "source": "lineup", "club_match_id": "m1"}
    repo.upsert(lineup)
    repo.upsert({**item("event_9", "u3", account_id="other"), "id": "lineup#m1#r9", "source": "lineup",
                 "club_match_id": "m1"})
    assert [i["id"] for i in repo.list_by_match("m1", "acc1")] == ["lineup#m1#r2"]
