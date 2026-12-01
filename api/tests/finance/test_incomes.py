"""Incomes (ingresos): money that enters a bank account outside of the payment requests. Stored as movements of type
"income" of the bank account, so the balance includes them; voided incomes stay stored but stop counting."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from api.schemas.incomes import CreateIncome, UpdateIncome, VoidIncome
from repositories.ddb_session import bank_adjustment_table
from services.bank_account_service import FinanceError
from services.income_service import IncomeService, incomes_total
from tests.finance.test_expenses_support import (ACC, FOREIGN_WS, OTHER_WS, WS, FakeWorkspaces, build_env,
                                                 make_adjustment, make_bank)


@pytest.fixture
def env(finance_db):
    env = build_env()
    env.incomes = IncomeService(env.adjustment_repo, env.bank_repo, FakeWorkspaces())
    return env


def income(env, bank_id, amount=500000, *, acct=ACC, **overrides):
    data = dict(date="2026-11-20", amount=amount, bank_account_id=bank_id, category="Patrocinio",
                detail="Patrocinio Tienda Deportiva")
    data.update(overrides)
    return env.incomes.create_income(CreateIncome(**data), acct, "u1")


def balance(env, bank_id):
    return env.banks.get(bank_id, None, ACC)["balance"]


# ── create ───────────────────────────────────────────────────────────────────

def test_create_income_counts_in_the_account_balance(env):
    bank = make_bank(env, opening=1000000)
    out = income(env, bank["id"], 500000.5, workspace_id=OTHER_WS)
    assert out["id"].startswith("inc_") and out["amount"] == 500000.5 and out["currency"] == "COP"
    assert out["category"] == "Patrocinio" and out["detail"] == "Patrocinio Tienda Deportiva"
    assert out["workspace_id"] == OTHER_WS and out["voided"] is False
    stored = bank_adjustment_table().get_item(Key={"id": out["id"]})["Item"]
    assert stored["source"] == "income" and stored["amount"] == Decimal("500000.50")
    assert stored["bank_account_id"] == bank["id"] and stored["note"] == "Patrocinio Tienda Deportiva"
    assert balance(env, bank["id"]) == 1500000.5


@pytest.mark.parametrize("overrides, status", [
    ({"amount": 0}, 422),
    ({"amount": -10}, 422),
    ({"amount": "10.555"}, 422),
    ({"category": "Mensualidad"}, 422),
    ({"detail": "   "}, 422),
    ({"date": "20/11/2026"}, 422),
    ({"date": (date.today() + timedelta(days=5)).isoformat()}, 422),
    ({"workspace_id": FOREIGN_WS}, 422),  # a category of another club
    ({"bank_account_id": "bac_missing"}, 422),
])
def test_create_validations_write_nothing(env, overrides, status):
    bank = make_bank(env)
    with pytest.raises(FinanceError) as err:
        income(env, bank["id"], **overrides)
    assert err.value.status_code == status
    assert env.incomes.list_incomes(ACC) == []


def test_cannot_use_another_clubs_or_an_inactive_account(env):
    foreign = make_bank(env, acct="acc2")
    with pytest.raises(FinanceError) as err:
        income(env, foreign["id"])
    assert err.value.status_code == 422
    bank = make_bank(env)
    env.banks.deactivate(bank["id"], None, ACC, "u1")
    with pytest.raises(FinanceError) as err:
        income(env, bank["id"])
    assert err.value.status_code == 409


# ── list ─────────────────────────────────────────────────────────────────────

def test_list_only_incomes_of_the_club_with_filters(env):
    caja, banco = make_bank(env, name="Caja"), make_bank(env, name="Banco", type="club_bank")
    a = income(env, caja["id"], 100, date="2026-10-05", category="Donación")
    b = income(env, banco["id"], 200, date="2026-11-10")
    make_adjustment(env, caja["id"], 999)  # a manual balance adjustment is not an income
    foreign_bank = make_bank(env, acct="acc2")
    income(env, foreign_bank["id"], 300, acct="acc2")
    assert [i["id"] for i in env.incomes.list_incomes(ACC)] == [b["id"], a["id"]]  # newest first
    assert [i["id"] for i in env.incomes.list_incomes(ACC, bank_account_id=caja["id"])] == [a["id"]]
    assert [i["id"] for i in env.incomes.list_incomes(ACC, category="Donación")] == [a["id"]]
    assert [i["id"] for i in env.incomes.list_incomes(ACC, date_from="2026-11-01", date_to="2026-11-30")] == [b["id"]]
    assert incomes_total(env.incomes.list_incomes(ACC)) == Decimal("300")


def test_list_follows_pagination(env):
    bank = make_bank(env)
    for i in range(7):
        income(env, bank["id"], 10 + i)
    env.adjustment_repo.page_limit = 2
    assert len(env.incomes.list_incomes(ACC)) == 7


# ── update ───────────────────────────────────────────────────────────────────

def test_update_amount_and_account_moves_the_balance(env):
    caja, banco = make_bank(env, opening=0, name="Caja"), make_bank(env, opening=0, name="Banco")
    out = income(env, caja["id"], 100)
    edited = env.incomes.update_income(out["id"], UpdateIncome(amount=150, bank_account_id=banco["id"],
                                                               detail="Rifa de noviembre", category="Rifa"),
                                       ACC, "u2")
    assert edited["amount"] == 150 and edited["bank_account_id"] == banco["id"] and edited["category"] == "Rifa"
    assert balance(env, caja["id"]) == 0 and balance(env, banco["id"]) == 150
    assert env.incomes.get_income(out["id"], ACC)["updated_by"] == "u2"


def test_update_resets_the_club_category_and_validates(env):
    bank = make_bank(env)  # its category is WS
    out = income(env, bank["id"], workspace_id=OTHER_WS)
    # null = back to the category of its bank account: an income always has one
    assert env.incomes.update_income(out["id"], UpdateIncome(workspace_id=None), ACC, "u1")["workspace_id"] == WS
    for body in (UpdateIncome(amount=0), UpdateIncome(category="X"), UpdateIncome(detail=" "),
                 UpdateIncome(amount=None), UpdateIncome(date=None), UpdateIncome(bank_account_id=None)):
        with pytest.raises(FinanceError) as err:
            env.incomes.update_income(out["id"], body, ACC, "u1")
        assert err.value.status_code == 422


def test_only_incomes_of_the_club_can_be_edited(env):
    bank = make_bank(env)
    manual = make_adjustment(env, bank["id"], 50)
    foreign_bank = make_bank(env, acct="acc2")
    foreign = income(env, foreign_bank["id"], acct="acc2")
    for income_id in (manual["id"], foreign["id"], "inc_missing"):
        with pytest.raises(FinanceError) as err:
            env.incomes.update_income(income_id, UpdateIncome(amount=1), ACC, "u1")
        assert err.value.status_code == 404


# ── void ─────────────────────────────────────────────────────────────────────

def test_void_keeps_the_record_but_stops_counting(env):
    bank = make_bank(env, opening=1000)
    out = income(env, bank["id"], 500)
    voided = env.incomes.void_income(out["id"], VoidIncome(reason="Duplicado"), ACC, "u1")
    assert voided["voided"] is True and voided["void_reason"] == "Duplicado"
    assert balance(env, bank["id"]) == 1000
    assert env.incomes.list_incomes(ACC) == []
    assert [i["id"] for i in env.incomes.list_incomes(ACC, include_voided=True)] == [out["id"]]
    assert env.banks.list_adjustments(bank["id"], None, ACC) == []  # nor in the account movements
    # voiding again is a no-op; editing a voided income is not allowed
    assert env.incomes.void_income(out["id"], VoidIncome(), ACC, "u1")["voided"] is True
    with pytest.raises(FinanceError) as err:
        env.incomes.update_income(out["id"], UpdateIncome(amount=1), ACC, "u1")
    assert err.value.status_code == 409


# ── HTTP: permissions ────────────────────────────────────────────────────────

def build_client(env, *, workspace_roles, club=True):
    import os
    from unittest import mock

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from tests.finance.test_expenses_support import FakeMembership

    os.environ.setdefault("USER_POOL_ID", "test-pool")
    os.environ.setdefault("USER_POOL_API_CLIENT_ID", "test-client")
    with mock.patch("requests.get") as fake_get:  # auth.py downloads the JWKS at import time
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
    import di
    from api.incomes import router

    app = FastAPI()
    app.include_router(router)

    class ClubSvc:
        def get(self, account_id):
            return {"id": account_id, "settings": {"account_type": "club" if club else "tournament"}}

    app.dependency_overrides[auth.get_account_id] = lambda: ACC
    app.dependency_overrides[di.get_membership_service] = lambda: FakeMembership(
        {("u1", ws): role for ws, role in workspace_roles.items()})
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1"}
    app.dependency_overrides[di.get_account_service] = lambda: ClubSvc()
    app.dependency_overrides[di.get_income_service] = lambda: env.incomes
    return TestClient(app)


def test_http_roundtrip_and_permissions(env):
    bank = make_bank(env)
    admin = build_client(env, workspace_roles={OTHER_WS: "admin"})  # admin of any category of the club
    created = admin.post("/incomes", json={"date": "2026-11-20", "amount": 120000, "bank_account_id": bank["id"],
                                           "category": "Evento", "detail": "Bingo"})
    assert created.status_code == 201
    income_id = created.json()["id"]
    assert admin.get("/incomes").json()["items"][0]["detail"] == "Bingo"
    assert admin.put(f"/incomes/{income_id}", json={"amount": 130000}).json()["amount"] == 130000
    assert admin.post(f"/incomes/{income_id}/void", json={"reason": "error"}).json()["voided"] is True

    player = build_client(env, workspace_roles={WS: "user"})
    assert player.get("/incomes").status_code == 403
    assert player.post("/incomes", json={"date": "2026-11-20", "amount": 1, "bank_account_id": bank["id"],
                                         "category": "Evento", "detail": "x"}).status_code == 403
    assert build_client(env, workspace_roles={WS: "admin"}, club=False).get("/incomes").status_code == 403


# ── review #115: retries, bounded read, concurrent edits ─────────────────────

def test_a_retried_create_with_the_same_key_stores_one_income(env):
    bank = make_bank(env, opening=0)
    first = income(env, bank["id"], 100, idempotency_key="form-1234-abcd")
    again = income(env, bank["id"], 100, idempotency_key="form-1234-abcd")
    assert again["id"] == first["id"] and first["id"].startswith("inc_")
    assert len(env.incomes.list_incomes(ACC)) == 1 and balance(env, bank["id"]) == 100
    # the same key with another amount is a different request: refused, nothing stored
    with pytest.raises(FinanceError) as err:
        income(env, bank["id"], 999, idempotency_key="form-1234-abcd")
    assert err.value.status_code == 409
    # the key is per club: another club with the same key gets its own income
    foreign_bank = make_bank(env, acct="acc2")
    assert income(env, foreign_bank["id"], 100, acct="acc2", idempotency_key="form-1234-abcd")["id"] != first["id"]
    with pytest.raises(FinanceError) as err:
        income(env, bank["id"], idempotency_key="bad key!")
    assert err.value.status_code == 422


def test_a_concurrent_retry_that_wins_the_insert_is_replayed(env, monkeypatch):
    bank = make_bank(env, opening=0)
    stored = income(env, bank["id"], 100, idempotency_key="form-race-0001")
    real_get = env.adjustment_repo.get
    misses = iter([True])  # the first lookup misses (the other request had not written yet), then the real one

    monkeypatch.setattr(env.adjustment_repo, "get", lambda i, a: None if next(misses, False) else real_get(i, a))
    assert income(env, bank["id"], 100, idempotency_key="form-race-0001")["id"] == stored["id"]
    monkeypatch.undo()
    assert balance(env, bank["id"]) == 100


def test_the_list_reads_only_incomes_not_the_other_movements(env, monkeypatch):
    bank = make_bank(env)
    for _ in range(5):
        make_adjustment(env, bank["id"], 10)  # manual adjustments (charge payments live in the same table)
    mine = income(env, bank["id"], 100)
    scanned = []
    real_query = env.adjustment_repo.table.query

    def counting_query(**kwargs):
        page = real_query(**kwargs)
        scanned.append(page.get("ScannedCount", len(page["Items"])))
        return page

    monkeypatch.setattr(env.adjustment_repo.table, "query", counting_query)
    assert [i["id"] for i in env.incomes.list_incomes(ACC)] == [mine["id"]]
    assert sum(scanned) == 1


def test_an_edit_on_a_stale_read_is_refused_not_overwritten(env, monkeypatch):
    bank = make_bank(env)
    out = income(env, bank["id"], 100)
    stale = env.adjustment_repo.get(out["id"], ACC)
    env.incomes.update_income(out["id"], UpdateIncome(amount=200), ACC, "admin-a")  # someone else edits first
    monkeypatch.setattr(env.adjustment_repo, "get", lambda i, a: dict(stale))  # this request read before that edit
    with pytest.raises(FinanceError) as err:
        env.incomes.update_income(out["id"], UpdateIncome(amount=300), ACC, "admin-b")
    assert err.value.status_code == 409
    monkeypatch.undo()
    assert env.incomes.get_income(out["id"], ACC)["amount"] == 200


def test_expected_version_from_the_client(env):
    bank = make_bank(env)
    out = income(env, bank["id"], 100)
    edited = env.incomes.update_income(out["id"], UpdateIncome(amount=150, expected_version=out["version"]),
                                       ACC, "u1")
    assert edited["version"] != out["version"]
    with pytest.raises(FinanceError) as err:  # the version the first screen read is old now
        env.incomes.update_income(out["id"], UpdateIncome(amount=175, expected_version=out["version"]), ACC, "u1")
    assert err.value.status_code == 409
    assert env.incomes.get_income(out["id"], ACC)["amount"] == 150


def test_an_edit_racing_a_void_is_refused(env, monkeypatch):
    bank = make_bank(env, opening=0)
    out = income(env, bank["id"], 100)
    stale = env.adjustment_repo.get(out["id"], ACC)
    env.incomes.void_income(out["id"], VoidIncome(), ACC, "u1")
    monkeypatch.setattr(env.adjustment_repo, "get", lambda i, a: dict(stale))
    with pytest.raises(FinanceError) as err:
        env.incomes.update_income(out["id"], UpdateIncome(amount=500), ACC, "u2")
    assert err.value.status_code == 409
    monkeypatch.undo()
    assert balance(env, bank["id"]) == 0


def test_a_void_racing_an_edit_or_another_void(env, monkeypatch):
    bank = make_bank(env, opening=0)
    out = income(env, bank["id"], 100)
    stale = env.adjustment_repo.get(out["id"], ACC)
    env.incomes.update_income(out["id"], UpdateIncome(amount=120), ACC, "u1")
    real_get = env.adjustment_repo.get
    # voiding a version that was edited meanwhile still voids it (the latest version)
    monkeypatch.setattr(env.adjustment_repo, "get", lambda i, a: dict(stale))
    assert env.incomes.void_income(out["id"], VoidIncome(), ACC, "u2")["voided"] is True
    assert real_get(out["id"], ACC)["amount"] == Decimal("120")
    monkeypatch.undo()
    # a second void on a stale (not voided) read answers the voided income, not an error
    reads = iter([dict(stale)])
    monkeypatch.setattr(env.adjustment_repo, "get", lambda i, a: next(reads, None) or real_get(i, a))
    assert env.incomes.void_income(out["id"], VoidIncome(), ACC, "u3")["voided"] is True
    monkeypatch.undo()
    assert balance(env, bank["id"]) == 0


def test_http_403_404_and_409(env):
    bank = make_bank(env)
    admin = build_client(env, workspace_roles={WS: "admin"})
    income_id = admin.post("/incomes", json={"date": "2026-11-20", "amount": 100, "bank_account_id": bank["id"],
                                             "category": "Rifa", "detail": "Rifa"}).json()["id"]
    player = build_client(env, workspace_roles={WS: "user"})
    assert player.get(f"/incomes/{income_id}").status_code == 403
    assert player.put(f"/incomes/{income_id}", json={"amount": 1}).status_code == 403
    assert player.post(f"/incomes/{income_id}/void", json={}).status_code == 403
    assert admin.get("/incomes/inc_missing").status_code == 404
    assert admin.put("/incomes/inc_missing", json={"amount": 1}).status_code == 404
    assert admin.post(f"/incomes/{income_id}/void", json={}).status_code == 200
    assert admin.put(f"/incomes/{income_id}", json={"amount": 1}).status_code == 409


# ── second review of #115 ────────────────────────────────────────────────────

def test_every_income_has_a_club_category(env):
    """New incomes default to the category of their bank account, older unlabeled rows fall back to it, and the
    category filter follows the same rule, so the per-category figures add up to the club total."""
    bank = make_bank(env)  # category WS
    labelled = income(env, bank["id"], 100, workspace_id=OTHER_WS)
    defaulted = income(env, bank["id"], 200)
    assert defaulted["workspace_id"] == WS
    legacy = {"id": "inc_legacy", "account_id": ACC, "workspace_id": WS, "bank_account_id": bank["id"],
              "source": "income", "amount": Decimal("50"), "date": "2026-11-01", "note": "Vieja",
              "category": "Otros", "created_at": "2026-11-01T00:00:00+00:00"}
    env.adjustment_repo.create(legacy)
    assert env.incomes.get_income("inc_legacy", ACC)["workspace_id"] == WS
    by_ws = env.incomes.list_incomes(ACC, workspace_id=WS)
    by_other = env.incomes.list_incomes(ACC, workspace_id=OTHER_WS)
    assert {i["id"] for i in by_ws} == {defaulted["id"], "inc_legacy"}
    assert [i["id"] for i in by_other] == [labelled["id"]]
    assert incomes_total(by_ws) + incomes_total(by_other) == incomes_total(env.incomes.list_incomes(ACC))


def test_a_replay_with_other_data_or_after_a_void_is_409(env):
    bank = make_bank(env)
    key = "form-replay-0001"
    first = income(env, bank["id"], 100, idempotency_key=key)
    assert income(env, bank["id"], 100, idempotency_key=key)["id"] == first["id"]  # the same request
    for change in ({"date": "2026-11-21"}, {"category": "Rifa"}, {"detail": "Otro detalle"},
                   {"workspace_id": OTHER_WS}):
        with pytest.raises(FinanceError) as err:
            income(env, bank["id"], 100, idempotency_key=key, **change)
        assert err.value.status_code == 409
    env.incomes.void_income(first["id"], VoidIncome(), ACC, "u1")
    with pytest.raises(FinanceError) as err:
        income(env, bank["id"], 100, idempotency_key=key)
    assert err.value.status_code == 409 and "voided" in err.value.detail


def test_pages_with_limit_and_cursor(env):
    bank = make_bank(env)
    made = [income(env, bank["id"], 10 + i, date=f"2026-11-{10 + i:02d}") for i in range(5)]
    newest_first = [m["id"] for m in reversed(made)]
    page1 = env.incomes.list_page(ACC, limit=2)
    page2 = env.incomes.list_page(ACC, limit=2, cursor=page1["next_cursor"])
    page3 = env.incomes.list_page(ACC, limit=2, cursor=page2["next_cursor"])
    assert [i["id"] for i in page1["items"] + page2["items"] + page3["items"]] == newest_first
    assert page3["next_cursor"] is None
    # an income added meanwhile (newer) does not shift the next pages
    income(env, bank["id"], 99, date="2026-11-30")
    assert [i["id"] for i in env.incomes.list_page(ACC, limit=2, cursor=page1["next_cursor"])["items"]] == \
        newest_first[2:4]
    for kwargs in ({"limit": 0}, {"limit": 501}, {"cursor": "not-a-cursor"}):
        with pytest.raises(FinanceError) as err:
            env.incomes.list_page(ACC, **kwargs)
        assert err.value.status_code == 422


def test_voiding_moves_the_version_and_says_who(env):
    bank = make_bank(env)
    out = income(env, bank["id"], 100)
    voided = env.incomes.void_income(out["id"], VoidIncome(reason="x"), ACC, "u9")
    assert voided["voided_by"] == "u9" and voided["updated_by"] == "u9"
    assert voided["version"] != out["version"] and voided["updated_at"] == voided["voided_at"]


def test_tomorrow_is_the_club_day(env, monkeypatch):
    import services.income_service as module

    bank = make_bank(env)
    monkeypatch.setattr(module, "club_today", lambda: date(2026, 12, 1))  # 1 Dec in Bogotá (already 2 Dec in UTC)
    assert income(env, bank["id"], date="2026-12-02")["date"] == "2026-12-02"
    with pytest.raises(FinanceError):
        income(env, bank["id"], date="2026-12-03")


def test_http_replay_answers_200_and_list_pages(env):
    bank = make_bank(env)
    admin = build_client(env, workspace_roles={WS: "admin"})
    payload = {"date": "2026-11-20", "amount": 100, "bank_account_id": bank["id"], "category": "Rifa",
               "detail": "Rifa", "idempotency_key": "form-http-0001"}
    assert admin.post("/incomes", json=payload).status_code == 201
    again = admin.post("/incomes", json=payload)
    assert again.status_code == 200 and again.json()["detail"] == "Rifa"
    assert admin.post("/incomes", json={**payload, "amount": 101}).status_code == 409
    page = admin.get("/incomes", params={"limit": 1}).json()
    assert len(page["items"]) == 1 and page["next_cursor"] is None
    assert admin.get("/incomes", params={"limit": 0}).status_code == 422


def test_a_late_retry_answers_the_stored_income(env, monkeypatch):
    """The key is looked up first: a retry of a create that already succeeded answers the stored income even after
    the income was edited, its account deactivated or the day changed (a date that was 'tomorrow')."""
    import services.income_service as module

    bank = make_bank(env)
    monkeypatch.setattr(module, "club_today", lambda: date(2026, 11, 20))
    key = "form-late-retry-1"
    first = income(env, bank["id"], 100, idempotency_key=key, date="2026-11-21")  # tomorrow, allowed
    env.incomes.update_income(first["id"], UpdateIncome(detail="Editado"), ACC, "u2")
    env.banks.deactivate(bank["id"], None, ACC, "u1")
    monkeypatch.setattr(module, "club_today", lambda: date(2026, 11, 25))
    again, replayed = env.incomes.create_income_with_status(
        CreateIncome(date="2026-11-21", amount=100, bank_account_id=bank["id"], category="Patrocinio",
                     detail="Patrocinio Tienda Deportiva", idempotency_key=key), ACC, "u1")
    assert replayed is True and again["id"] == first["id"] and again["detail"] == "Editado"  # the current income
    # a different request with the same key is still 409, and a new key on the inactive account is still refused
    with pytest.raises(FinanceError) as err:
        income(env, bank["id"], 101, idempotency_key=key, date="2026-11-21")
    assert err.value.status_code == 409
    with pytest.raises(FinanceError) as err:
        income(env, bank["id"], 100, idempotency_key="form-late-retry-2", date="2026-11-21")
    assert err.value.status_code == 409 and "inactive" in err.value.detail
