"""Finance tournaments (Finanzas > Torneos): CRUD, validations, tenant, permissions, revision lock, delete guard,
idempotent charges and the expected-vs-real summary. Real DynamoDB semantics through moto (`finance_db`)."""
from decimal import Decimal

import pytest

from api.schemas.finance_tournaments import (CreateFinanceTournament, FinanceTournamentChargesIn,
                                             UpdateFinanceTournament)
from core.charge_subject import subject_attrs
from repositories.ddb_session import payment_request_table
from services.bank_account_service import FinanceError
from services.finance_tournament_service import charge_id, compute_summary
from tests.finance.finance_tournament_support import (TRN, build_tournament_client, daniel_body, daniel_lines,
                                                      get_tournament, make_tournament_service, put_tournament)
from tests.finance.installments_support import PAYEE, FakeNotifier
from tests.finance.installments_support import put_pr as _put_pr
from tests.finance.test_expenses_support import ACC, FOREIGN_WS, WS, build_env, make_expense


def put_pr(item_id, *, tournament_id=None, user_id=PAYEE, **kwargs):
    """A stored payment request, optionally linked to a finance tournament as the app links it (`tournament_id` and
    the finance_tournament subject the charge list reads)."""
    item = _put_pr(item_id, user=user_id, **kwargs)
    if tournament_id:
        item["tournament_id"] = tournament_id
        item.update(subject_attrs("finance_tournament", tournament_id))
        payment_request_table().put_item(Item=item)
    return item


@pytest.fixture
def notifier():
    return FakeNotifier()


@pytest.fixture
def svc(finance_db, notifier):
    return make_tournament_service(notifier=notifier)


def create(svc, **overrides):
    return svc.create_tournament(CreateFinanceTournament(**daniel_body(**overrides)), ACC, "u1")


def update(svc, tournament_id, **fields):
    return svc.update_tournament(tournament_id, UpdateFinanceTournament(**fields), ACC, "u2")


def charges(svc, user_ids, tournament_id=TRN, due="2026-12-15", **kwargs):
    body = FinanceTournamentChargesIn(user_ids=user_ids, due_date=due, **kwargs)
    return svc.create_charges(tournament_id, body, ACC, "u1")


def stored_charges(tournament_id=TRN):
    rows = payment_request_table().scan()["Items"]
    return sorted((r for r in rows if r.get("tournament_id") == tournament_id), key=lambda r: r["user_id"])


def expense_env(svc):
    env = build_env()
    env.expenses.tournaments = svc.tournaments
    return env


# ── CRUD ───────────────────────────────────────────────────────────────────────

def test_create_stores_decimal_money_and_stable_line_ids(svc):
    out = create(svc, start_date="2026-12-01", end_date="2026-12-20", notes="  Copa de verano ")
    assert out["id"].startswith("ftn_") and out["status"] == "planeado" and out["revision"] == 1
    assert out["currency"] == "COP" and out["workspace_id"] == WS and out["notes"] == "Copa de verano"
    assert [line["id"][:4] for line in out["lines"]] == ["ftl_"] * 3
    stored = get_tournament(out["id"])
    assert stored["account_id"] == ACC and stored["price_per_player"] == Decimal("200000.00")
    assert stored["lines"][2] == {"id": out["lines"][2]["id"], "name": "Uniformes", "category": "Indumentaria",
                                  "amount": Decimal("50000.00"), "per_player": True}
    assert svc.get_tournament(out["id"], ACC)["lines"] == out["lines"]


def test_create_minimal_tournament_without_category_or_dates(svc):
    out = svc.create_tournament(CreateFinanceTournament(name="Amistoso"), ACC, "u1")
    assert out["expected_players"] == 0 and out["price_per_player"] == 0 and out["lines"] == []
    assert out["workspace_id"] is None and out["start_date"] is None
    assert "workspace_id" not in get_tournament(out["id"])


