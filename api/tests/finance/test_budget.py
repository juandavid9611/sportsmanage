"""Budget catalog (items + monthly quantities) against moto, plus FastAPI wiring smoke tests."""
import sys
from decimal import Decimal
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


# `auth` downloads the Cognito JWKS and loads a .env at import time: stub both so the module imports offline.
if "auth" not in sys.modules:
    with mock.patch("requests.get") as _get, mock.patch("dotenv.load_dotenv"):
        _get.return_value.json.return_value = {"keys": []}
        import auth  # noqa: F401
import auth  # noqa: E402

from api import budget as budget_api  # noqa: E402
from api.budget import router  # noqa: E402
from auth import get_account_id  # noqa: E402
from di import get_budget_service  # noqa: E402
from repositories.budget_item_repo_ddb import BudgetItemRepo
from repositories.budget_quantity_repo_ddb import BudgetQuantityRepo
from repositories.ddb_session import budget_item_table, budget_quantity_table
from services.budget_service import BudgetConflict, BudgetNotFound, BudgetService, BudgetValidationError
from tests.finance.test_expenses_support import FakeWorkspaces

ACC, WS = "acc_1", "ws_1"
WORKSPACES = {WS: ACC, "ws_other": ACC, "ws_x": "acc_2"}  # workspace -> club


def _service():
    return BudgetService(BudgetItemRepo(), BudgetQuantityRepo(), FakeWorkspaces(WORKSPACES))


@pytest.fixture
def svc(finance_db):
    return _service()


def _item(svc, name="Cancha Servita", category="Cancha", cost=525000, acc=ACC, ws=WS):
    return svc.create_item(acc, ws, category, name, cost)


# ------------------------------------------------------------------ items
def test_create_item_returns_item_and_decimal_cost_is_exact(svc):
    item = _item(svc, cost=0.1)
    assert item["id"].startswith("bgi_") and item["is_active"] is True and item["unit_cost"] == 0.1
    stored = budget_item_table().get_item(Key={"id": item["id"]})["Item"]
    assert stored["unit_cost"] == Decimal("0.10") and stored["account_id"] == ACC
    # 0.1 + 0.2 stays exact as a stored/parsed Decimal
    other = _item(svc, name="B", cost=0.2)
    total = sum(budget_item_table().get_item(Key={"id": i["id"]})["Item"]["unit_cost"] for i in (item, other))
    assert total == Decimal("0.30")


@pytest.mark.parametrize("cost", [0, -1, "abc", 1.234, None, True, float("nan")])
def test_bad_unit_cost_is_rejected(svc, cost):
    with pytest.raises(BudgetValidationError):
        _item(svc, cost=cost)


def test_category_and_name_validation(svc):
    with pytest.raises(BudgetValidationError):
        _item(svc, category="Nope")
    with pytest.raises(BudgetValidationError):
        _item(svc, name="   ")
    with pytest.raises(BudgetValidationError):
        _item(svc, name="x" * 121)


def test_name_unique_per_club_and_category_among_active(svc):
    # Changed 2026-11-18 (budget is club-wide): the same name in ANOTHER workspace of the club was allowed before.
    first = _item(svc)
    with pytest.raises(BudgetConflict):
        _item(svc, name="  cancha   SERVITA ")
    _item(svc, category="Otros")            # same name, other category: fine
    with pytest.raises(BudgetConflict):     # same name, other workspace of the same club: now a conflict
        _item(svc, ws="ws_other")
    _item(svc, acc="acc_2", ws="ws_x")      # same name in another club: fine
    svc.delete_item(ACC, WS, first["id"])
    again = _item(svc)                      # inactive items do not block the name
    with pytest.raises(BudgetConflict):     # reactivating the old one would duplicate
        svc.update_item(ACC, WS, first["id"], "Cancha", "Cancha Servita", 1, True)
    svc.update_item(ACC, WS, again["id"], "Cancha", "Cancha Servita", 600000, None)  # self is excluded


def test_update_item_and_inactive_stays_inactive(svc):
    item = _item(svc)
    upd = svc.update_item(ACC, WS, item["id"], "Otros", "Nuevo", 10.5, False)
    assert (upd["category"], upd["name"], upd["unit_cost"], upd["is_active"]) == ("Otros", "Nuevo", 10.5, False)
    assert svc.update_item(ACC, WS, item["id"], "Otros", "Nuevo", 11, None)["is_active"] is False
    assert upd["created_at"] == item["created_at"]


