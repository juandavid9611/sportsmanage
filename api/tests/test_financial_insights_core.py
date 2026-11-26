"""Financial pillar core: scope from memberships, and the money rules (literal numbers, web parity)."""
import json
from datetime import date
from decimal import Decimal

import pytest

from core import financial_insights as fi
from core.financial_insights import (
    FinancialScope, budget, cash, collection, expenses_pending, filter_by_workspace, month_balance, my_payments,
    receivables, require_club, to_plain, top_debtors,
)
from core.finance_debt import paid_amount
from core.insights import ScopeError

ACC = "acc1"


def resolve_financial_scope(memberships, account_id, requested_workspace_id, product="club"):
    return fi.resolve_financial_scope(memberships, account_id, requested_workspace_id, product=product)


def membership(role="user", ws="ws1", status="active", account=ACC):
    return {"role": role, "workspace_id": ws, "status": status, "account_id": account}


def charge(status="pending", price="100000", paid=None, *, user="u1", due="2026-11-30", created="2026-11-01",
           group="ws1", cid=None, name=None, created_time=1, category="Mensualidad"):
    row = {"id": cid or f"pr-{user}-{status}-{price}-{due}", "account_id": ACC, "user_id": user, "user_group": group,
           "payment_status": status, "user_price": Decimal(price), "due_date": due, "create_date": created,
           "created_time": created_time, "category": category,
           "payment_request_to": {"id": user, "name": name or f"Name {user}", "email": f"{user}@example.com"}}
    if paid is not None:
        row["paid_amount"] = Decimal(paid)
    if due is None:
        del row["due_date"]
    return row


# ---------------------------------------------------------------- scope

def test_any_active_workspace_admin_gets_the_account_scope():
    scope = resolve_financial_scope([membership("user", "ws1"), membership("admin", "ws2")], ACC, None)
    assert scope == FinancialScope("account", None, False)


def test_admin_narrowing_sets_club_wide_omitted_and_is_not_checked_against_memberships():
    scope = resolve_financial_scope([membership("admin", "ws2")], ACC, "ws9")
    assert scope == FinancialScope("account", frozenset({"ws9"}), True)


@pytest.mark.parametrize("role", ["coach", "user"])
def test_coaches_and_players_get_self_with_their_workspaces(role):
    scope = resolve_financial_scope([membership(role, "ws1"), membership("user", "ws2")], ACC, None)
    assert scope == FinancialScope("self", frozenset({"ws1", "ws2"}), False)


def test_a_player_may_narrow_to_an_own_workspace_only():
    mems = [membership("user", "ws1"), membership("coach", "ws2")]
    assert resolve_financial_scope(mems, ACC, "ws2") == FinancialScope("self", frozenset({"ws2"}), False)
    with pytest.raises(ScopeError):
        resolve_financial_scope(mems, ACC, "ws_foreign")


@pytest.mark.parametrize("bad", [
    membership("admin", status="disabled"),
    membership("admin", account="acc_other"),
    membership("admin", ws=None),
    membership("admin", ws=""),
])
def test_disabled_foreign_or_workspaceless_memberships_grant_nothing(bad):
    with pytest.raises(ScopeError):
        resolve_financial_scope([bad], ACC, None)
    # next to a plain active membership they do not lift it to the account scope
    assert resolve_financial_scope([bad, membership("user", "ws1")], ACC, None).kind == "self"


def test_no_membership_raises():
    with pytest.raises(ScopeError):
        resolve_financial_scope([], ACC, None)


def test_the_product_decides_finance_manage():
    with pytest.raises(TypeError):
        fi.resolve_financial_scope([membership("admin")], ACC, None)  # the product is never assumed
    # an admin of a tournament account holds no finance:manage: never the account's money
    assert resolve_financial_scope([membership("admin")], ACC, None, product="tournament").kind == "self"


@pytest.mark.parametrize("account", [
    None, {"product": "tournament"}, {"product": "galaxy"}, {"settings": {"account_type": "tournament"}},
])
def test_require_club_refuses_missing_tournament_and_unknown_accounts(account):
    with pytest.raises(ScopeError):
        require_club(account)


@pytest.mark.parametrize("account", [{"product": "club"}, {"settings": {"account_type": "club"}}, {}])
def test_require_club_accepts_club_accounts(account):
    assert require_club(account) == "club"  # no stored product = club, as account_product and the finance checker


