"""Budget catalog (items) and monthly quantities.

Club scope (Daniel, 2026-11-18): the budget belongs to the club. Any admin of a category of the club sees and edits
every item and every month's quantities. Each item keeps the `workspace_id` (category) it was created in: an optional
filter, the target category on create (a workspace of the account, else 422) and movable on update.
Names are unique per expense category among the ACTIVE items of the whole club for new names; items of different
workspaces that already shared a name before this change keep coexisting (editing them without renaming is allowed).

Expected income: an item with `kind = "income"` is money the club expects to receive (e.g. 45 fees x 120,000). It uses
the same quantities. Items without `kind` are expenses, and lists leave income items out unless they are asked for,
so older clients never see them.

Price per month: a quantity row may store its own `unit_cost`; without it the month follows the catalog price. That
way a new price this month does not rewrite the months already budgeted.
"""
import re
from datetime import datetime, timezone
from typing import Any

from api.schemas.finance_constants import (BUDGET_INCOME_CATEGORIES, BUDGET_KINDS, EXPENSE_CATEGORIES, ID_PREFIXES,
                                           MAX_NAME)
from core.finance_money import MoneyError, new_id, parse_money, plain_number
from repositories.budget_item_repo_ddb import BudgetItemRepo
from repositories.budget_quantity_repo_ddb import BudgetQuantityRepo, quantity_id
from services.finance_access import is_club_workspace

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_QUANTITY = 100000


class BudgetNotFound(Exception):
    pass


class BudgetConflict(Exception):
    pass


class BudgetValidationError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def item_kind(item: dict[str, Any]) -> str:
    return item.get("kind") or "expense"


def _quantity_out(row: dict[str, Any]) -> dict[str, Any]:
    out = {"item_id": row["item_id"], "quantity": int(row["quantity"])}
    if row.get("unit_cost") is not None:
        out["unit_cost"] = plain_number(row["unit_cost"])
    return out


def _money(value: Any):
    try:
        return parse_money(value)
    except MoneyError as exc:
        raise BudgetValidationError(f"unit_cost: {exc}") from None


def _item_out(item: dict[str, Any]) -> dict[str, Any]:
    out = {
        "id": item["id"],
        "workspace_id": item["workspace_id"],
        "category": item["category"],
        "name": item["name"],
        "unit_cost": plain_number(item["unit_cost"]),
        "is_active": bool(item.get("is_active", True)),
        "created_at": item.get("created_at"),
        "updated_at": item.get("updated_at"),
    }
    if item_kind(item) != "expense":
        out["kind"] = item_kind(item)
    return out


def _name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def validate_month(month: str) -> str:
    if not isinstance(month, str) or not MONTH_RE.match(month):
        raise BudgetValidationError("month must be YYYY-MM")
    return month


