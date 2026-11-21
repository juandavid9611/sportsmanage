"""POST /club-tournaments/{id}/budget/charges (idempotent) and GET /club-tournaments/{id}/budget/summary."""
from decimal import Decimal

import pytest

from api.schemas.club_tournament_budget import TournamentBudgetIn, TournamentChargesIn
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.ddb_session import payment_request_table
from repositories.expense_repo_ddb import ExpenseRepo
from services.bank_account_service import FinanceError
from services.club_tournament_budget_service import charge_id
from tests.finance.installments_support import FakeNotifier, make_service, put_pr
from tests.finance.test_expenses_support import ACC, FOREIGN_WS, WS, build_env, make_expense
from tests.finance.tournament_budget_support import (TRN, build_budget_client, daniel_body, make_budget_service,
                                                     put_roster, put_tournament)


class FakeUsers:
    """UserRepo.get contract; `missing` ids do not exist any more."""

    def __init__(self, missing=()):
        self.missing = set(missing)

    def get(self, user_id, account_id):
        if user_id in self.missing:
            return None
        return {"id": user_id, "name": f"Jugador {user_id}", "email": f"{user_id}@example.com"}


@pytest.fixture
def notifier():
    return FakeNotifier()


@pytest.fixture
def svc(finance_db, notifier):
    payments = make_service(notifier=notifier)
    payments.tournaments = ClubTournamentRepo()
    return make_budget_service(payment_requests=payments, expenses=ExpenseRepo(), users=FakeUsers(missing={"gone"}))


def set_budget(svc, **overrides):
    return svc.put_budget(TRN, TournamentBudgetIn(**daniel_body(**overrides)), ACC, "u1")


def charges(svc, due="2026-12-15", **kwargs):
    return svc.create_charges(TRN, TournamentChargesIn(due_date=due, **kwargs), ACC, "u1")


def stored_charges():
    rows = payment_request_table().scan()["Items"]
    return sorted((r for r in rows if r.get("tournament_id") == TRN), key=lambda r: r["user_id"])


# ── summary: Daniel's example ──────────────────────────────────────────────────

def test_summary_with_daniels_example(svc):
    put_tournament()
    put_roster(30)
    set_budget(svc)
    summary = svc.summary(TRN, ACC)
    expected = summary["expected"]
    assert summary["players"] == 30 and summary["price_per_player"] == 200000 and summary["currency"] == "COP"
    assert expected["income"] == 6000000
    assert [line["expected_total"] for line in expected["lines"]] == [5000000, 1000000, 1500000]
    assert expected["costs"] == 7500000
    assert expected["profit"] == -1500000
    assert expected["break_even_price"] == 250000
    real = summary["real"]
    assert real["collected"] == 0 and real["spent"] == 0 and real["profit"] == 0 and real["charged_players"] == 0


def test_break_even_rounds_up_and_handles_no_players(svc):
    put_tournament()
    put_roster(3)
    set_budget(svc, lines=[{"name": "Inscripción", "category": "Torneos", "amount": 1000000}])
    assert svc.summary(TRN, ACC)["expected"]["break_even_price"] == 333334  # 333,333.33 -> rounded up
    put_tournament("empty")
    svc.put_budget("empty", TournamentBudgetIn(**daniel_body()), ACC, "u1")
    empty = svc.summary("empty", ACC)
    assert empty["players"] == 0 and empty["expected"]["break_even_price"] is None
    assert empty["expected"]["costs"] == 6000000  # per-player lines cost nothing without players


def test_summary_of_a_tournament_without_budget(svc):
    put_tournament()
    put_roster(2)
    summary = svc.summary(TRN, ACC)
    assert summary["configured"] is False and summary["expected"]["income"] == 0
    assert summary["expected"]["lines"] == [] and summary["expected"]["break_even_price"] == 0


# ── charges ────────────────────────────────────────────────────────────────────

def test_charges_one_request_per_rostered_user(svc, notifier):
    put_tournament()
    put_roster(3, n_guests=1)
    put_roster(1, prefix="gone")  # roster entry whose user was deleted -> user id "gone0"
    svc.users.missing = {"gone0"}
    set_budget(svc)
    out = charges(svc, allow_installments=True, max_installments=3)
    assert [c["user_id"] for c in out["created"]] == ["p0", "p1", "p2"]
    assert sorted((s["reason"], s["user_id"]) for s in out["skipped"]) == [("no_user", None),
                                                                           ("user_not_found", "gone0")]
    assert out["errors"] == []
    rows = stored_charges()
    assert [r["user_id"] for r in rows] == ["p0", "p1", "p2"]
    row = rows[0]
    assert row["user_price"] == Decimal("200000") and row["paid_amount"] == Decimal("0")
    assert row["concept"] == "Torneo Lichi Cup" and row["category"] == "Torneos" and row["user_group"] == WS
    assert row["due_date"] == "2026-12-15T23:59:59" and row["payment_status"] == "pending"
    assert row["allow_installments"] is True and row["max_installments"] == 3
    assert row["id"] == charge_id(ACC, TRN, "p0", 0)
    assert row["payment_request_to"]["email"] == "p0@example.com"
    assert len(notifier.created) == 3  # same notification as POST /payment_requests


