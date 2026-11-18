"""Finance is club-wide (Daniel, 2026-11-18): any active admin of at least one category (workspace) of a club sees
and manages every bank account, expense and budget item of the club, whatever category they stand in.

Categories here: WS = "Femenino", OTHER_WS = "Master" (both of club ACC); FOREIGN_WS belongs to another club.
"""
import pytest
from fastapi import HTTPException

from api.schemas.expenses import CreateExpense, UpdateExpense
from repositories.budget_item_repo_ddb import BudgetItemRepo
from repositories.budget_quantity_repo_ddb import BudgetQuantityRepo
from repositories.ddb_session import budget_item_table, budget_quantity_table
from services.budget_service import BudgetConflict, BudgetService, BudgetValidationError
from services.finance_access import club_admin_ids, is_club_finance_admin

from .test_expenses_support import (ACC, FOREIGN_WS, OTHER_WS, WS, FakeMembership, FakeWorkspaces, build_client,
                                    build_env, make_bank, make_expense)

FEM, MASTER = WS, OTHER_WS
EXPENSE = {"team": "femenino", "category": "Cancha", "detail": "Cancha", "expense_date": "2026-05-10",
           "total_amount": 1000}


def status(exc):
    return exc.value.status_code


# ------------------------------------------------------------------ who
def test_club_finance_admin_is_an_active_admin_of_any_category_of_that_club():
    ms = FakeMembership({
        ("fem_admin", FEM): "admin", ("coach", FEM): "coach", ("member", MASTER): "user",
        ("gone", MASTER): "admin:disabled", ("other_club", FOREIGN_WS): "admin",
    })
    assert is_club_finance_admin(ms, "fem_admin", ACC)
    for user in ("coach", "member", "gone", "other_club", "nobody", ""):
        assert not is_club_finance_admin(ms, user, ACC), user
    assert is_club_finance_admin(ms, "other_club", "acc2")
    assert club_admin_ids(ms, ACC) == {"fem_admin"}


@pytest.fixture
def club(finance_db):
    """u_fem admins Femenino only, u_master admins Master only, u_member is a plain member."""
    return build_env({("u_fem", FEM): "admin", ("u_master", MASTER): "admin", ("u_member", FEM): "user"})


def test_admin_of_master_only_sees_and_manages_what_was_created_in_femenino(club):
    bank = make_bank(club, ws=FEM, user="u_fem")
    exp = make_expense(club, ws=FEM, user="u_fem", account_id=bank["id"], total=1000)
    master = build_client(club, user="u_master", workspace_roles={MASTER: "admin"})

    # the new web sends no workspace_id; an old client standing in Master sends it on single-row calls
    assert [b["id"] for b in master.get("/bank-accounts").json()] == [bank["id"]]
    assert [e["id"] for e in master.get("/expenses").json()] == [exp["id"]]
    assert master.get(f"/expenses/{exp['id']}?workspace_id={MASTER}").json()["workspace_id"] == FEM
    assert master.get(f"/bank-accounts/{bank['id']}").json()["balance"] == 1000
    upd = master.put(f"/expenses/{exp['id']}", json={"detail": "Cancha Servita"})
    assert upd.status_code == 200 and upd.json()["workspace_id"] == FEM  # editing never moves it
    approved = master.post(f"/expenses/{exp['id']}/approve?workspace_id={MASTER}", json={})
    assert approved.status_code == 200 and approved.json()["approved_by"] == "u_master"
    paid = master.post(f"/expenses/{exp['id']}/mark-paid", json={
        "account_id": bank["id"], "paid_at": "2026-05-11", "file_names": [], "idempotency_key": "key-club-0001"})
    assert paid.status_code == 200 and paid.json()["workspace_id"] == FEM
    assert master.get(f"/bank-accounts/{bank['id']}").json()["balance"] == 0
    adj = master.post(f"/bank-accounts/{bank['id']}/adjustments", json={"amount": 50, "date": "2026-05-12"})
    assert adj.status_code == 200 and adj.json()["workspace_id"] == FEM