def test_legacy_membership_without_account_id_counts():
    mem = membership("admin")
    del mem["account_id"]
    assert resolve_financial_scope([mem], ACC, None).kind == "account"


# ---------------------------------------------------------------- paid amount (moved rule, alias kept)

def test_paid_amount_rule_and_alias():
    from services.payment_request_service import paid_amount_of
    assert paid_amount_of is paid_amount
    assert paid_amount(charge("paid")) == Decimal("100000")          # legacy paid row: in full
    assert paid_amount(charge("partial", paid="40000")) == Decimal("40000")
    assert paid_amount(charge("pending")) == 0
    assert paid_amount({"payment_status": "paid", "user_price": None}) == 0


# ---------------------------------------------------------------- my_payments

TODAY = date(2026, 11, 20)


def test_my_payments_literal_numbers():
    rows = [
        charge("pending", "100000", due="2026-11-25", cid="a"),
        charge("partial", "80000", "30000", due="2026-11-22", cid="b"),
        charge("overdue", "50000", "10000", due="2026-10-30", cid="c"),
        charge("approval_pending", "20000", due="2026-12-05", cid="d"),
        charge("paid", "70000", due="2026-11-21", cid="e"),
        charge("canceled", "999", due="2026-11-21", cid="f"),
    ]
    stats = my_payments(rows, TODAY)
    assert stats == {"outstanding": Decimal("210000"), "openCharges": 4, "overdueCharges": 1,
                     "overdueAmount": Decimal("40000"), "nextDueDate": "2026-11-22",
                     "nextDueAmount": Decimal("50000")}


def test_my_payments_next_due_sums_same_day_and_handles_none():
    rows = [charge("pending", "10", due="2026-11-20T00:00:00", cid="a"), charge("pending", "5", due="2026-11-20", cid="b"),
            charge("pending", "7", due=None, cid="c")]
    stats = my_payments(rows, TODAY)
    assert stats["nextDueDate"] == "2026-11-20" and stats["nextDueAmount"] == 15
    empty = my_payments([], TODAY)
    assert empty == {"outstanding": 0, "openCharges": 0, "overdueCharges": 0, "overdueAmount": 0,
                     "nextDueDate": None, "nextDueAmount": None}


def test_my_payments_carries_no_personal_fields():
    out = json.dumps(to_plain(my_payments([charge("pending", name="Secret Person")], TODAY)))
    assert "Secret" not in out and "example.com" not in out and "u1" not in out


# ---------------------------------------------------------------- collection (parity: income-budget.test.js)

def web_request(status="pending", total=100000, paid=None, category="Entrenos", due="2026-11-30"):
    """A fixture of income-budget.test.js, as the stored row it comes from."""
    return charge(status, str(total), None if paid is None else str(paid), due=due, category=category,
                  cid=f"{status}-{total}-{paid}-{category}")


def test_collection_parity_budgeted_collected():
    rows = [web_request("paid"), web_request("partial", paid=40000), web_request("pending", paid=0),
            web_request("overdue"), web_request("approval_pending", paid=0), web_request("canceled", total=999999)]
    stats = collection(rows, "2026-11")
    assert stats == {"billed": 500000, "collected": 140000, "pending": 360000, "charges": 5, "paidFull": 1,
                     "collectionPct": 28}


def test_collection_parity_paid_by_installments_and_over_collected():
    stats = collection([web_request("paid", paid=100000), web_request("partial", paid=100000)], "2026-11")
    assert stats["paidFull"] == 2 and stats["pending"] == 0 and stats["collectionPct"] == 100
    assert collection([web_request(total=0)], "2026-11")["paidFull"] == 0


def test_collection_parity_groups_add_up():
    rows = [web_request("paid", 50000, category="Mensualidad"), web_request("pending", 50000, category="Mensualidad"),
            web_request("partial", 50000, 20000, category="Mensualidad"), web_request("paid", 10000),
            web_request("pending", 5000, category=""), web_request("pending", 1000, category=None)]
    stats = collection(rows, "2026-11")
    assert (stats["charges"], stats["paidFull"], stats["billed"], stats["collected"]) == (6, 2, 166000, 80000)


def test_collection_empty_is_zero_without_division():
    assert collection([], "2026-11") == {"billed": 0, "collected": 0, "pending": 0, "charges": 0, "paidFull": 0,
                                         "collectionPct": 0}