def test_delete_is_soft_idempotent_and_listed(svc):
    item = _item(svc)
    assert svc.delete_item(ACC, WS, item["id"])["is_active"] is False
    assert svc.delete_item(ACC, WS, item["id"])["is_active"] is False
    assert [i["is_active"] for i in svc.list_items(ACC, WS)] == [False]
    assert budget_item_table().get_item(Key={"id": item["id"]}).get("Item")


def test_tenant_isolation_and_workspace_is_only_a_filter(svc):
    # Changed 2026-11-18 (budget is club-wide): update/delete from another workspace of the club were 404 before.
    mine = _item(svc)
    foreign = _item(svc, acc="acc_2", ws="ws_x")
    assert svc.list_items(ACC, WS) == [mine]
    assert svc.list_items(ACC, "ws_other") == []
    assert svc.list_items(ACC) == [mine]
    repo = BudgetItemRepo()
    assert repo.get(mine["id"], ACC)["id"] == mine["id"]
    assert repo.get(mine["id"], "acc_2") is None and repo.get("bgi_missing", ACC) is None
    assert repo.get_for_workspace(mine["id"], ACC, "ws_other") is None
    for call in (
        lambda: svc.update_item("acc_2", "ws_x", mine["id"], "Cancha", "x", 1, None),
        lambda: svc.delete_item("acc_2", "ws_x", mine["id"]),
    ):
        with pytest.raises(BudgetNotFound):
            call()
    upd = svc.update_item(ACC, "ws_other", mine["id"], "Cancha", "x", 1, None)  # caller stands in ws_other
    assert upd["workspace_id"] == WS  # the query workspace never moves the item
    assert svc.delete_item(ACC, "ws_other", mine["id"])["is_active"] is False
    assert svc.list_items("acc_2", "ws_x") == [foreign]


def test_list_items_follows_pagination(finance_db):
    table = budget_item_table()
    pad = "p" * 3000
    with table.batch_writer() as batch:
        for n in range(500):  # ~1.6 MB, more than one 1 MB query page
            batch.put_item(Item={"id": f"bgi_{n:04d}", "account_id": ACC, "workspace_id": WS, "category": "Otros",
                                 "name": f"item {n:04d}", "unit_cost": Decimal("1"), "is_active": True, "pad": pad})
    pages = []

    class Spy:
        def __init__(self, inner):
            self._inner = inner
            self.name = inner.name

        def query(self, **kw):
            pages.append(1)
            return self._inner.query(**kw)

    repo = BudgetItemRepo()
    repo._table = Spy(repo._table)
    assert len(repo.list_by_workspace(ACC, WS)) == 500
    assert len(pages) >= 2


# ------------------------------------------------------------- quantities
def test_set_and_get_quantities_semantics(svc):
    a, b, c = (_item(svc, name=n)["id"] for n in "ABC")
    out = svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 4}, {"item_id": b, "quantity": 2}])
    assert out == sorted([{"item_id": a, "quantity": 4}, {"item_id": b, "quantity": 2}], key=lambda r: r["item_id"])
    # unlisted untouched, 0 deletes, c never gets a row
    out = svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 0}, {"item_id": c, "quantity": 0}])
    assert out == [{"item_id": b, "quantity": 2}]
    assert budget_quantity_table().get_item(Key={"id": f"bgq_{a}_2026-10"}).get("Item") is None
    assert svc.list_quantities(ACC, WS, "2026-11") == []


def test_replay_is_idempotent(svc):
    a = _item(svc)["id"]
    body = [{"item_id": a, "quantity": 3}]
    first = svc.set_quantities(ACC, WS, "2026-10", body)
    assert svc.set_quantities(ACC, WS, "2026-10", body) == first
    assert budget_quantity_table().scan()["Count"] == 1
    row = budget_quantity_table().get_item(Key={"id": f"bgq_{a}_2026-10"})["Item"]
    assert (row["account_id"], row["workspace_id"], row["month"], row["quantity"]) == (ACC, WS, "2026-10", 3)


@pytest.mark.parametrize("month", ["2026-13", "2026-00", "26-10", "2026-1", "2026-10-01", "", "abcd-ef"])
def test_month_validation(svc, month):
    with pytest.raises(BudgetValidationError):
        svc.list_quantities(ACC, WS, month)
    with pytest.raises(BudgetValidationError):
        svc.set_quantities(ACC, WS, month, [])


def test_atomic_validation_nothing_written(svc):
    # Changed 2026-11-18: an item of another workspace of the SAME club is valid now (see test_club_finance_scope).
    a = _item(svc)["id"]
    foreign = _item(svc, acc="acc_2", ws="ws_x")["id"]
    for bad in ("bgi_ghost", foreign):
        with pytest.raises(BudgetValidationError) as err:
            svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 5}, {"item_id": bad, "quantity": 1}])
        assert bad in str(err.value)
    assert budget_quantity_table().scan()["Count"] == 0


