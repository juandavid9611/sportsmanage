"""GET/PUT /club-tournaments/{id}/budget: the budget lives in the tournament item, finance of the club."""
from decimal import Decimal

import pytest

from tests.finance.test_expenses_support import FOREIGN_WS, OTHER_WS, WS
from tests.finance.tournament_budget_support import (TRN, build_budget_client, daniel_body, get_tournament,
                                                     make_budget_service, put_tournament)


@pytest.fixture
def svc(finance_db):
    return make_budget_service()


@pytest.fixture
def client(svc):
    return build_budget_client(svc)


def test_tournament_without_budget_answers_not_configured(client):
    put_tournament()
    res = client.get(f"/club-tournaments/{TRN}/budget")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["configured"] is False and body["lines"] == [] and body["price_per_player"] is None
    assert body["revision"] == 0 and body["currency"] == "COP" and body["tournament_name"] == "Lichi Cup"


def test_put_stores_decimals_assigns_ids_and_keeps_the_rest_of_the_tournament(client):
    put_tournament(category="Femenino", extra_field="keep me")
    res = client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["configured"] is True and body["revision"] == 1 and body["price_per_player"] == 200000
    assert [line["name"] for line in body["lines"]] == ["Inscripción", "DT", "Uniformes"]
    assert all(line["id"].startswith("tbl_") for line in body["lines"])
    assert body["lines"][2]["per_player"] is True and body["updated_by"] == "u1"

    stored = get_tournament()
    assert stored["budget"]["price_per_player"] == Decimal("200000")
    assert stored["budget"]["lines"][0]["amount"] == Decimal("5000000")
    assert stored["budget"]["currency"] == "COP"
    # update expression on `budget` only: nothing else of the tournament changed
    assert stored["name"] == "Lichi Cup" and stored["category"] == "Femenino" and stored["extra_field"] == "keep me"
    assert stored["updated_at"] == "2026-11-01T00:00:00+00:00"
    assert client.get(f"/club-tournaments/{TRN}/budget").json() == body


def test_line_ids_are_stable_across_edits_and_unknown_ids_are_rejected(client):
    put_tournament()
    first = client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body()).json()
    ids = [line["id"] for line in first["lines"]]
    edited = daniel_body(revision=1, lines=[
        {**first["lines"][0], "amount": "5500000.50"},  # keep id, change amount
        {**first["lines"][2]},                           # drop the coach line
        {"name": "Arbitraje", "category": "Arbitraje", "amount": 300000, "notes": "  8 partidos "},
    ])
    second = client.put(f"/club-tournaments/{TRN}/budget", json=edited)
    assert second.status_code == 200, second.text
    lines = second.json()["lines"]
    assert [line["id"] for line in lines[:2]] == [ids[0], ids[2]]
    assert lines[2]["id"] not in ids and lines[2]["notes"] == "8 partidos"
    assert lines[0]["amount"] == 5500000.5
    assert get_tournament()["budget"]["lines"][0]["amount"] == Decimal("5500000.50")

    invented = daniel_body(lines=[{"id": "tbl_invented", "name": "X", "category": "Otros", "amount": 1}])
    res = client.put(f"/club-tournaments/{TRN}/budget", json=invented)
    assert res.status_code == 422 and "not a line of this budget" in res.json()["detail"]
    repeated = daniel_body(lines=[{**lines[0]}, {**lines[0]}])
    assert client.put(f"/club-tournaments/{TRN}/budget", json=repeated).status_code == 422


@pytest.mark.parametrize("line, fragment", [
    ({"name": "X", "category": "Otros", "amount": 0}, "greater than zero"),
    ({"name": "X", "category": "Otros", "amount": -5}, "negative"),
    ({"name": "X", "category": "Otros", "amount": "10.001"}, "2 decimals"),
    ({"name": "X", "category": "Otros", "amount": "abc"}, "number"),
    ({"name": "   ", "category": "Otros", "amount": 10}, "name cannot be blank"),
    ({"name": "X", "category": "Comida", "amount": 10}, "category must be one of"),
])
def test_line_validation(client, line, fragment):
    put_tournament()
    res = client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(lines=[line]))
    assert res.status_code == 422, res.text
    assert fragment in res.json()["detail"]
    assert "budget" not in get_tournament()


