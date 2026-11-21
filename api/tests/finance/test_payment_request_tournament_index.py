"""PaymentRequestsRepo.list_by_tournament reads the sparse `tournament_id_index` (one tournament's rows), keeps the
tenant check on every row and falls back to the account GSI while the index does not exist yet."""
import pytest

from repositories.ddb_session import payment_request_table
from repositories.payment_requests_repo_ddb import PaymentRequestsRepo
from tests.finance.installments_support import ACC, put_pr


def _link(item_id, tournament_id, **kw):
    put_pr(item_id, **kw)
    payment_request_table().update_item(
        Key={"id": item_id}, UpdateExpression="SET tournament_id = :t", ExpressionAttributeValues={":t": tournament_id})


@pytest.fixture
def rows(finance_db):
    put_pr("old")  # never linked: not in the sparse index
    _link("a1", "ftn_a")
    _link("a2", "ftn_a", status="paid")
    _link("b1", "ftn_b")
    _link("x1", "ftn_a", account="acc2")  # another club pointing at the same tournament id
    return PaymentRequestsRepo()


def _ids(items):
    return sorted(i["id"] for i in items)


def _legacy(repo, account_id, tournament_id):
    return repo._list_by_tournament_via_account(account_id, tournament_id)


def test_list_by_tournament_returns_the_same_rows_as_the_account_gsi_filter(rows):
    assert _ids(rows.list_by_tournament(ACC, "ftn_a")) == ["a1", "a2"]
    for tournament_id in ("ftn_a", "ftn_b", "missing"):
        assert _ids(rows.list_by_tournament(ACC, tournament_id)) == _ids(_legacy(rows, ACC, tournament_id))


def test_list_by_tournament_never_returns_another_accounts_rows(rows):
    assert _ids(rows.list_by_tournament("acc2", "ftn_a")) == ["x1"]
    assert rows.list_by_tournament("acc3", "ftn_a") == []


def test_list_by_tournament_queries_the_tournament_index(rows, monkeypatch):
    seen = []
    real = rows._table.query
    monkeypatch.setattr(rows._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    rows.list_by_tournament(ACC, "ftn_a")
    assert seen == ["tournament_id_index"]


def test_list_by_tournament_falls_back_while_the_index_does_not_exist(rows, monkeypatch):
    monkeypatch.setattr(rows, "_tournament_gsi", "not_created_yet_index")
    seen = []
    real = rows._table.query
    monkeypatch.setattr(rows._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    assert _ids(rows.list_by_tournament(ACC, "ftn_a")) == ["a1", "a2"]
    assert rows.list_by_tournament("acc2", "ftn_a")[0]["id"] == "x1"
    assert seen == ["not_created_yet_index", "account_id_index", "not_created_yet_index", "account_id_index"]


def test_other_errors_are_not_swallowed(rows, monkeypatch):
    from botocore.exceptions import ClientError

    def boom(**kw):
        raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "slow"}}, "Query")

    monkeypatch.setattr(rows._table, "query", boom)
    with pytest.raises(ClientError):
        rows.list_by_tournament(ACC, "ftn_a")


def test_list_with_tournament_by_ids_matches_the_account_wide_query(rows):
    everything = _ids(rows.list_with_tournament(ACC))
    assert everything == ["a1", "a2", "b1"]
    assert _ids(rows.list_with_tournament(ACC, ["ftn_a", "ftn_b", "ftn_a"])) == everything
    assert _ids(rows.list_with_tournament(ACC, ["ftn_b"])) == ["b1"]
    assert rows.list_with_tournament(ACC, []) == []
