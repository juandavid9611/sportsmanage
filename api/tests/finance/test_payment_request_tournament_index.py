"""PaymentRequestsRepo.list_by_tournament (the finance-tournament charge list) reads the sparse `subject_index` only,
keeps the tenant check on every row and falls back to the account GSI while the index is missing. The rows and their
order are the ones the superseded `tournament_id_index` returned (moto, both indexes populated as the app writes
them)."""
import pytest
from boto3.dynamodb.conditions import Attr, Key

from core.charge_subject import subject_attrs
from repositories.ddb_session import payment_request_table
from repositories.ddb_transactions import query_all
from repositories.payment_requests_repo_ddb import PaymentRequestsRepo
from tests.finance.installments_support import ACC, put_pr

TOURNAMENTS = ("ftn_a", "ftn_b", "missing")


def _link(item_id, tournament_id, **kw):
    """A charge linked to a finance tournament as the app stores it: `tournament_id` and the subject attributes."""
    put_pr(item_id, **kw)
    attrs = {"tournament_id": tournament_id, **subject_attrs("finance_tournament", tournament_id)}
    names = {f"#{k}": k for k in attrs}
    payment_request_table().update_item(
        Key={"id": item_id}, UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in attrs),
        ExpressionAttributeNames=names, ExpressionAttributeValues={f":{k}": v for k, v in attrs.items()})


@pytest.fixture
def rows(finance_db):
    put_pr("old")  # never linked: in neither sparse index
    for item_id in ("a9", "a1", "a5", "a3"):  # written out of id order on purpose
        _link(item_id, "ftn_a")
    _link("a2", "ftn_a", status="paid")
    _link("b1", "ftn_b")
    _link("x1", "ftn_a", account="acc2")  # another club pointing at the same tournament id
    return PaymentRequestsRepo()


def _ids(items):
    return [i["id"] for i in items]


def _old_tournament_index_read(account_id, tournament_id):
    """What the removed read path returned: the sparse `tournament_id_index`, tenant filtered."""
    items = query_all(payment_request_table(), IndexName="tournament_id_index",
                      KeyConditionExpression=Key("tournament_id").eq(tournament_id),
                      FilterExpression=Attr("account_id").eq(account_id))
    return [i for i in items if i.get("account_id") == account_id]


def test_same_rows_in_the_same_order_as_the_old_tournament_index_and_the_account_gsi(rows):
    assert _ids(rows.list_by_tournament(ACC, "ftn_a")) == ["a1", "a2", "a3", "a5", "a9"]
    for account_id in (ACC, "acc2", "acc3"):
        for tournament_id in TOURNAMENTS:
            got = rows.list_by_tournament(account_id, tournament_id)
            assert got == _old_tournament_index_read(account_id, tournament_id), (account_id, tournament_id)
            assert got == rows._list_by_tournament_via_account(account_id, tournament_id), (account_id, tournament_id)


def test_list_by_tournament_never_returns_another_accounts_rows(rows):
    assert _ids(rows.list_by_tournament("acc2", "ftn_a")) == ["x1"]
    assert rows.list_by_tournament("acc3", "ftn_a") == []


def test_list_by_tournament_queries_the_subject_index_only(rows, monkeypatch):
    seen = []
    real = rows._table.query
    monkeypatch.setattr(rows._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    rows.list_by_tournament(ACC, "ftn_a")
    assert seen == ["subject_index"]


def test_list_by_tournament_falls_back_while_the_index_does_not_exist(rows, monkeypatch):
    expected = _ids(rows.list_by_tournament(ACC, "ftn_a"))
    monkeypatch.setattr(rows, "_subject_gsi", "not_created_yet_index")
    seen = []
    real = rows._table.query
    monkeypatch.setattr(rows._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    assert _ids(rows.list_by_tournament(ACC, "ftn_a")) == expected
    assert _ids(rows.list_by_tournament("acc2", "ftn_a")) == ["x1"]
    assert seen == ["not_created_yet_index", "account_id_index", "not_created_yet_index", "account_id_index"]


def test_other_errors_are_not_swallowed(rows, monkeypatch):
    from botocore.exceptions import ClientError

    def boom(**kw):
        raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "slow"}}, "Query")

    monkeypatch.setattr(rows._table, "query", boom)
    with pytest.raises(ClientError):
        rows.list_by_tournament(ACC, "ftn_a")


def test_list_with_tournament_by_ids_matches_the_account_wide_query(rows):
    everything = sorted(_ids(rows.list_with_tournament(ACC)))
    assert everything == ["a1", "a2", "a3", "a5", "a9", "b1"]
    assert sorted(_ids(rows.list_with_tournament(ACC, ["ftn_a", "ftn_b", "ftn_a"]))) == everything
    assert _ids(rows.list_with_tournament(ACC, ["ftn_b"])) == ["b1"]
    assert rows.list_with_tournament(ACC, []) == []