def test_charges_are_idempotent(svc, notifier):
    put_tournament()
    put_roster(3)
    set_budget(svc)
    charges(svc)
    again = charges(svc)
    assert again["created"] == [] and again["errors"] == []
    assert [s["reason"] for s in again["skipped"]] == ["already_charged"] * 3
    assert len(stored_charges()) == 3 and len(notifier.created) == 3
    put_roster(1, prefix="new")  # a player joins later: only they are charged
    later = charges(svc)
    assert [c["user_id"] for c in later["created"]] == ["new0"] and len(stored_charges()) == 4


def test_a_charge_created_by_hand_for_the_tournament_counts_as_charged(svc):
    put_tournament()
    put_roster(2)
    set_budget(svc)
    put_pr("manual", user="p0", total="150000")
    payment_request_table().update_item(Key={"id": "manual"}, UpdateExpression="SET tournament_id = :t",
                                        ExpressionAttributeValues={":t": TRN})
    out = charges(svc)
    assert [c["user_id"] for c in out["created"]] == ["p1"]
    assert [(s["user_id"], s["reason"]) for s in out["skipped"]] == [("p0", "already_charged")]


def test_a_canceled_charge_can_be_charged_again(svc):
    put_tournament()
    put_roster(1)
    set_budget(svc)
    first = charges(svc)["created"][0]["payment_request_id"]
    payment_request_table().update_item(Key={"id": first}, UpdateExpression="SET payment_status = :c",
                                        ExpressionAttributeValues={":c": "canceled"})
    second = charges(svc)["created"]
    assert len(second) == 1 and second[0]["payment_request_id"] == charge_id(ACC, TRN, "p0", 1) != first
    assert charges(svc)["created"] == []


def test_charge_that_lost_the_race_is_skipped_and_written_once(svc, notifier, monkeypatch):
    """Deterministic interleaving: our listing is stale (taken before another admin's call committed), so we try to
    create every charge again. The deterministic id + conditional put make them `already_charged`."""
    put_tournament()
    put_roster(3)
    set_budget(svc)
    charges(svc)  # the rival call, committed
    monkeypatch.setattr(svc.payment_requests, "tournament_charges", lambda account_id, tournament_id: [])
    out = charges(svc)
    assert out["created"] == [] and [s["reason"] for s in out["skipped"]] == ["already_charged"] * 3
    assert len(stored_charges()) == 3 and len(notifier.created) == 3


def test_reread_after_a_lost_put_is_consistent(svc, monkeypatch):
    put_tournament()
    put_roster(1)
    set_budget(svc)
    charges(svc)
    monkeypatch.setattr(svc.payment_requests, "tournament_charges", lambda account_id, tournament_id: [])
    seen = []
    real_get = svc.payment_requests.repo.get

    def spy(item_id, account_id, *, consistent=False):
        seen.append(consistent)
        return real_get(item_id, account_id, consistent=consistent)

    monkeypatch.setattr(svc.payment_requests.repo, "get", spy)
    charges(svc)
    assert seen == [True]


@pytest.mark.parametrize("setup, kwargs, status", [
    ("none", {}, 422),  # no budget yet
    ("free", {}, 422),  # price per player 0: nothing to charge
    ("ok", {"due": "15/12/2026"}, 422),
    ("ok", {"allow_installments": True}, 422),  # needs max_installments >= 2
    ("ok", {"allow_installments": True, "max_installments": 1}, 422),
])
def test_charges_validation_writes_nothing(svc, setup, kwargs, status):
    put_tournament()
    put_roster(2)
    if setup == "ok":
        set_budget(svc)
    elif setup == "free":
        set_budget(svc, price_per_player=0)
    with pytest.raises(Exception) as err:
        charges(svc, **kwargs)
    assert err.value.status_code == status
    assert stored_charges() == []


def test_charges_of_another_club_tournament_is_404(svc):
    put_tournament("foreign", account="acc2", workspace=FOREIGN_WS)
    with pytest.raises(FinanceError) as err:
        svc.create_charges("foreign", TournamentChargesIn(due_date="2026-12-15"), ACC, "u1")
    assert err.value.status_code == 404
    with pytest.raises(FinanceError):
        svc.summary("foreign", ACC)