@pytest.mark.parametrize("overrides, fragment", [
    ({"name": "   "}, "name cannot be blank"),
    ({"status": "abierto"}, "status must be one of"),
    ({"expected_players": -1}, "expected_players"),
    ({"expected_players": 10001}, "expected_players"),
    ({"price_per_player": -5}, "price_per_player"),
    ({"price_per_player": "10.123"}, "at most 2 decimals"),
    ({"workspace_id": FOREIGN_WS}, "workspace_id"),  # a category of another club
    ({"start_date": "2026-12-20", "end_date": "2026-12-01"}, "end_date cannot be before"),
    ({"start_date": "20-12-2026"}, "start_date"),
    ({"lines": [{"name": "X", "category": "Torneos", "amount": 0}]}, "lines[0].amount"),
    ({"lines": [{"name": "X", "category": "Torneos", "amount": "1.005"}]}, "at most 2 decimals"),
    ({"lines": [{"name": " ", "category": "Torneos", "amount": 1}]}, "lines[0].name"),
    ({"lines": [{"name": "X", "category": "Comida", "amount": 1}]}, "lines[0].category"),
    ({"lines": [{"id": "ftl_invented", "name": "X", "category": "Torneos", "amount": 1}]}, "not a line"),
])
def test_create_validations_are_422_and_write_nothing(svc, overrides, fragment):
    with pytest.raises(FinanceError) as err:
        create(svc, **overrides)
    assert err.value.status_code == 422 and fragment in err.value.detail
    assert svc.list_tournaments(ACC) == []


def test_price_zero_is_allowed(svc):
    assert create(svc, price_per_player=0)["price_per_player"] == 0


def test_update_keeps_absent_fields_and_line_ids(svc):
    out = create(svc)
    lines = out["lines"]
    edited = update(svc, out["id"], revision=1, expected_players=25, status="en_curso",
                    lines=[{**lines[0], "amount": 5500000}, {"name": "Arbitraje", "category": "Arbitraje",
                                                              "amount": 300000}])
    assert edited["revision"] == 2 and edited["name"] == "Lichi Cup" and edited["price_per_player"] == 200000
    assert edited["expected_players"] == 25 and edited["status"] == "en_curso"
    assert edited["lines"][0]["id"] == lines[0]["id"] and edited["lines"][0]["amount"] == 5500000
    assert edited["lines"][1]["id"] not in {line["id"] for line in lines}
    assert get_tournament(out["id"])["updated_by"] == "u2"
    cleared = update(svc, out["id"], revision=2, workspace_id=None, start_date="", notes="")
    assert cleared["workspace_id"] is None and "workspace_id" not in get_tournament(out["id"])


def test_update_with_stale_revision_is_409_and_keeps_the_other_admins_save(svc):
    out = create(svc)
    update(svc, out["id"], revision=1, price_per_player=210000)
    with pytest.raises(FinanceError) as err:
        update(svc, out["id"], revision=1, price_per_player=190000)
    assert err.value.status_code == 409
    assert get_tournament(out["id"])["price_per_player"] == Decimal("210000.00")


def test_update_that_loses_the_race_after_reading_is_409(svc, monkeypatch):
    """Read revision 1, another admin commits revision 2, then our conditional put must fail."""
    out = create(svc)
    real_replace = svc.tournaments.replace

    def rival_then_replace(item, *, expected_revision):
        stored = get_tournament(out["id"])
        real_replace({**stored, "name": "Rival", "revision": 2}, expected_revision=1)
        return real_replace(item, expected_revision=expected_revision)

    monkeypatch.setattr(svc.tournaments, "replace", rival_then_replace)
    with pytest.raises(FinanceError) as err:
        update(svc, out["id"], revision=1, name="Mío")
    assert err.value.status_code == 409 and get_tournament(out["id"])["name"] == "Rival"


def test_update_validations(svc):
    out = create(svc)
    for fields in ({"name": ""}, {"end_date": "2020-01-01", "start_date": "2026-01-01"},
                   {"lines": [{"id": "ftl_nope", "name": "X", "category": "Torneos", "amount": 1}]},
                   {"lines": [{"id": out["lines"][0]["id"], "name": "A", "category": "Torneos", "amount": 1},
                              {"id": out["lines"][0]["id"], "name": "B", "category": "Torneos", "amount": 1}]}):
        with pytest.raises(FinanceError) as err:
            update(svc, out["id"], revision=1, **fields)
        assert err.value.status_code == 422
    assert get_tournament(out["id"])["revision"] == 1


