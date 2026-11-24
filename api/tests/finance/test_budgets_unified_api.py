"""GET /budgets: the unified Budget read model over the monthly and tournament budgets (read-only)."""
from decimal import Decimal

import pytest

import di
from api.budgets_unified import router
from core.budget_model import monthly_budget
from repositories.budget_item_repo_ddb import BudgetItemRepo
from repositories.budget_quantity_repo_ddb import BudgetQuantityRepo
from repositories.finance_tournament_repo_ddb import FinanceTournamentRepo
from services.budget_read_service import BudgetReadService
from services.budget_service import BudgetService
from services.finance_tournament_service import compute_summary
from tests.finance.finance_tournament_support import TRN, build_tournament_client, make_tournament_service, put_tournament
from tests.finance.test_expenses_support import ACC, WS, FakeWorkspaces

LINES = [{"id": "ftl_1", "name": "Inscripcion", "category": "Torneos", "amount": Decimal("5000000"), "per_player": False},
         {"id": "ftl_2", "name": "Uniformes", "category": "Indumentaria", "amount": Decimal("50000"), "per_player": True}]


@pytest.fixture
def env(finance_db):
    budget = BudgetService(BudgetItemRepo(), BudgetQuantityRepo(), FakeWorkspaces())
    read = BudgetReadService(BudgetItemRepo(), BudgetQuantityRepo(), FinanceTournamentRepo())

    def client(**kwargs):
        c = build_tournament_client(make_tournament_service(), **kwargs)
        c.app.include_router(router)
        c.app.dependency_overrides[di.get_budget_read_service] = lambda: read
        return c

    return budget, client


def test_monthly_equals_the_mapping_of_items_and_quantities(env):
    budget, client = env
    ball = budget.create_item(ACC, WS, "Cancha", "Balones", 50000)
    field = budget.create_item(ACC, WS, "Cancha", "Cancha Servita", 525000)
    budget.create_item(ACC, WS, "Cancha", "Sin cantidad", 1)
    budget.set_quantities(ACC, WS, "2026-11", [{"item_id": ball["id"], "quantity": 3},
                                               {"item_id": field["id"], "quantity": 2}])
    budget.set_quantities(ACC, WS, "2026-12", [{"item_id": ball["id"], "quantity": 9}])
    body = client().get("/budgets", params={"period": "2026-11"}).json()
    assert body == monthly_budget("2026-11", budget.list_items(ACC), budget.list_quantities(ACC, None, "2026-11"))
    assert {line["id"]: line["amount"] for line in body["lines"]} == {ball["id"]: 150000, field["id"]: 1050000}


def test_subject_matches_compute_summary(env):
    _, client = env
    tournament = put_tournament(lines=LINES)
    body = client().get("/budgets", params={"subject_type": "finance_tournament", "subject_id": TRN}).json()
    expected = compute_summary(tournament, [], [])["expected"]
    assert body["kind"] == "subject" and body["subject"] == {"type": "finance_tournament", "id": TRN}
    assert body["expected_income"] == expected["income"]
    assert sum(line["amount"] for line in body["lines"]) == expected["costs"]


def test_another_clubs_tournament_is_404(env):
    _, client = env
    put_tournament("ftn_other", account="acc2")
    response = client().get("/budgets", params={"subject_type": "finance_tournament", "subject_id": "ftn_other"})
    assert response.status_code == 404
    assert client().get("/budgets", params={"subject_type": "team", "subject_id": TRN}).status_code == 404


def test_non_admin_is_403(env):
    _, client = env
    assert client(workspace_roles={WS: "user"}).get("/budgets", params={"period": "2026-11"}).status_code == 403


@pytest.mark.parametrize("params", [
    {}, {"period": "2026-11", "subject_type": "finance_tournament", "subject_id": TRN},
    {"subject_type": "finance_tournament"}, {"subject_id": TRN}, {"period": "2026-13"},
])
def test_exactly_one_selector_is_required(env, params):
    _, client = env
    assert client().get("/budgets", params=params).status_code == 422