def test_price_validation_and_pydantic_limits(client):
    put_tournament()
    assert client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(price_per_player=-1)).status_code == 422
    assert client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(price_per_player="1.234")).status_code == 422
    assert client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(price_per_player=True)).status_code == 422
    line = {"name": "X", "category": "Otros", "amount": 1}
    assert client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(lines=[line] * 51)).status_code == 422
    flag = {**line, "per_player": "yes"}
    assert client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(lines=[flag])).status_code == 422
    # 50 lines and a free tournament (the club pays everything) are fine
    ok = client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(price_per_player=0, lines=[line] * 50))
    assert ok.status_code == 200 and len(ok.json()["lines"]) == 50


def test_revision_detects_a_concurrent_save(client, svc):
    put_tournament()
    client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body())
    stale = client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(revision=0, price_per_player=1))
    assert stale.status_code == 409
    assert get_tournament()["budget"]["price_per_player"] == Decimal("200000")
    ok = client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body(revision=1, price_per_player=1))
    assert ok.status_code == 200 and ok.json()["revision"] == 2


def test_write_is_guarded_by_the_revision_that_was_read(svc, monkeypatch):
    """Deterministic interleaving: another admin saves between our read and our write => 409, theirs is kept."""
    from api.schemas.club_tournament_budget import TournamentBudgetIn
    from services.club_tournament_budget_service import FinanceError

    put_tournament()
    real_get = svc.tournaments.get
    rival_done = []

    def get_then_rival(tournament_id, account_id):
        item = real_get(tournament_id, account_id)
        if not rival_done:
            rival_done.append(True)
            svc.put_budget(TRN, TournamentBudgetIn(**daniel_body(price_per_player=7)), "acc1", "u2")
        return item

    monkeypatch.setattr(svc.tournaments, "get", get_then_rival)
    with pytest.raises(FinanceError) as err:
        svc.put_budget(TRN, TournamentBudgetIn(**daniel_body()), "acc1", "u1")
    assert err.value.status_code == 409
    stored = get_tournament()["budget"]
    assert stored["price_per_player"] == Decimal("7") and stored["updated_by"] == "u2" and stored["revision"] == 1


def test_other_club_tournament_is_404(client):
    put_tournament("foreign", account="acc2", workspace=FOREIGN_WS)
    assert client.get("/club-tournaments/foreign/budget").status_code == 404
    assert client.put("/club-tournaments/foreign/budget", json=daniel_body()).status_code == 404
    assert "budget" not in get_tournament("foreign")
    assert client.get("/club-tournaments/missing/budget").status_code == 404


def test_admin_of_another_category_manages_it_and_workspace_id_is_ignored(svc):
    put_tournament(workspace=WS)
    other_admin = build_budget_client(svc, user="u9", workspace_roles={OTHER_WS: "admin"})
    res = other_admin.put(f"/club-tournaments/{TRN}/budget", params={"workspace_id": "whatever"}, json=daniel_body())
    assert res.status_code == 200, res.text


@pytest.mark.parametrize("roles, club", [
    ({WS: "coach"}, True),
    ({WS: "user"}, True),
    ({WS: "admin:disabled"}, True),
    ({FOREIGN_WS: "admin"}, True),  # admin of another club
    ({WS: "admin"}, False),  # tournament account
])
def test_non_finance_admins_get_403(svc, roles, club):
    put_tournament()
    client = build_budget_client(svc, user="u9", workspace_roles=roles, club=club)
    assert client.get(f"/club-tournaments/{TRN}/budget").status_code == 403
    assert client.put(f"/club-tournaments/{TRN}/budget", json=daniel_body()).status_code == 403
    assert "budget" not in get_tournament()


def test_list_budgets_returns_every_category_of_the_club(client, svc):
    put_tournament("a", workspace=WS, name="A", created_at="2026-11-01T00:00:00")
    put_tournament("b", workspace=OTHER_WS, name="B", created_at="2026-11-05T00:00:00")
    put_tournament("foreign", account="acc2", workspace=FOREIGN_WS)
    client.put("/club-tournaments/a/budget", json=daniel_body())
    res = client.get("/club-tournament-budgets")
    assert res.status_code == 200, res.text
    rows = res.json()
    assert [r["tournament_id"] for r in rows] == ["b", "a"]
    assert rows[0]["configured"] is False and rows[1]["configured"] is True
    assert [line["name"] for line in rows[1]["lines"]] == ["Inscripción", "DT", "Uniformes"]
    assert [r["tournament_id"] for r in client.get("/club-tournament-budgets", params={"workspace_id": WS}).json()] == ["a"]
    coach = build_budget_client(svc, user="u9", workspace_roles={WS: "coach"})
    assert coach.get("/club-tournament-budgets").status_code == 403