def test_someone_who_admins_no_category_gets_403_everywhere(club):
    exp = make_expense(club, ws=FEM, user="u_fem")
    for roles in ({FEM: "user"}, {MASTER: "coach"}, {}, {FEM: "admin:disabled"}, {FOREIGN_WS: "admin"}):
        client = build_client(club, user="u_member", workspace_roles=roles)
        assert client.get("/expenses").status_code == 403, roles
        assert client.get(f"/expenses?workspace_id={FEM}").status_code == 403, roles
        assert client.get(f"/expenses/{exp['id']}").status_code == 403, roles
        assert client.get("/bank-accounts").status_code == 403, roles
        assert client.post(f"/expenses?workspace_id={FEM}", json=EXPENSE).status_code == 403, roles
    assert build_client(club, user="u_fem", workspace_roles={FEM: "admin"}, club=False).get("/expenses").status_code == 403


def test_another_club_is_404_and_never_listed(club):
    theirs_bank = make_bank(club, acct="acc2", user="x")
    theirs = make_expense(club, acct="acc2", user="x")
    client = build_client(club, user="u_fem", workspace_roles={FEM: "admin"})
    assert client.get(f"/expenses/{theirs['id']}").status_code == 404
    assert client.put(f"/expenses/{theirs['id']}", json={"detail": "x"}).status_code == 404
    assert client.post(f"/expenses/{theirs['id']}/approve", json={}).status_code == 404
    assert client.delete(f"/expenses/{theirs['id']}").status_code == 404
    assert client.get(f"/bank-accounts/{theirs_bank['id']}").status_code == 404
    assert client.get("/expenses").json() == [] and client.get("/bank-accounts").json() == []
    assert client.get(f"/expenses?workspace_id={FOREIGN_WS}").json() == []


def test_workspace_id_filters_lists(club):
    fem = make_expense(club, ws=FEM, user="u_fem", detail="Femenino")
    mas = make_expense(club, ws=MASTER, user="u_master", detail="Master")
    fem_bank, mas_bank = make_bank(club, ws=FEM, name="A"), make_bank(club, ws=MASTER, name="B")
    client = build_client(club, user="u_fem", workspace_roles={FEM: "admin"})
    assert {e["id"] for e in client.get("/expenses").json()} == {fem["id"], mas["id"]}
    assert [e["id"] for e in client.get(f"/expenses?workspace_id={MASTER}").json()] == [mas["id"]]
    assert [e["id"] for e in client.get(f"/expenses?workspace_id={FEM}&status=pendiente").json()] == [fem["id"]]
    assert [b["id"] for b in client.get(f"/bank-accounts?workspace_id={MASTER}").json()] == [mas_bank["id"]]
    assert {b["id"] for b in client.get("/bank-accounts").json()} == {fem_bank["id"], mas_bank["id"]}


def test_create_files_the_row_under_a_category_of_this_club_or_422(club):
    client = build_client(club, user="u_fem", workspace_roles={FEM: "admin"})
    created = client.post(f"/expenses?workspace_id={MASTER}", json=EXPENSE)  # admin of Femenino, files it in Master
    assert created.status_code == 200 and created.json()["workspace_id"] == MASTER
    for bad in (FOREIGN_WS, "ws_missing"):
        assert client.post(f"/expenses?workspace_id={bad}", json=EXPENSE).status_code == 422, bad
        assert client.post(f"/bank-accounts?workspace_id={bad}", json={
            "name": "x", "type": "cash", "opening_balance": 0, "opening_balance_date": "2026-01-01"}).status_code == 422
    assert client.post("/expenses", json=EXPENSE).status_code == 422  # a new row needs its category
    assert [e["id"] for e in client.get("/expenses").json()] == [created.json()["id"]]  # nothing else written


