"""list_by_user reads one person's charges from user_index, keeps the tenant check on every row, and falls back to the
account index when user_index is missing."""
import logging

import pytest

from repositories.payment_requests_repo_ddb import PaymentRequestsRepo
from tests.finance.installments_support import ACC, put_pr


@pytest.fixture
def repo(finance_db):
    put_pr("a1", user="u1", created_time=1)
    put_pr("a2", user="u1", created_time=2, status="paid")
    put_pr("a3", user="u1", created_time=3)
    put_pr("b1", user="u2", created_time=1)
    put_pr("x1", user="u1", account="acc2", created_time=4)  # same person id, another club
    return PaymentRequestsRepo()


def _ids(rows):
    return sorted(r["id"] for r in rows)


def _spy(repo, monkeypatch, limit=None):
    seen = []
    real = repo._table.query

    def query(**kw):
        seen.append(kw["IndexName"])
        if limit:
            kw["Limit"] = limit
        return real(**kw)

    monkeypatch.setattr(repo._table, "query", query)
    return seen


def test_returns_only_that_user_of_that_account(repo):
    assert _ids(repo.list_by_user(ACC, "u1")) == ["a1", "a2", "a3"]
    assert _ids(repo.list_by_user(ACC, "u2")) == ["b1"]
    assert _ids(repo.list_by_user("acc2", "u1")) == ["x1"]
    assert repo.list_by_user(ACC, "nobody") == []


def test_reads_user_index_and_follows_pagination(repo, monkeypatch):
    seen = _spy(repo, monkeypatch, limit=1)
    assert _ids(repo.list_by_user(ACC, "u1")) == ["a1", "a2", "a3"]
    assert set(seen) == {"user_index"} and len(seen) >= 3


def test_a_row_of_another_account_is_dropped_even_if_the_filter_lets_it_through(repo, monkeypatch):
    real = repo._table.query

    def leaky(**kw):
        kw.pop("FilterExpression", None)
        return real(**kw)

    monkeypatch.setattr(repo._table, "query", leaky)
    assert _ids(repo.list_by_user(ACC, "u1")) == ["a1", "a2", "a3"]


def test_missing_index_falls_back_to_the_account_rows_of_that_user(repo, monkeypatch, caplog):
    monkeypatch.setattr("repositories.payment_requests_repo_ddb._user_index_warned", False)
    monkeypatch.setattr(repo, "_user_gsi", "not_created_yet_index")
    seen = _spy(repo, monkeypatch)
    with caplog.at_level(logging.WARNING):
        assert _ids(repo.list_by_user(ACC, "u1")) == ["a1", "a2", "a3"]
    assert seen[0] == "not_created_yet_index" and "account_id_index" in seen
    assert any("not_created_yet_index" in r.getMessage() for r in caplog.records)
    assert not any("u1" in r.getMessage() for r in caplog.records)


def test_other_errors_are_not_swallowed(repo, monkeypatch):
    from botocore.exceptions import ClientError

    def boom(**kw):
        raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "slow down"}}, "Query")

    monkeypatch.setattr(repo._table, "query", boom)
    with pytest.raises(ClientError):
        repo.list_by_user(ACC, "u1")


def test_missing_index_never_scans_and_warns_once_per_process(repo, monkeypatch, caplog):
    import repositories.payment_requests_repo_ddb as mod

    def no_scan(*a, **k):
        raise AssertionError("a missing user_index must never scan the table")

    monkeypatch.setattr(mod, "_scan_all", no_scan)
    monkeypatch.setattr(mod, "_user_index_warned", False)
    monkeypatch.setattr(repo, "_user_gsi", "not_created_yet_index")
    seen = _spy(repo, monkeypatch, limit=1)
    with caplog.at_level(logging.WARNING):
        assert _ids(repo.list_by_user(ACC, "u1")) == ["a1", "a2", "a3"]
        fresh = PaymentRequestsRepo()  # another request in the same process: no new warning
        monkeypatch.setattr(fresh, "_user_gsi", "not_created_yet_index")
        assert _ids(fresh.list_by_user(ACC, "u2")) == ["b1"]
    assert seen.count("account_id_index") >= 4  # the account index, paginated (4 rows of ACC, 1 per page)
    assert sum("not_created_yet_index" in r.getMessage() for r in caplog.records) == 1


def test_a_failing_account_index_in_the_fallback_raises_instead_of_scanning(repo, monkeypatch):
    import repositories.payment_requests_repo_ddb as mod
    from botocore.exceptions import ClientError

    monkeypatch.setattr(mod, "_scan_all", lambda *a, **k: (_ for _ in ()).throw(AssertionError("scan")))
    monkeypatch.setattr(repo, "_user_gsi", "not_created_yet_index")
    monkeypatch.setattr(repo, "_account_gsi", "also_missing_index")
    with pytest.raises(ClientError):
        repo.list_by_user(ACC, "u1")