def test_collection_month_key_falls_back_to_create_date_and_rejected_never_counts():
    rows = [charge("pending", "10", due=None, created="2026-11-15", cid="a"),
            charge("pending", "20", due="2026-12-01", created="2026-11-15", cid="b"),   # due date wins
            charge("pending", "40", due="garbage", created="2026-11-03", cid="c"),     # unusable due -> created
            charge("rejected", "80", cid="d"), charge("canceled", "160", cid="e")]
    stats = collection(rows, "2026-11")
    assert stats["billed"] == 50 and stats["charges"] == 2


def test_collection_pct_rounds_half_up():
    rows = [charge("partial", "8", "1", cid="a")]  # 12.5 %
    assert collection(rows, "2026-11")["collectionPct"] == 13


# ---------------------------------------------------------------- receivables, top debtors

def test_receivables_snapshot():
    rows = [charge("pending", "100", user="u1", cid="a"), charge("overdue", "50", "20", user="u2", cid="b"),
            charge("overdue", "10", "10", user="u3", cid="c"), charge("paid", "500", user="u4", cid="d"),
            charge("canceled", "900", user="u5", cid="e")]
    assert receivables(rows) == {"outstanding": 130, "overdueAmount": 30, "overdueCharges": 2, "openCharges": 3,
                                 "debtors": 2}


@pytest.mark.parametrize("bad", ["abc", None, {"x": 1}, "", [1]])
def test_top_debtors_survives_a_legacy_created_time(bad):
    rows = [charge("pending", "10", user="u1", cid="a", name="Good", created_time=3),
            charge("pending", "10", user="u1", cid="b", name="Legacy", created_time=1)]
    rows[1]["created_time"] = bad
    assert top_debtors(rows)[0]["name"] == "Good"
    rows.reverse()
    assert top_debtors(rows)[0]["name"] == "Good"
    del rows[0]["created_time"]
    assert top_debtors(rows)[0]["name"] == "Good"


def test_top_debtors_order_ties_name_and_no_email():
    rows = [charge("pending", "100", user="u2", cid="a", name="Old", created_time=1),
            charge("pending", "50", user="u2", cid="b", name="New", created_time=5),
            charge("overdue", "150", user="u1", cid="c", created_time=2),
            charge("pending", "10", user="u3", cid="d")]
    rows[3]["payment_request_to"] = None
    ranked = top_debtors(rows, top=2)
    assert ranked == [{"userId": "u1", "name": "Name u1", "outstanding": Decimal("150"), "hasOverdue": True},
                      {"userId": "u2", "name": "New", "outstanding": Decimal("150"), "hasOverdue": False}]
    assert top_debtors(rows)[2] == {"userId": "u3", "name": "", "outstanding": Decimal("10"), "hasOverdue": False}
    assert "example.com" not in json.dumps(to_plain(top_debtors(rows)))


# ---------------------------------------------------------------- budget (parity: budget-logic.test.js)

ITEMS = [
    {"id": "i_cancha", "category": "Cancha", "name": "Cancha", "unit_cost": Decimal("800000"), "is_active": True},
    {"id": "i_dt", "category": "Entrenador", "name": "Entrenador", "unit_cost": Decimal("1500000"), "is_active": True},
    {"id": "i_arb", "category": "Arbitraje", "name": "Arbitraje", "unit_cost": Decimal("100000"), "is_active": True},
    {"id": "i_old", "category": "Otros", "name": "Viejo", "unit_cost": Decimal("50000"), "is_active": False},
]


def expense(date_, status, total, item=None, qty=None, **kw):
    row = {"id": f"e-{date_}-{status}-{total}", "account_id": ACC, "expense_date": date_, "status": status,
           "total_amount": Decimal(str(total)), **kw}
    if item:
        row["budget_item_id"] = item
    if qty is not None:
        row["budget_quantity"] = qty
    return row


def test_budget_parity_compute_budget_status():
    expenses = [
        expense("2026-11-05", "pagado", 800000, "i_cancha", 1),
        expense("2026-11-10", "aprobado", 450000, "i_arb", 3),
        expense("2026-11-12", "pendiente", 60000),
        expense("2026-11-13", "pagado", 25000, "i_dt"),          # item without quantity this month
        expense("2026-11-14", "rechazado", 999999, "i_cancha"),  # rejected never counts
        expense("2026-10-31", "pagado", 7, "i_cancha"),          # other month
    ]
    quantities = [{"item_id": "i_cancha", "quantity": 1}, {"item_id": "i_arb", "quantity": 4},
                  {"item_id": "i_dt", "quantity": 0}]
    stats = budget(ITEMS, quantities, expenses, "2026-11")
    assert stats == {"budgeted": 1200000, "spentInBudget": 1250000, "outOfBudget": 85000, "outOfBudgetCount": 2,
                     "spentAll": 1335000, "remaining": -50000, "progressPct": 100, "over": True}