def test_list_is_club_wide_with_totals_and_workspace_filter(svc):
    put_tournament(lines=[{"id": "ftl_a", "name": "Inscripción", "category": "Torneos",
                           "amount": Decimal("5000000"), "per_player": False}])
    put_tournament("ftn_other_ws", workspace="ws2", name="Otra")
    put_tournament("ftn_foreign", account="acc2", workspace=FOREIGN_WS)
    put_pr("pr_paid", status="paid", total="200000", tournament_id=TRN)
    put_pr("pr_canceled", status="canceled", total="200000", tournament_id=TRN)
    env = expense_env(svc)
    make_expense(env, total=1000000, tournament_id=TRN, tournament_line_id="ftl_a")
    items = svc.list_tournaments(ACC)
    assert {i["id"] for i in items} == {TRN, "ftn_other_ws"}
    totals = next(i for i in items if i["id"] == TRN)["totals"]
    assert totals["expected_income"] == 6000000 and totals["costs"] == 5000000 and totals["expected_profit"] == 1000000
    assert totals["collected"] == 200000 and totals["billed"] == 200000 and totals["spent"] == 1000000
    assert totals["real_profit"] == -800000 and totals["charges_count"] == 1 and totals["expenses_count"] == 1
    assert [i["id"] for i in svc.list_tournaments(ACC, "ws2")] == ["ftn_other_ws"]


def test_list_follows_pagination(svc):
    for i in range(7):
        put_tournament(f"ftn_{i}")
    svc.tournaments.page_limit = 2
    assert len(svc.list_tournaments(ACC)) == 7


# ── tenant ─────────────────────────────────────────────────────────────────────

def test_another_clubs_tournament_is_404_everywhere(svc):
    put_tournament("ftn_foreign", account="acc2", workspace=FOREIGN_WS)
    calls = [
        lambda: svc.get_tournament("ftn_foreign", ACC),
        lambda: svc.summary("ftn_foreign", ACC),
        lambda: update(svc, "ftn_foreign", revision=1, name="Mío"),
        lambda: svc.delete_tournament("ftn_foreign", ACC),
        lambda: charges(svc, ["p0"], tournament_id="ftn_foreign"),
    ]
    for call in calls:
        with pytest.raises(FinanceError) as err:
            call()
        assert err.value.status_code == 404
    assert get_tournament("ftn_foreign")["name"] == "Lichi Cup"
    assert stored_charges("ftn_foreign") == []


# ── delete ─────────────────────────────────────────────────────────────────────

def test_delete_without_movements(svc):
    out = create(svc)
    svc.delete_tournament(out["id"], ACC)
    assert get_tournament(out["id"]) is None


def test_delete_with_a_charge_is_409_even_if_canceled(svc):
    put_tournament()
    put_pr("pr_canceled", status="canceled", tournament_id=TRN)
    with pytest.raises(FinanceError) as err:
        svc.delete_tournament(TRN, ACC)
    assert err.value.status_code == 409 and "Close it instead" in err.value.detail
    assert get_tournament(TRN) is not None


def test_delete_with_an_expense_is_409(svc):
    put_tournament()
    make_expense(expense_env(svc), tournament_id=TRN)
    with pytest.raises(FinanceError) as err:
        svc.delete_tournament(TRN, ACC)
    assert err.value.status_code == 409 and get_tournament(TRN) is not None


# ── summary: Daniel's example ──────────────────────────────────────────────────

def test_summary_with_daniels_example(svc):
    out = create(svc)
    summary = svc.summary(out["id"], ACC)
    expected = summary["expected"]
    assert summary["expected_players"] == 30 and summary["price_per_player"] == 200000
    assert summary["currency"] == "COP" and summary["status"] == "planeado"
    assert expected["income"] == 6000000
    assert [line["expected_total"] for line in expected["lines"]] == [5000000, 1000000, 1500000]
    assert expected["costs"] == 7500000
    assert expected["profit"] == -1500000
    assert expected["break_even_price"] == 250000
    real = summary["real"]
    assert real["collected"] == 0 and real["spent"] == 0 and real["profit"] == 0 and real["charges_count"] == 0


