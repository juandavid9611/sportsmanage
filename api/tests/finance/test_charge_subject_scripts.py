import importlib

import pytest

from core.charge_subject import make_fine_resolver, subject_attrs
from repositories.ddb_session import payment_request_table
from tests.finance.installments_support import ACC, get_pr, put_pr

EVENTS = {"ev1": {"id": "ev1", "match_id": "m1"}}
MATCHES = {"m1": {"id": "m1", "tournament_id": "t9"}}
TOURNAMENTS = {"t9": {"id": "t9", "account_id": ACC}}


@pytest.fixture
def scripts(finance_db, monkeypatch):
    backfill = importlib.import_module("migrations.backfill_charge_subject")
    reconcile = importlib.import_module("migrations.reconcile_charge_subject")
    for mod in (backfill, reconcile):  # the tournament tables are not in the finance fixture: fake the lookups
        monkeypatch.setattr(mod, "build_resolver",
                            lambda: make_fine_resolver(EVENTS.get, MATCHES.get, TOURNAMENTS.get))
        monkeypatch.setattr(mod, "table_names", lambda: ["PaymentRequest-test"])
    return backfill, reconcile


def _with(item_id, **fields):
    item = put_pr(item_id)
    item.update(fields)
    payment_request_table().put_item(Item=item)


def test_dry_run_writes_nothing(scripts):
    backfill, _ = scripts
    _with("a", tournament_id="ftn_1")
    assert backfill.run(execute=False) == 0
    assert "subject_type" not in get_pr("a")


def test_execute_is_create_only_and_reconcile_is_then_clean(scripts):
    backfill, reconcile = scripts
    _with("a", tournament_id="ftn_1")
    _with("f", category="tournament_fine", reference="ev1")
    _with("o", order_id="o1")
    _with("d", order_id="o2", **subject_attrs("order", "o2"))  # dual-written: untouched
    put_pr("m")
    assert reconcile.run(repair=False) == 1  # missing rows
    assert backfill.run(execute=True) == 0
    assert get_pr("a")["subject_key"] == "finance_tournament#ftn_1"
    assert get_pr("f")["subject_key"] == "tournament#t9"
    assert get_pr("o")["subject_key"] == "order#o1"
    assert get_pr("m")["subject_type"] == "manual"
    assert get_pr("a")["concept"] == "Mensualidad"  # nothing else touched
    assert reconcile.run(repair=False) == 0


def test_repair_fixes_only_the_subject(scripts):
    _, reconcile = scripts
    _with("b", tournament_id="ftn_2", **subject_attrs("finance_tournament", "ftn_1"))
    assert reconcile.run(repair=True) == 0
    row = get_pr("b")
    assert row["subject_key"] == "finance_tournament#ftn_2" and row["tournament_id"] == "ftn_2"


def test_repair_does_not_overwrite_a_concurrent_relink(scripts, monkeypatch, capsys):
    _, reconcile = scripts
    _with("r", tournament_id="ftn_2", **subject_attrs("finance_tournament", "ftn_1"))
    table = payment_request_table()
    original = reconcile.payment_request_table

    class Racy:
        """Delegates to the real table; after the consistent re-read a relink lands before the write."""

        def __getattr__(self, name):
            return getattr(table, name)

        def get_item(self, **kw):
            resp = table.get_item(**kw)
            if kw.get("ConsistentRead"):
                table.update_item(Key={"id": "r"}, UpdateExpression="SET tournament_id = :t, subject_id = :t, "
                                  "subject_key = :k", ExpressionAttributeValues={
                                      ":t": "ftn_3", ":k": "finance_tournament#ftn_3"})
            return resp

    monkeypatch.setattr(reconcile, "payment_request_table", lambda: Racy())
    assert reconcile.run(repair=True) == 1  # reported, not clean
    assert "NOT WRITTEN" in capsys.readouterr().out
    row = get_pr("r")
    assert row["tournament_id"] == "ftn_3"
    assert row["subject_key"] == "finance_tournament#ftn_3"  # the concurrent relink survived
    monkeypatch.setattr(reconcile, "payment_request_table", original)


def test_repair_writes_manual_for_an_unresolvable_missing_fine(scripts):
    _, reconcile = scripts
    _with("g", category="tournament_fine", reference="ev_gone")
    assert reconcile.run(repair=True) == 0
    assert get_pr("g")["subject_type"] == "manual"
