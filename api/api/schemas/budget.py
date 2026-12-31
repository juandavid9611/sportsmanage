"""Pydantic models for the budget catalog (snake_case on the wire)."""
from typing import Any, Literal

from pydantic import BaseModel, StrictInt


class BudgetItemCreate(BaseModel):
    category: str
    name: str
    unit_cost: Any  # validated by core.finance_money.parse_money (Decimal exactness)
    kind: Literal["expense", "income"] = "expense"  # income = money the club expects to receive; fixed on create


class BudgetItemUpdate(BaseModel):
    category: str
    name: str
    unit_cost: Any
    is_active: bool | None = None
    # Category (workspace of this club) to move the item to; null / absent = keep it where it is.
    workspace_id: str | None = None


class BudgetQuantityIn(BaseModel):
    item_id: str
    quantity: StrictInt
    # Price of the item in THIS month. Absent / null = keep the stored one (or the catalog price if there is none).
    unit_cost: Any = None