def test_break_even_rounds_up_and_is_null_without_players(svc):
    out = create(svc, expected_players=3, lines=[{"name": "Inscripción", "category": "Torneos", "amount": 1000000}])
    assert svc.summary(out["id"], ACC)["expected"]["break_even_price"] == 333334  # 333,333.33 -> rounded up
    empty = create(svc, expected_players=0)
    summary = svc.summary(empty["id"], ACC)
    assert summary["expected"]["break_even_price"] is None and summary["expected"]["income"] == 0
    assert summary["expected"]["costs"] == 6000000  # per-player lines cost nothing without players


def test_summary_real_side(svc):
    out = create(svc)
    tid = out["id"]
    inscripcion, dt, _ = (line["id"] for line in out["lines"])
    put_pr("pr_paid", status="paid", total="200000", tournament_id=tid)  # legacy paid row: counts in full
    put_pr("pr_partial", status="partial", total="200000", paid="50000", tournament_id=tid)
    put_pr("pr_pending", status="pending", total="200000", tournament_id=tid)
    put_pr("pr_canceled", status="canceled", total="200000", paid="0", tournament_id=tid)
    put_pr("pr_other", status="paid", total="999999")  # not linked
    env = expense_env(svc)
    make_expense(env, total=5000000, tournament_id=tid, tournament_line_id=inscripcion)
    make_expense(env, total=400000, tournament_id=tid, tournament_line_id=dt)
    make_expense(env, total=80000, tournament_id=tid)  # without line
    rejected = make_expense(env, total=777777, tournament_id=tid, tournament_line_id=dt)
    env.expenses.reject(rejected["id"], "duplicado", WS, ACC, "u2")
    real = svc.summary(tid, ACC)["real"]
    assert real["charges_count"] == 3 and real["paid_full_charges"] == 1
    assert real["billed"] == 600000 and real["collected"] == 250000 and real["pending"] == 350000
    assert real["spent"] == 5480000 and real["unassigned_spent"] == 80000 and real["expenses_count"] == 3
    assert real["profit"] == 250000 - 5480000
    lines = {line["id"]: line for line in svc.summary(tid, ACC)["expected"]["lines"]}
    assert lines[inscripcion]["spent"] == 5000000 and lines[inscripcion]["remaining"] == 0
    assert lines[dt]["spent"] == 400000 and lines[dt]["remaining"] == 600000


def test_compute_summary_is_exact_with_decimals():
    tournament = {"expected_players": 3, "price_per_player": Decimal("0.10"),
                  "lines": [{"id": "a", "amount": Decimal("0.10")}, {"id": "b", "amount": Decimal("0.20")}]}
    out = compute_summary(tournament, [], [])
    assert out["expected"]["costs"] == Decimal("0.30") and out["expected"]["profit"] == Decimal("0.00")


# ── charges ────────────────────────────────────────────────────────────────────

def test_charges_create_one_request_per_user_with_the_tournament_link(svc, notifier):
    put_tournament(name="Lichi Cup")
    result = charges(svc, ["p0", "p1", "p2"], allow_installments=True, max_installments=2)
    assert [c["user_id"] for c in result["created"]] == ["p0", "p1", "p2"]
    assert result["skipped"] == [] and result["errors"] == []
    rows = stored_charges()
    assert [r["id"] for r in rows] == [charge_id(ACC, TRN, f"p{i}", 0) for i in range(3)]
    first = rows[0]
    assert first["user_price"] == Decimal("200000") and first["concept"] == "Torneo Lichi Cup"
    assert first["category"] == "Torneos" and first["user_group"] == WS
    assert first["allow_installments"] is True and first["max_installments"] == 2
    assert first["due_date"].startswith("2026-12-15")
    assert [n["concept"] for n in notifier.created] == ["Torneo Lichi Cup"] * 3


def test_charges_store_the_players_name_not_the_email(svc):
    """The users table keeps the name in `user_name`: reading `name` from the raw row filed every charge under
    the player's email, so Pagos Totales showed name on some charges and email on others for the same person."""
    put_tournament()
    charges(svc, ["p0"])
    payer = stored_charges()[0]["payment_request_to"]
    assert payer == {"id": "p0", "name": "Jugador p0", "email": "p0@example.com"}


def test_charges_fall_back_to_the_email_when_the_user_has_no_name(finance_db):
    class NamelessUsers:
        def get(self, user_id, account_id):
            return {"id": user_id, "email": f"{user_id}@example.com"}

    svc = make_tournament_service(users=NamelessUsers())
    put_tournament()
    charges(svc, ["p0"])
    assert stored_charges()[0]["payment_request_to"]["name"] == "p0@example.com"


