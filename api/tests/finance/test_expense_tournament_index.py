"""ExpenseRepo.list_filtered(tournament_id=...) reads the sparse `tournament_id_index`, keeps the tenant check and
the other filters, and falls back to the account GSI while the index does not exist yet."""
import pytest

from repositories.expense_repo_ddb import ExpenseRepo

ACC, OTHER = "acc1", "acc2"


def _put(repo, item_id, *, account=ACC, tournament=None, ws="ws1", status="approved", date="2026-05-10"):
    item = {"id": item_id, "account_id": account, "workspace_id": ws, "status": status, "expense_date": date}
    if tournament:
        item["tournament_id"] = tournament
    repo.table.put_item(Item=item)


@pytest.fixture
def repo(finance_db):
    repo = ExpenseRepo()
    _put(repo, "old")  # never linked: not in the sparse index
    _put(repo, "a1", tournament="ftn_a", date="2026-05-01")
    _put(repo, "a2", tournament="ftn_a", date="2026-06-01", status="draft")
    _put(repo, "a3", tournament="ftn_a", ws="ws2")
    _put(repo, "b1", tournament="ftn_b")
    _put(repo, "x1", account=OTHER, tournament="ftn_a")  # another club pointing at the same tournament id
    return repo


def _ids(items):
    return [i["id"] for i in items]


def _legacy(repo, account_id, tournament_id, **kw):
    """The previous implementation: account index + FilterExpression, filtered in Python."""
    return [i for i in repo.list_filtered(account_id, **kw) if i.get("tournament_id") == tournament_id]


def test_same_rows_and_order_as_the_account_gsi_filter(repo):
    for tid in ("ftn_a", "ftn_b", "missing"):
        assert _ids(repo.list_filtered(ACC, tournament_id=tid)) == _ids(_legacy(repo, ACC, tid))
    assert sorted(_ids(repo.list_filtered(ACC, tournament_id="ftn_a"))) == ["a1", "a2", "a3"]


def test_other_filters_still_apply_with_the_index(repo):
    assert _ids(repo.list_filtered(ACC, tournament_id="ftn_a", status="approved", date_from="2026-05-05")) == ["a3"]
    assert _ids(repo.list_filtered(ACC, "ws1", tournament_id="ftn_a")) == ["a2", "a1"]


def test_never_returns_another_accounts_rows(repo):
    assert _ids(repo.list_filtered(OTHER, tournament_id="ftn_a")) == ["x1"]
    assert repo.list_filtered("acc3", tournament_id="ftn_a") == []


def test_queries_the_tournament_index_only_when_filtering_by_tournament(repo, monkeypatch):
    seen = []
    real = repo.table.query
    monkeypatch.setattr(repo.table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    repo.list_filtered(ACC, tournament_id="ftn_a")
    repo.list_filtered(ACC)
    assert seen == ["tournament_id_index", "account_id_index"]


def test_falls_back_while_the_index_does_not_exist(repo, monkeypatch):
    monkeypatch.setattr(repo, "_tournament_gsi", "not_created_yet_index")
    seen = []
    real = repo.table.query
    monkeypatch.setattr(repo.table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    assert sorted(_ids(repo.list_filtered(ACC, tournament_id="ftn_a"))) == ["a1", "a2", "a3"]
    assert _ids(repo.list_filtered(OTHER, tournament_id="ftn_a")) == ["x1"]
    assert seen == ["not_created_yet_index", "account_id_index"] * 2


def test_other_errors_are_not_swallowed(repo, monkeypatch):
    from botocore.exceptions import ClientError

    def boom(**kw):
        raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "slow"}}, "Query")

    monkeypatch.setattr(repo.table, "query", boom)
    with pytest.raises(ClientError):
        repo.list_filtered(ACC, tournament_id="ftn_a")