class BudgetService:
    def __init__(self, item_repo: BudgetItemRepo, quantity_repo: BudgetQuantityRepo, workspaces):
        self._items = item_repo
        self._quantities = quantity_repo
        self._workspaces = workspaces  # .get(workspace_id, account_id) -> dict | None (tenant checked)

    def _club_workspace(self, account_id: str, workspace_id: str | None) -> str:
        if not is_club_workspace(self._workspaces, workspace_id, account_id):
            raise BudgetValidationError("workspace_id must be a category (workspace) of this club")
        return workspace_id

    # ------------------------------------------------------------------ items
    def list_items(self, account_id: str, workspace_id: str | None = None,
                   include_income: bool = False) -> list[dict[str, Any]]:
        """Every expense item of the club (active and inactive), plus the income ones if `include_income`;
        `workspace_id` keeps only one category."""
        items = [i for i in self._items.list_by_account(account_id, workspace_id)
                 if include_income or item_kind(i) == "expense"]
        items.sort(key=lambda i: (i["category"], _name_key(i["name"]), i["id"]))
        return [_item_out(i) for i in items]

    def _clean(self, kind: str, category: Any, name: Any, unit_cost: Any) -> tuple[str, str, Any]:
        categories = BUDGET_INCOME_CATEGORIES if kind == "income" else EXPENSE_CATEGORIES
        if category not in categories:
            raise BudgetValidationError(f"category must be one of: {', '.join(categories)}")
        name = " ".join(name.split()) if isinstance(name, str) else ""
        if not name or len(name) > MAX_NAME:
            raise BudgetValidationError(f"name is required and at most {MAX_NAME} characters")
        return category, name, _money(unit_cost)

    def _ensure_unique(self, account_id: str, kind: str, category: str, name: str, exclude_id: str | None):
        """No other ACTIVE item of the club with the same (kind, category, name)."""
        key = _name_key(name)
        for other in self._items.list_by_account(account_id):
            if (
                other["id"] != exclude_id
                and other.get("is_active", True)
                and item_kind(other) == kind
                and other["category"] == category
                and _name_key(other["name"]) == key
            ):
                raise BudgetConflict("An active budget item with this name already exists in this category in the club")

    def create_item(self, account_id: str, workspace_id: str | None, category: Any, name: Any,
                    unit_cost: Any, kind: str = "expense") -> dict[str, Any]:
        """`workspace_id` = category the item is filed under (default in the web: the current one)."""
        self._club_workspace(account_id, workspace_id)
        if kind not in BUDGET_KINDS:
            raise BudgetValidationError(f"kind must be one of: {', '.join(BUDGET_KINDS)}")
        category, name, cost = self._clean(kind, category, name, unit_cost)
        self._ensure_unique(account_id, kind, category, name, None)
        now = _now()
        item = {
            "id": new_id(ID_PREFIXES["budget_item"]),
            "account_id": account_id,
            "workspace_id": workspace_id,
            "category": category,
            "name": name,
            "unit_cost": cost,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        if kind != "expense":
            item["kind"] = kind
        self._items.create(item)
        return _item_out(item)

    def update_item(self, account_id: str, workspace_id: str | None, item_id: str, category: Any, name: Any,
                    unit_cost: Any, is_active: bool | None, new_workspace_id: str | None = None) -> dict[str, Any]:
        """`workspace_id` is the caller's category (not used for access: tenant only). `new_workspace_id` moves
        the item to another category of the club."""
        current = self._items.get(item_id, account_id)
        if not current:
            raise BudgetNotFound("Budget item not found")
        kind = item_kind(current)
        category, name, cost = self._clean(kind, category, name, unit_cost)
        active = current.get("is_active", True) if is_active is None else is_active
        was_active = current.get("is_active", True)
        same_name = current["category"] == category and _name_key(current["name"]) == _name_key(name)
        if active and not (was_active and same_name):
            # renamed, re-categorised or re-activated: unique in the club. An unchanged active name is left alone
            # so duplicates that already existed in two workspaces stay editable.
            self._ensure_unique(account_id, kind, category, name, item_id)
        target_ws = current["workspace_id"]
        if new_workspace_id and new_workspace_id != target_ws:
            target_ws = self._club_workspace(account_id, new_workspace_id)
        updated = {**current, "workspace_id": target_ws, "category": category, "name": name, "unit_cost": cost,
                   "is_active": active, "updated_at": _now()}
        self._items.replace(updated, expected_workspace_id=current["workspace_id"])
        return _item_out(updated)

    def delete_item(self, account_id: str, workspace_id: str | None, item_id: str) -> dict[str, Any]:
        """Soft delete (idempotent). Quantities of past months stay readable. Tenant check only."""
        current = self._items.get(item_id, account_id)
        if not current:
            raise BudgetNotFound("Budget item not found")
        if not current.get("is_active", True):
            return _item_out(current)
        updated = {**current, "is_active": False, "updated_at": _now()}
        self._items.replace(updated)
        return _item_out(updated)

    # ------------------------------------------------------------- quantities
    def list_quantities(self, account_id: str, workspace_id: str | None, month: str) -> list[dict[str, Any]]:
        """The month's rows of the club. With `workspace_id`, only the rows of the items filed under that category
        (by the item's CURRENT category, so a moved item follows its new category)."""
        validate_month(month)
        rows = self._quantities.list_for_month(account_id, None, month)
        if workspace_id:
            ids = {i["id"] for i in self._items.list_by_account(account_id, workspace_id)}
            rows = [r for r in rows if r["item_id"] in ids]
        rows.sort(key=lambda r: r["item_id"])
        return [_quantity_out(r) for r in rows]

    def set_quantities(self, account_id: str, workspace_id: str | None, month: str,
                       entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Upsert the listed items for the month; unlisted ones are untouched; quantity 0 deletes. An entry without
        `unit_cost` keeps the price already stored for the month.

        Any item of the club may be listed (the row id `bgq_<item_id>_<month>` is unique club-wide, so an item can
        only appear once per month). Everything is validated before the first write. `workspace_id` only filters
        the list returned (old clients read back the rows of their category).
        """
        validate_month(month)
        seen: set[str] = set()
        duplicates: list[str] = []
        for entry in entries:
            item_id = entry["item_id"]
            quantity = entry["quantity"]
            if isinstance(quantity, bool) or not isinstance(quantity, int) or not 0 <= quantity <= MAX_QUANTITY:
                raise BudgetValidationError(f"quantity must be an integer between 0 and {MAX_QUANTITY}")
            if item_id in seen and item_id not in duplicates:
                duplicates.append(item_id)
            seen.add(item_id)
        if duplicates:
            raise BudgetValidationError(f"Duplicate item_id in body: {', '.join(duplicates)}")

        known = {i["id"]: i for i in self._items.list_by_account(account_id)}
        unknown = sorted(seen - set(known))
        if unknown:
            raise BudgetValidationError(f"Unknown item_id for this club: {', '.join(unknown)}")

        # Prices first: a bad one must fail before any write.
        prices = {e["item_id"]: _money(e["unit_cost"]) for e in entries
                  if e["quantity"] and e.get("unit_cost") is not None}
        if any(e["quantity"] and e["item_id"] not in prices for e in entries):
            stored = {r["item_id"]: r.get("unit_cost")
                      for r in self._quantities.list_for_month(account_id, None, month)}
            prices = {**stored, **prices}

        puts, deletes = [], []
        for entry in entries:
            row_id = quantity_id(entry["item_id"], month)
            if entry["quantity"] == 0:
                deletes.append(row_id)
            else:
                row = {
                    "id": row_id,
                    "account_id": account_id,
                    "workspace_id": known[entry["item_id"]]["workspace_id"],  # the row follows its item
                    "item_id": entry["item_id"],
                    "month": month,
                    "quantity": entry["quantity"],
                }
                if prices.get(entry["item_id"]) is not None:
                    row["unit_cost"] = prices[entry["item_id"]]
                puts.append(row)
        self._quantities.apply(puts, deletes)
        return self.list_quantities(account_id, workspace_id, month)