def test_charges_are_idempotent_per_tournament_and_user(svc):
    put_tournament()
    charges(svc, ["p0", "p1"])
    again = charges(svc, ["p1", "p2", "p2", " "])
    assert [c["user_id"] for c in again["created"]] == ["p2"]
    assert again["skipped"] == [{"user_id": "p1", "name": None, "reason": "already_charged"}]
    assert len(stored_charges()) == 3


def test_a_charge_lost_to_a_concurrent_call_is_skipped_not_duplicated(svc, monkeypatch):
    """Both calls read "no charges"; the rival writes p0's deterministic id first; ours must skip p0."""
    put_tournament()
    payments = svc.payment_requests
    real_bulk = payments.bulk_create
    raced = {"done": False}

    def rival_first(bulk, account_id, *, item_id=None):
        if not raced["done"]:
            raced["done"] = True
            real_bulk(bulk, account_id, item_id=item_id)  # the other admin's request wins the id
        return real_bulk(bulk, account_id, item_id=item_id)

    monkeypatch.setattr(payments, "bulk_create", rival_first)
    result = charges(svc, ["p0"])
    assert result["created"] == [] and result["skipped"][0]["reason"] == "already_charged"
    assert len(stored_charges()) == 1


def test_unexpected_charge_errors_do_not_leak_internals_but_rule_errors_do(svc, monkeypatch):
    """A row that fails for a non-HTTP reason (boto3...) answers a generic text; the rest of the rows go on."""
    put_tournament()
    payments = svc.payment_requests
    real_bulk = payments.bulk_create

    def flaky(bulk, account_id, *, item_id=None):
        if bulk.paymentRequestTo[0]["id"] == "p0":
            raise RuntimeError("arn:aws:dynamodb:us-west-2:123456789012:table/Secret-Table exploded")
        return real_bulk(bulk, account_id, item_id=item_id)

    monkeypatch.setattr(payments, "bulk_create", flaky)
    result = charges(svc, ["p0", "p1"])
    assert [c["user_id"] for c in result["created"]] == ["p1"]
    assert result["errors"] == [{"user_id": "p0", "name": result["errors"][0]["name"],
                                 "error": "The charge could not be created"}]
    assert "arn:aws" not in str(result)


def test_a_canceled_charge_can_be_charged_again_with_the_next_id(svc):
    put_tournament()
    put_pr(charge_id(ACC, TRN, "p0", 0), status="canceled", tournament_id=TRN, user_id="p0")
    result = charges(svc, ["p0"])
    assert result["created"][0]["payment_request_id"] == charge_id(ACC, TRN, "p0", 1)


def test_charges_skip_non_members_and_missing_users(svc):
    put_tournament()
    result = charges(svc, ["p0", "intruder", "left", "gone", "nobody"])
    assert [c["user_id"] for c in result["created"]] == ["p0"]
    assert {(s["user_id"], s["reason"]) for s in result["skipped"]} == {
        ("intruder", "not_member"), ("left", "not_member"), ("nobody", "not_member"),
        ("gone", "user_not_found")}
    assert [r["user_id"] for r in stored_charges()] == ["p0"]


def test_charges_workspace_body_overrides_and_must_be_of_the_club(svc):
    put_tournament(workspace=None)
    with pytest.raises(FinanceError) as err:  # no category anywhere
        charges(svc, ["p0"])
    assert err.value.status_code == 422
    with pytest.raises(FinanceError):
        charges(svc, ["p0"], workspace_id=FOREIGN_WS)
    result = charges(svc, ["p0"], workspace_id="ws2")
    assert result["created"] and stored_charges()[0]["user_group"] == "ws2"


@pytest.mark.parametrize("setup, kwargs, status", [
    ({"price": "0"}, {}, 422),
    ({"status": "cerrado"}, {}, 409),
    ({}, {"due": "15/12/2026"}, 422),
    ({}, {"allow_installments": True, "max_installments": 1}, 422),
])
def test_charges_rejections_write_nothing(svc, setup, kwargs, status):
    put_tournament(**setup)
    with pytest.raises(Exception) as err:
        charges(svc, ["p0"], **kwargs)
    assert err.value.status_code == status
    assert stored_charges() == []