# ── summary: real numbers ──────────────────────────────────────────────────────

def test_summary_real_numbers(svc):
    put_tournament()
    put_roster(4)
    budget = set_budget(svc)
    ids = {line["name"]: line["id"] for line in budget["lines"]}
    created = {c["user_id"]: c["payment_request_id"] for c in charges(svc)["created"]}
    table = payment_request_table()

    def pay(user, amount, status):
        table.update_item(Key={"id": created[user]}, UpdateExpression="SET paid_amount = :p, payment_status = :s",
                          ExpressionAttributeValues={":p": Decimal(amount), ":s": status})

    pay("p0", "200000", "paid")
    pay("p1", "200000", "paid")
    pay("p2", "50000.50", "partial")
    table.update_item(Key={"id": created["p3"]}, UpdateExpression="SET payment_status = :s",
                      ExpressionAttributeValues={":s": "canceled"})  # canceled: neither billed nor pending
    put_pr("legacy_paid", user="p3", total="200000", status="paid")  # legacy row: paid without paid_amount
    table.update_item(Key={"id": "legacy_paid"}, UpdateExpression="SET tournament_id = :t",
                      ExpressionAttributeValues={":t": TRN})
    put_pr("other_tournament", user="p0", total="999")

    env = build_env()
    env.expenses.tournaments = ClubTournamentRepo()
    make_expense(env, total=5000000, tournament_id=TRN, tournament_line_id=ids["Inscripción"])
    make_expense(env, total="400000.25", tournament_id=TRN, tournament_line_id=ids["DT"])
    rejected = make_expense(env, total=999999, tournament_id=TRN, tournament_line_id=ids["DT"])
    env.expenses.reject(rejected["id"], "duplicado", WS, ACC, "u2")
    make_expense(env, total=120000, tournament_id=TRN)  # no line: unassigned
    make_expense(env, total=777)  # not of this tournament

    real = svc.summary(TRN, ACC)["real"]
    assert real["billed"] == 800000  # 3 live charges + the legacy one
    assert real["collected"] == 650000.5
    assert real["pending"] == 149999.5
    assert real["charged_players"] == 4 and real["paid_full_players"] == 3
    assert real["spent"] == 5520000.25 and real["unassigned_spent"] == 120000 and real["expenses_count"] == 3
    assert real["profit"] == 650000.5 - 5520000.25
    lines = {line["name"]: line for line in svc.summary(TRN, ACC)["expected"]["lines"]}
    assert lines["Inscripción"]["spent"] == 5000000 and lines["Inscripción"]["remaining"] == 0
    assert lines["DT"]["spent"] == 400000.25 and lines["DT"]["remaining"] == 599999.75
    assert lines["Uniformes"]["spent"] == 0 and lines["Uniformes"]["expected_total"] == 200000


def test_expense_of_a_line_removed_from_the_budget_becomes_unassigned(svc):
    put_tournament()
    put_roster(1)
    budget = set_budget(svc)
    env = build_env()
    env.expenses.tournaments = ClubTournamentRepo()
    make_expense(env, total=1000, tournament_id=TRN, tournament_line_id=budget["lines"][1]["id"])
    keep = [line for i, line in enumerate(budget["lines"]) if i != 1]
    set_budget(svc, lines=keep, revision=1)
    real = svc.summary(TRN, ACC)["real"]
    assert real["unassigned_spent"] == 1000 and real["spent"] == 1000


# ── router ─────────────────────────────────────────────────────────────────────

def test_router_charges_and_summary(svc):
    put_tournament()
    put_roster(2)
    set_budget(svc)
    client = build_budget_client(svc)
    res = client.post(f"/club-tournaments/{TRN}/budget/charges", json={"due_date": "2026-12-15"})
    assert res.status_code == 200, res.text
    assert len(res.json()["created"]) == 2
    summary = client.get(f"/club-tournaments/{TRN}/budget/summary")
    assert summary.status_code == 200 and summary.json()["real"]["billed"] == 400000
    bad = client.post(f"/club-tournaments/{TRN}/budget/charges", json={"due_date": "2026-12-15",
                                                                       "allow_installments": "yes"})
    assert bad.status_code == 422


@pytest.mark.parametrize("roles", [{WS: "coach"}, {WS: "user"}, {FOREIGN_WS: "admin"}])
def test_router_non_finance_admins_get_403(svc, roles):
    put_tournament()
    put_roster(2)
    set_budget(svc)
    client = build_budget_client(svc, user="u9", workspace_roles=roles)
    assert client.post(f"/club-tournaments/{TRN}/budget/charges", json={"due_date": "2026-12-15"}).status_code == 403
    assert client.get(f"/club-tournaments/{TRN}/budget/summary").status_code == 403
    assert stored_charges() == []
