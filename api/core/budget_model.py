"""One Budget read shape over today's two budget models (no data moves).

Monthly budgets come from `BudgetItem` + `BudgetQuantity`; subject budgets come from `FinanceTournament.lines`.
Pure: the caller passes the stored rows. Wire numbers follow the budget routes (int when integral).
"""
from decimal import Decimal
from typing import Any, Iterable

from core.finance_money import plain_number

SOURCE_ITEM = "budget_item"
SOURCE_TOURNAMENT_LINE = "finance_tournament_line"
SUBJECT_FINANCE_TOURNAMENT = "finance_tournament"


def _dec(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value or 0))


def _line(line_id: Any, name: Any, category: Any, unit_cost: Decimal, quantity: Decimal, source: str) -> dict[str, Any]:
    return {"id": line_id, "name": name, "category": category, "unit_cost": plain_number(unit_cost),
            "quantity": plain_number(quantity), "amount": plain_number(unit_cost * quantity), "source": source}


def _name_key(name: Any) -> str:
    return " ".join(str(name or "").split()).casefold()


def monthly_budget(month: str, items: Iterable[dict[str, Any]], quantities: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """One line per expense item with a quantity row for the month (inactive items still count: past months), at the
    price of that month (the catalog price if the row has none). Income items add up to `expected_income`."""
    row_of = {q["item_id"]: q for q in quantities}

    def price(item: dict[str, Any]) -> Decimal:
        own = row_of[item["id"]].get("unit_cost")
        return _dec(item.get("unit_cost") if own is None else own)

    planned = [i for i in items if i["id"] in row_of]
    income = [i for i in planned if i.get("kind") == "income"]
    ordered = sorted((i for i in planned if i.get("kind") != "income"), key=lambda i: (i.get("category") or "", _name_key(i.get("name")), i["id"]))
    lines = [_line(i["id"], i.get("name"), i.get("category"), price(i),
                   _dec(row_of[i["id"]].get("quantity")), SOURCE_ITEM)
             for i in ordered]
    expected = sum((price(i) * _dec(row_of[i["id"]].get("quantity")) for i in income), Decimal(0))
    return {"kind": "monthly", "period": month, "subject": None, "name": month,
            "expected_income": plain_number(expected) if income else None, "lines": lines}


def subject_budget(finance_tournament: dict[str, Any]) -> dict[str, Any]:
    """One line per tournament cost line; the same expected income/cost rules as `compute_summary`."""
    players = int(finance_tournament.get("expected_players") or 0)
    lines = [_line(line["id"], line.get("name"), line.get("category"), _dec(line.get("amount")),
                   Decimal(players) if line.get("per_player") else Decimal(1), SOURCE_TOURNAMENT_LINE)
             for line in finance_tournament.get("lines") or []]
    budget = {"kind": "subject", "period": None,
              "subject": {"type": SUBJECT_FINANCE_TOURNAMENT, "id": finance_tournament["id"]},
              "name": finance_tournament.get("name"),
              "expected_income": plain_number(_dec(finance_tournament.get("price_per_player")) * players),
              "lines": lines}
    if finance_tournament.get("currency"):
        budget["currency"] = finance_tournament["currency"]
    return budget