def test_charges_feed_the_summary(svc):
    put_tournament()
    charges(svc, ["p0", "p1"])
    real = svc.summary(TRN, ACC)["real"]
    assert real["charges_count"] == 2 and real["billed"] == 400000 and real["pending"] == 400000


# ── HTTP: permissions and wire ─────────────────────────────────────────────────

def test_http_crud_roundtrip(svc):
    client = build_tournament_client(svc)
    created = client.post("/finance-tournaments", json=daniel_body())
    assert created.status_code == 201
    tid = created.json()["id"]
    assert client.get("/finance-tournaments").json()[0]["totals"]["expected_profit"] == -1500000
    assert client.get(f"/finance-tournaments/{tid}/summary").json()["expected"]["break_even_price"] == 250000
    put = client.put(f"/finance-tournaments/{tid}", json={"revision": 1, "status": "en_curso"})
    assert put.status_code == 200 and put.json()["revision"] == 2
    assert client.put(f"/finance-tournaments/{tid}", json={"revision": 1, "name": "x"}).status_code == 409
    assert client.put(f"/finance-tournaments/{tid}", json={"name": "x"}).status_code == 422  # revision required
    charged = client.post(f"/finance-tournaments/{tid}/charges",
                          json={"user_ids": ["p0"], "due_date": "2026-12-15", "maxInstallments": None})
    assert charged.status_code == 200 and len(charged.json()["created"]) == 1
    assert client.delete(f"/finance-tournaments/{tid}").status_code == 409
    other = client.post("/finance-tournaments", json={"name": "Borrar"}).json()["id"]
    assert client.delete(f"/finance-tournaments/{other}").status_code == 204
    assert client.get(f"/finance-tournaments/{other}").status_code == 404


def test_http_too_many_lines_and_bad_types_are_422(svc):
    client = build_tournament_client(svc)
    line = {"name": "X", "category": "Torneos", "amount": 1}
    assert client.post("/finance-tournaments", json={"name": "A", "lines": [line] * 51}).status_code == 422
    assert client.post("/finance-tournaments", json={"name": "A", "expected_players": 2.5}).status_code == 422
    assert client.post("/finance-tournaments", json={"name": "A", "price_per_player": True}).status_code == 422


def test_admin_of_another_category_manages_and_non_admin_is_403(svc):
    put_tournament()
    assert build_tournament_client(svc, workspace_roles={"ws2": "admin"}).get(
        f"/finance-tournaments/{TRN}").status_code == 200
    player = build_tournament_client(svc, workspace_roles={WS: "user"})
    for method, path, body in [("get", "/finance-tournaments", None), ("post", "/finance-tournaments", daniel_body()),
                               ("get", f"/finance-tournaments/{TRN}", None),
                               ("put", f"/finance-tournaments/{TRN}", {"revision": 1, "name": "x"}),
                               ("delete", f"/finance-tournaments/{TRN}", None),
                               ("get", f"/finance-tournaments/{TRN}/summary", None),
                               ("post", f"/finance-tournaments/{TRN}/charges",
                                {"user_ids": ["p0"], "due_date": "2026-12-15"})]:
        kwargs = {"json": body} if body is not None else {}
        assert getattr(player, method)(path, **kwargs).status_code == 403, (method, path)
    assert get_tournament(TRN)["name"] == "Lichi Cup" and stored_charges() == []


def test_tournament_accounts_have_no_finance_tournaments(svc):
    client = build_tournament_client(svc, club=False)
    assert client.get("/finance-tournaments").status_code == 403


def test_missing_table_env_var_answers_503(monkeypatch):
    from fastapi import HTTPException

    import di

    monkeypatch.delenv("FINANCE_TOURNAMENT_TABLE_NAME", raising=False)
    with pytest.raises(HTTPException) as err:
        di.get_finance_tournament_service()
    assert err.value.status_code == 503 and "FINANCE_TOURNAMENT_TABLE_NAME" in err.value.detail


def test_daniel_lines_helper_matches_the_example():
    assert sum(line["amount"] * (30 if line.get("per_player") else 1) for line in daniel_lines()) == 7500000
