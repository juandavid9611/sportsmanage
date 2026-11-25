"""list_by_subject reads the sparse subject_index and keeps the tenant check on every row."""
import pytest

from core.charge_subject import subject_attrs
from repositories.ddb_session import payment_request_table
from repositories.payment_requests_repo_ddb import PaymentRequestsRepo
from tests.finance.installments_support import ACC, put_pr


def _subject(item_id, stype, sid, **kw):
    item = put_pr(item_id, **kw)
    item.update(subject_attrs(stype, sid))
    payment_request_table().put_item(Item=item)


@pytest.fixture
def repo(finance_db):
    put_pr("plain")
    _subject("a1", "finance_tournament", "ftn_a")
    _subject("a2", "finance_tournament", "ftn_a", status="paid")
    _subject("o1", "order", "ftn_a")  # same id, other type: a different key
    _subject("x1", "finance_tournament", "ftn_a", account="acc2")
    return PaymentRequestsRepo()


def _ids(rows):
    return sorted(r["id"] for r in rows)


def test_list_by_subject_returns_only_that_subject_of_that_account(repo):
    assert _ids(repo.list_by_subject(ACC, "finance_tournament", "ftn_a")) == ["a1", "a2"]
    assert _ids(repo.list_by_subject(ACC, "order", "ftn_a")) == ["o1"]
    assert _ids(repo.list_by_subject("acc2", "finance_tournament", "ftn_a")) == ["x1"]
    assert repo.list_by_subject("acc3", "finance_tournament", "ftn_a") == []


def test_list_by_subject_queries_the_subject_index(repo, monkeypatch):
    seen = []
    real = repo._table.query
    monkeypatch.setattr(repo._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    repo.list_by_subject(ACC, "finance_tournament", "ftn_a")
    assert seen == ["subject_index"]


def test_manual_has_no_key_and_is_rejected(repo):
    with pytest.raises(ValueError):
        repo.list_by_subject(ACC, "manual", None)


from services.charge_subject_reads import ChargeSubjectReads  # noqa: E402


def _link(item_id, tournament_id, **kw):
    item = put_pr(item_id, **kw)
    item["tournament_id"] = tournament_id
    item.update(subject_attrs("finance_tournament", tournament_id))
    payment_request_table().put_item(Item=item)


def test_without_reads_helper_it_is_the_legacy_query(finance_db, monkeypatch):
    _link("a1", "ftn_a")
    repo = PaymentRequestsRepo()
    seen = []
    real = repo._table.query
    monkeypatch.setattr(repo._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    assert _ids(repo.list_by_tournament(ACC, "ftn_a")) == ["a1"]
    assert seen == ["tournament_id_index"]


def test_on_reads_the_subject_index(finance_db, monkeypatch):
    monkeypatch.setenv("CHARGE_SUBJECT_READS", "on")
    _link("a1", "ftn_a")
    repo = PaymentRequestsRepo(subject_reads=ChargeSubjectReads(alert=lambda *a, **k: None))
    seen = []
    real = repo._table.query
    monkeypatch.setattr(repo._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    assert _ids(repo.list_by_tournament(ACC, "ftn_a")) == ["a1"]
    assert seen == ["subject_index"]


def test_shadow_serves_the_legacy_rows(finance_db, monkeypatch):
    monkeypatch.setenv("CHARGE_SUBJECT_READS", "shadow")
    _link("a1", "ftn_a")
    repo = PaymentRequestsRepo(subject_reads=ChargeSubjectReads(alert=lambda *a, **k: None))
    seen = []
    real = repo._table.query
    monkeypatch.setattr(repo._table, "query", lambda **kw: seen.append(kw["IndexName"]) or real(**kw))
    assert _ids(repo.list_by_tournament(ACC, "ftn_a")) == ["a1"]
    assert seen == ["tournament_id_index", "subject_index"]


def test_shadow_ignores_extra_rows_of_the_subject_index(finance_db, monkeypatch):
    monkeypatch.setenv("CHARGE_SUBJECT_READS", "shadow")
    _link("a1", "ftn_a")
    _subject("extra", "finance_tournament", "ftn_a")  # only in subject_index: no tournament_id
    repo = PaymentRequestsRepo(subject_reads=ChargeSubjectReads(alert=lambda *a, **k: None))
    assert _ids(repo.list_by_tournament(ACC, "ftn_a")) == ["a1"]