def test_update_can_move_the_expense_to_another_category_of_the_club(club):
    exp = make_expense(club, ws=FEM, user="u_fem")
    club.expenses.approve(exp["id"], None, ACC, "u_master")
    moved = club.expenses.update(exp["id"], UpdateExpense(workspace_id=MASTER), FEM, ACC, "u_fem")
    assert moved["workspace_id"] == MASTER and moved["status"] == "aprobado"  # a label: no new approval
    with pytest.raises(HTTPException) as exc:
        club.expenses.update(exp["id"], UpdateExpense(workspace_id=FOREIGN_WS), None, ACC, "u_fem")
    assert status(exc) == 422
    same = club.expenses.update(exp["id"], UpdateExpense(workspace_id="", detail="x"), None, ACC, "u_fem")
    assert same["workspace_id"] == MASTER and same["detail"] == "x"  # blank = keep it


def test_club_list_follows_pagination_across_categories(club):
    made = [make_expense(club, ws=(FEM if n % 2 else MASTER), user="u_fem", detail=f"e{n}") for n in range(7)]
    make_expense(club, acct="acc2", user="x")  # another club, interleaved in the same table
    calls = []
    real_query = club.expense_repo.table.query

    def spy(**kwargs):
        calls.append(kwargs)
        return real_query(**kwargs)

    club.expense_repo.page_limit = 2
    club.expense_repo._table = type("T", (), {"query": staticmethod(spy)})()
    listed = club.expenses.list_expenses(None, ACC)
    assert sorted(e["id"] for e in listed) == sorted(e["id"] for e in made)
    assert len(calls) >= 4 and "FilterExpression" not in calls[0]  # really paginated, no workspace filter
    assert len(club.expenses.list_expenses(MASTER, ACC)) == 4


# ------------------------------------------------------------------ "another admin must approve", club-wide
def test_another_admin_rule_counts_the_admins_of_the_whole_club(finance_db):
    # Femenino has ONE admin; before 2026-11-18 she could approve her own expense. The club has two admins now.
    env = build_env({("u_fem", FEM): "admin", ("u_master", MASTER): "admin"})
    exp = make_expense(env, ws=FEM, user="u_fem")
    with pytest.raises(HTTPException) as exc:
        env.expenses.approve(exp["id"], FEM, ACC, "u_fem")
    assert status(exc) == 409
    assert env.expenses.approve(exp["id"], FEM, ACC, "u_master")["status"] == "aprobado"


@pytest.mark.parametrize("roles", [
    {("solo", FEM): "admin", ("solo", MASTER): "admin"},       # one person admins every category
    {("solo", FEM): "admin", ("old", MASTER): "admin:disabled", ("player", MASTER): "user"},
])
def test_a_club_with_a_single_active_admin_can_self_approve(finance_db, roles):
    env = build_env(roles)
    exp = make_expense(env, ws=FEM, user="solo")
    assert env.expenses.approve(exp["id"], None, ACC, "solo")["approved_by"] == "solo"


# ------------------------------------------------------------------ budget, club-wide
@pytest.fixture
def budget(finance_db):
    return BudgetService(BudgetItemRepo(), BudgetQuantityRepo(), FakeWorkspaces())


def test_budget_items_of_every_category_are_listed_together_and_filterable(budget):
    fem = budget.create_item(ACC, FEM, "Cancha", "Cancha Servita", 800000)
    mas = budget.create_item(ACC, MASTER, "Arbitraje", "Arbitro", 90000)
    budget.create_item("acc2", FOREIGN_WS, "Cancha", "Otra", 1)
    assert [i["id"] for i in budget.list_items(ACC)] == [mas["id"], fem["id"]]  # category, then name
    assert [i["id"] for i in budget.list_items(ACC, MASTER)] == [mas["id"]]
    with pytest.raises(BudgetValidationError):
        budget.create_item(ACC, FOREIGN_WS, "Cancha", "x", 1)
    with pytest.raises(BudgetValidationError):
        budget.create_item(ACC, None, "Cancha", "x", 1)
    moved = budget.update_item(ACC, FEM, fem["id"], "Cancha", "Cancha Servita", 800000, None, MASTER)
    assert moved["workspace_id"] == MASTER
    with pytest.raises(BudgetValidationError):
        budget.update_item(ACC, None, fem["id"], "Cancha", "Cancha Servita", 800000, None, FOREIGN_WS)


