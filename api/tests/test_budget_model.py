from decimal import Decimal

from core.budget_model import monthly_budget, subject_budget


def test_monthly_budget_from_items_and_quantities():
    items = [{"id": "bgi_1", "name": "Balones", "category": "Indumentaria", "unit_cost": Decimal("50000"),
              "is_active": True},
             {"id": "bgi_2", "name": "Viejo", "category": "Otros", "unit_cost": Decimal("1"), "is_active": False}]
    quantities = [{"item_id": "bgi_1", "quantity": 3}, {"item_id": "bgi_2", "quantity": 2}]
    budget = monthly_budget("2026-11", items, quantities)
    assert budget["kind"] == "monthly" and budget["period"] == "2026-11" and budget["subject"] is None
    assert budget["lines"] == [
        {"id": "bgi_1", "name": "Balones", "category": "Indumentaria", "unit_cost": 50000, "quantity": 3,
         "amount": 150000, "source": "budget_item"},
        {"id": "bgi_2", "name": "Viejo", "category": "Otros", "unit_cost": 1, "quantity": 2, "amount": 2,
         "source": "budget_item"},  # inactive items with a quantity that month still count (past months)
    ]


def test_monthly_budget_skips_items_without_quantity():
    assert monthly_budget("2026-11", [{"id": "bgi_1", "name": "x", "category": "c", "unit_cost": 1}], [])["lines"] == []


def test_subject_budget_from_a_finance_tournament():
    ft = {"id": "ftn_1", "name": "Lichi Cup", "currency": "COP", "expected_players": 30,
          "price_per_player": Decimal("200000"),
          "lines": [{"id": "ftl_1", "name": "Inscripcion", "category": "Torneos", "amount": Decimal("5000000"),
                     "per_player": False},
                    {"id": "ftl_2", "name": "Uniformes", "category": "Indumentaria", "amount": Decimal("50000"),
                     "per_player": True}]}
    budget = subject_budget(ft)
    assert budget["kind"] == "subject" and budget["subject"] == {"type": "finance_tournament", "id": "ftn_1"}
    assert budget["expected_income"] == 6000000
    assert [(line["quantity"], line["amount"]) for line in budget["lines"]] == [(1, 5000000), (30, 1500000)]