@pytest.mark.parametrize("qty", [-1, 100001, 1.5, True, "3", None])
def test_quantity_bounds_nothing_written(svc, qty):
    a = _item(svc)["id"]
    with pytest.raises(BudgetValidationError):
        svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 1}, {"item_id": a + "x", "quantity": qty}])
    assert budget_quantity_table().scan()["Count"] == 0
    svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 100000}])


def test_duplicate_item_ids_rejected(svc):
    a = _item(svc)["id"]
    with pytest.raises(BudgetValidationError):
        svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 1}, {"item_id": a, "quantity": 2}])
    assert budget_quantity_table().scan()["Count"] == 0


def test_soft_deleted_item_keeps_quantities_readable(svc):
    a = _item(svc)["id"]
    svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 7}])
    svc.delete_item(ACC, WS, a)
    assert svc.list_quantities(ACC, WS, "2026-10") == [{"item_id": a, "quantity": 7}]


def test_quantities_isolated_by_tenant_and_workspace(svc):
    a = _item(svc)["id"]
    b = _item(svc, acc="acc_2", ws="ws_x")["id"]
    svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 1}])
    svc.set_quantities("acc_2", "ws_x", "2026-10", [{"item_id": b, "quantity": 9}])
    assert svc.list_quantities(ACC, WS, "2026-10") == [{"item_id": a, "quantity": 1}]
    assert svc.list_quantities(ACC, "ws_other", "2026-10") == []
    assert svc.list_quantities("acc_2", "ws_x", "2026-10") == [{"item_id": b, "quantity": 9}]


def test_more_than_100_quantities_in_one_call(svc):
    ids = [_item(svc, name=f"item {n}", category="Otros")["id"] for n in range(130)]
    out = svc.set_quantities(ACC, WS, "2026-10", [{"item_id": i, "quantity": 2} for i in ids])
    assert len(out) == 130


# ------------------------------------------------------------ HTTP wiring
@pytest.fixture
def client(finance_db):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[budget_api.FINANCE_ADMIN] = lambda: True
    app.dependency_overrides[get_account_id] = lambda: ACC
    app.dependency_overrides[get_budget_service] = _service
    return TestClient(app)


def test_http_item_crud_and_snake_case(client):
    q = {"workspace_id": WS}
    resp = client.post("/budget-items", params=q, json={"category": "Cancha", "name": "Servita", "unit_cost": 525000})
    assert resp.status_code == 200
    item = resp.json()
    assert set(item) == {"id", "workspace_id", "category", "name", "unit_cost", "is_active", "created_at", "updated_at"}
    assert item["unit_cost"] == 525000
    assert client.post("/budget-items", params=q, json={"category": "Cancha", "name": "servita", "unit_cost": 1}).status_code == 409
    assert client.post("/budget-items", params=q, json={"category": "X", "name": "n", "unit_cost": 1}).status_code == 422
    assert client.post("/budget-items", params=q, json={"category": "Cancha", "name": "n", "unit_cost": 0}).status_code == 422
    assert client.post("/budget-items", json={"category": "Cancha", "name": "n", "unit_cost": 1}).status_code == 422  # no workspace
    put = client.put(f"/budget-items/{item['id']}", params=q,
                     json={"category": "Cancha", "name": "Servita", "unit_cost": 0.1, "is_active": True})
    assert put.status_code == 200 and put.json()["unit_cost"] == 0.1
    assert client.put("/budget-items/bgi_x", params=q, json={"category": "Cancha", "name": "n", "unit_cost": 1}).status_code == 404
    assert client.get("/budget-items", params={"workspace_id": "other"}).json() == []
    assert [i["id"] for i in client.get("/budget-items").json()] == [item["id"]]  # no filter: the whole club
    assert client.post("/budget-items", params={"workspace_id": "ws_x"},  # a category of another club
                       json={"category": "Cancha", "name": "n", "unit_cost": 1}).status_code == 422
    deleted = client.delete(f"/budget-items/{item['id']}", params=q)
    assert deleted.status_code == 200 and deleted.json()["is_active"] is False
    assert client.get("/budget-items", params=q).json()[0]["is_active"] is False