def test_legacy_duplicate_names_of_two_categories_coexist_and_stay_editable(budget):
    # Written as the old per-workspace API allowed it (the same name in two categories), never migrated.
    for item_id, ws in (("bgi_fem", FEM), ("bgi_mas", MASTER)):
        budget_item_table().put_item(Item={"id": item_id, "account_id": ACC, "workspace_id": ws, "category": "Cancha",
                                           "name": "Cancha Servita", "unit_cost": 800000, "is_active": True})
    assert {i["id"] for i in budget.list_items(ACC)} == {"bgi_fem", "bgi_mas"}  # both shown
    assert budget.update_item(ACC, None, "bgi_mas", "Cancha", "cancha  servita", 850000, None)["unit_cost"] == 850000
    assert budget.delete_item(ACC, None, "bgi_mas")["is_active"] is False
    with pytest.raises(BudgetConflict):  # a NEW duplicate (or re-activating one) is refused club-wide
        budget.update_item(ACC, None, "bgi_mas", "Cancha", "Cancha Servita", 850000, True)
    with pytest.raises(BudgetConflict):
        budget.create_item(ACC, MASTER, "Cancha", "CANCHA SERVITA", 1)


def test_budget_quantities_are_per_month_for_the_club(budget):
    fem = budget.create_item(ACC, FEM, "Cancha", "Cancha", 800000)["id"]
    mas = budget.create_item(ACC, MASTER, "Arbitraje", "Arbitro", 90000)["id"]
    out = budget.set_quantities(ACC, None, "2026-11", [{"item_id": fem, "quantity": 4}, {"item_id": mas, "quantity": 2}])
    assert out == sorted([{"item_id": fem, "quantity": 4}, {"item_id": mas, "quantity": 2}], key=lambda r: r["item_id"])
    assert budget.list_quantities(ACC, MASTER, "2026-11") == [{"item_id": mas, "quantity": 2}]
    row = budget_quantity_table().get_item(Key={"id": f"bgq_{mas}_2026-11"})["Item"]
    assert row["workspace_id"] == MASTER  # the row follows its item's category
    # an old client standing in Femenino saves only its line and reads back its category: Master is untouched
    assert budget.set_quantities(ACC, FEM, "2026-11", [{"item_id": fem, "quantity": 5}]) == [{"item_id": fem, "quantity": 5}]
    assert {r["item_id"]: r["quantity"] for r in budget.list_quantities(ACC, None, "2026-11")} == {fem: 5, mas: 2}
    with pytest.raises(BudgetValidationError):  # the same item twice in one month
        budget.set_quantities(ACC, None, "2026-11", [{"item_id": fem, "quantity": 1}, {"item_id": fem, "quantity": 2}])


def test_existing_quantity_rows_are_read_without_migration(budget):
    item = budget.create_item(ACC, MASTER, "Cancha", "Cancha", 1)["id"]
    budget_quantity_table().put_item(Item={  # a row written by the old API, in the item's workspace
        "id": f"bgq_{item}_2026-10", "account_id": ACC, "workspace_id": MASTER, "item_id": item, "month": "2026-10",
        "quantity": 3})
    assert budget.list_quantities(ACC, None, "2026-10") == [{"item_id": item, "quantity": 3}]
    assert budget.list_quantities(ACC, FEM, "2026-10") == []


def test_expense_can_use_a_budget_item_of_another_category(club, budget):
    club.expenses.budget_items = BudgetItemRepo()
    item = budget.create_item(ACC, MASTER, "Cancha", "Cancha", 1)
    exp = club.expenses.create(CreateExpense(**EXPENSE, budget_item_id=item["id"], budget_quantity=1), FEM, ACC, "u_fem")
    assert exp["budget_item_id"] == item["id"] and exp["workspace_id"] == FEM