def test_budget_parity_empty_selection_puts_everything_out_of_budget():
    stats = budget(ITEMS, [], [expense("2026-11-05", "pagado", 100, "i_cancha")], "2026-11")
    assert stats["budgeted"] == 0 and stats["outOfBudget"] == 100 and stats["outOfBudgetCount"] == 1
    assert stats["remaining"] == 0 and stats["progressPct"] == 0 and stats["over"] is False


def test_budget_zero_with_in_budget_spend_is_progress_100():
    items = [{"id": "free", "name": "Gratis", "category": "x", "unit_cost": Decimal("0")}]
    stats = budget(items, [{"item_id": "free", "quantity": 2}], [expense("2026-11-02", "pagado", 10, "free")],
                   "2026-11")
    assert stats["budgeted"] == 0 and stats["spentInBudget"] == 10 and stats["progressPct"] == 100


def test_budget_progress_rounds_and_none_fields_do_not_crash():
    items = [{"id": "a", "name": "A", "category": "c", "unit_cost": Decimal("300")}]
    stats = budget(items, [{"item_id": "a", "quantity": 1}],
                   [expense("2026-11-02", "pagado", 100, "a"), {"id": "x", "expense_date": "2026-11-03",
                                                                "status": "pendiente", "total_amount": None},
                    {"id": "y", "status": "pagado", "total_amount": Decimal("5")}], "2026-11")
    assert stats["progressPct"] == 33 and stats["spentAll"] == 100 and stats["outOfBudgetCount"] == 1


def test_month_balance_parity():
    assert month_balance({"billed": 1000000, "collected": 600000}, {"budgeted": 700000, "spentAll": 350000}) == {
        "expected": 300000, "actual": 250000}
    assert month_balance({"billed": 100, "collected": 0}, {"budgeted": 500, "spentAll": 80}) == {
        "expected": -400, "actual": -80}


# ---------------------------------------------------------------- cash, expenses pending

def test_cash_active_accounts_sorted_by_name():
    accounts = [{"id": "b2", "name": "zeta", "is_active": True, "balance": 100, "workspace_id": "ws1"},
                {"id": "b1", "name": "Alfa", "balance": Decimal("50.5")},
                {"id": "b3", "name": "Cerrada", "is_active": False, "balance": 999}]
    assert cash(accounts) == {"total": Decimal("150.5"),
                              "rows": [{"id": "b1", "name": "Alfa", "balance": Decimal("50.5")},
                                       {"id": "b2", "name": "zeta", "balance": Decimal("100")}]}
    assert cash([]) == {"total": 0, "rows": []}


def test_expenses_pending_all_time():
    rows = [expense("2025-01-01", "pendiente", 100), expense("2026-11-01", "pendiente", 50),
            expense("2026-11-02", "aprobado", 300, paid_amount=Decimal("120")),
            expense("2026-11-03", "aprobado", 40, paid_amount=Decimal("40")),
            expense("2026-11-04", "aprobado", 70),
            expense("2026-11-05", "pagado", 900), expense("2026-11-06", "rechazado", 900)]
    assert expenses_pending(rows) == {"pendingApprovalCount": 2, "pendingApprovalAmount": 150,
                                      "approvedUnpaidCount": 2, "approvedUnpaidAmount": 250}


# ---------------------------------------------------------------- helpers

def test_filter_by_workspace():
    rows = [{"user_group": "ws1"}, {"user_group": "ws2"}, {}]
    assert filter_by_workspace(rows, None, "user_group") == rows
    assert filter_by_workspace(rows, frozenset({"ws2"}), "user_group") == [{"user_group": "ws2"}]


def test_to_plain_makes_json():
    value = {"a": Decimal("3"), "b": [Decimal("1.5"), None], "c": "x"}
    assert to_plain(value) == {"a": 3, "b": [1.5, None], "c": "x"}
    assert isinstance(to_plain(Decimal("3")), int)
    json.dumps(to_plain(value))