def test_http_quantities(client):
    q = {"workspace_id": WS, "month": "2026-10"}
    item = client.post("/budget-items", params={"workspace_id": WS},
                       json={"category": "Otros", "name": "n", "unit_cost": 5}).json()
    resp = client.put("/budget-quantities", params=q, json=[{"item_id": item["id"], "quantity": 3}])
    assert resp.status_code == 200 and resp.json() == [{"item_id": item["id"], "quantity": 3}]
    assert client.get("/budget-quantities", params=q).json() == [{"item_id": item["id"], "quantity": 3}]
    assert client.get("/budget-quantities", params={**q, "month": "2026-13"}).status_code == 422
    assert client.get("/budget-quantities", params={"workspace_id": WS}).status_code == 422
    assert client.put("/budget-quantities", params=q, json=[{"item_id": "ghost", "quantity": 1}]).status_code == 422
    assert client.put("/budget-quantities", params=q, json=[{"item_id": item["id"], "quantity": 1.5}]).status_code == 422
    dup = [{"item_id": item["id"], "quantity": 1}] * 2
    assert client.put("/budget-quantities", params=q, json=dup).status_code == 422
    assert client.get("/budget-quantities", params=q).json()[0]["quantity"] == 3
    assert client.put("/budget-quantities", params=q, json=[{"item_id": item["id"], "quantity": 0}]).json() == []


def test_http_requires_club_finance_admin():
    """Without overrides the routes depend on the real checker (wiring proof, no handler is reached)."""
    deps = {d.dependency for d in router.dependencies}
    assert deps == {budget_api.FINANCE_ADMIN}
    assert isinstance(budget_api.FINANCE_ADMIN, auth.ClubFinanceAdminChecker)
    from fastapi import HTTPException

    app = FastAPI()
    app.include_router(router)

    def deny():
        raise HTTPException(status_code=403, detail="no")

    app.dependency_overrides[budget_api.FINANCE_ADMIN] = deny
    app.dependency_overrides[get_account_id] = lambda: ACC
    resp = TestClient(app).get("/budget-items", params={"workspace_id": WS})
    assert resp.status_code == 403


# ------------------------------------------------------ price per month
def test_month_price_does_not_rewrite_other_months(svc):
    a = _item(svc, cost=100)["id"]
    svc.set_quantities(ACC, WS, "2026-09", [{"item_id": a, "quantity": 1, "unit_cost": 100}])
    svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 2, "unit_cost": 150.5}])
    assert svc.list_quantities(ACC, WS, "2026-09") == [{"item_id": a, "quantity": 1, "unit_cost": 100}]
    # an older client sends only the quantity: the price of the month stays
    assert svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 3}]) == [
        {"item_id": a, "quantity": 3, "unit_cost": 150.5}]


@pytest.mark.parametrize("cost", [0, -1, "abc", 1.234, True])
def test_bad_month_price_writes_nothing(svc, cost):
    a, b = (_item(svc, name=n)["id"] for n in "AB")
    with pytest.raises(BudgetValidationError):
        svc.set_quantities(ACC, WS, "2026-10", [{"item_id": a, "quantity": 1, "unit_cost": 5},
                                                {"item_id": b, "quantity": 1, "unit_cost": cost}])
    assert budget_quantity_table().scan()["Count"] == 0


# ------------------------------------------------------ expected income
def test_income_items_are_separate_from_expenses(svc):
    cost = _item(svc, name="Otros", category="Otros")
    fee = svc.create_item(ACC, WS, "Cobros a jugadores", "Mensualidad", 120000, "income")
    svc.create_item(ACC, WS, "Otros", "Otros", 1, "income")  # same category and name, other kind: fine
    assert fee["kind"] == "income" and "kind" not in cost
    assert svc.list_items(ACC) == [cost]
    assert len(svc.list_items(ACC, include_income=True)) == 3
    for kind, category in (("income", "Cancha"), ("expense", "Patrocinio"), ("x", "Otros")):
        with pytest.raises(BudgetValidationError):
            svc.create_item(ACC, WS, category, "n", 1, kind)
    upd = svc.update_item(ACC, WS, fee["id"], "Patrocinio", "Marca", 5, None)  # keeps its kind
    assert (upd["kind"], upd["category"]) == ("income", "Patrocinio")


def test_http_income_and_month_price(client):
    q = {"workspace_id": WS, "month": "2026-10"}
    fee = client.post("/budget-items", params={"workspace_id": WS}, json={
        "category": "Cobros a jugadores", "name": "Mensualidad", "unit_cost": 120000, "kind": "income"}).json()
    assert client.get("/budget-items").json() == []
    assert client.get("/budget-items", params={"include_income": True}).json() == [fee]
    row = {"item_id": fee["id"], "quantity": 45, "unit_cost": 110000}
    assert client.put("/budget-quantities", params=q, json=[row]).json() == [row]
    assert client.put("/budget-quantities", params=q, json=[{**row, "unit_cost": 0}]).status_code == 422
