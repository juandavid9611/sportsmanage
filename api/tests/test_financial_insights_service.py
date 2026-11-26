"""FinancialInsightsService: scope from memberships, which reads each scope makes, and the response envelope. Fakes only."""
import json
import logging
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core.insights import ScopeError
from services.financial_insights_service import FinancialInsightsService

ACC = "acc1"
CLOCK = lambda: datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)  # noqa: E731 - 2026-11-30 22:00 in Bogota
ACCOUNT_CARDS = ["collection", "receivables", "top_debtors", "budget", "month_balance", "cash", "expenses_pending"]


def membership(role="user", ws="ws1", status="active"):
    return {"role": role, "workspace_id": ws, "status": status, "account_id": ACC}


def charge(cid, user, status="pending", price="100", paid=None, group="ws1", due="2026-11-30", name=None):
    row = {"id": cid, "account_id": ACC, "user_id": user, "user_group": group, "payment_status": status,
           "user_price": Decimal(price), "due_date": due, "create_date": "2026-11-01", "created_time": 1,
           "payment_request_to": {"id": user, "name": name or f"Person {user}", "email": f"{user}@mail.test"}}
    if paid is not None:
        row["paid_amount"] = Decimal(paid)
    return row


CHARGES = [
    charge("c1", "me", "pending", "100", due="2026-12-10"),
    charge("c2", "me", "overdue", "50", "20", due="2026-10-01"),
    charge("c3", "other", "overdue", "70", group="ws2", name="Other Person"),
    charge("c4", "other2", "paid", "30"),
    {**charge("c5", "me", "pending", "999"), "account_id": "acc_foreign"},
]
EXPENSES = [
    {"id": "e1", "account_id": ACC, "workspace_id": "ws1", "expense_date": "2026-11-03", "status": "pagado",
     "total_amount": Decimal("40"), "budget_item_id": "i1"},
    {"id": "e2", "account_id": ACC, "workspace_id": "ws2", "expense_date": "2026-11-04", "status": "pendiente",
     "total_amount": Decimal("15")},
]
ITEMS = [{"id": "i1", "name": "Cancha", "category": "Cancha", "unit_cost": Decimal("60")}]
QUANTITIES = [{"item_id": "i1", "quantity": Decimal("1")}]
BANKS = [{"id": "b1", "name": "Caja", "is_active": True, "balance": 500}]


class Forbidden:
    """A dependency the scope must not touch."""
    def __init__(self, label):
        self.label = label

    def __getattr__(self, name):
        raise AssertionError(f"{self.label}.{name} must not be called")


class Recorder:
    def __init__(self, **methods):
        self.calls = []
        for name, result in methods.items():
            setattr(self, name, self._recording(name, result))

    def _recording(self, name, result):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return result(*args, **kwargs) if callable(result) else result
        return call


def build(mems, *, account=None, scope="account", charges=CHARGES, no_account=False):
    memberships = Recorder(get_user_account_memberships=list(mems))
    accounts = Recorder(get=lambda account_id: None if no_account else ({} if account is None else account))
    payments = Recorder(list_by_user=lambda account_id, user_id: [dict(c) for c in charges],  # leaky on purpose
                        list_all=lambda account_id: [dict(c) for c in charges])
    if scope == "self":
        payments.list_all = _raise("payments.list_all")
        deps = dict(expense_repo=Forbidden("expenses"), budget_item_repo=Forbidden("items"),
                    budget_quantity_repo=Forbidden("quantities"), bank_account_svc=Forbidden("banks"))
    elif scope == "narrow":
        deps = dict(expense_repo=Recorder(list_filtered=lambda a, w=None, **k: list(EXPENSES)),
                    budget_item_repo=Forbidden("items"), budget_quantity_repo=Forbidden("quantities"),
                    bank_account_svc=Forbidden("banks"))
    else:
        deps = dict(expense_repo=Recorder(list_filtered=lambda a, w=None, **k: list(EXPENSES)),
                    budget_item_repo=Recorder(list_by_account=list(ITEMS)),
                    budget_quantity_repo=Recorder(list_for_month=list(QUANTITIES)),
                    bank_account_svc=Recorder(list_accounts=list(BANKS)))
    svc = FinancialInsightsService(memberships, accounts, payments, clock=CLOCK, **deps)
    return svc, memberships, payments, deps


def _raise(label):
    def call(*a, **k):
        raise AssertionError(f"{label} must not be called")
    return call


def card(res, card_id):
    return next(c for c in res["cards"] if c["id"] == card_id)


# ---------------------------------------------------------------- self

def test_a_player_gets_only_their_own_numbers_from_list_by_user():
    svc, mems, payments, _ = build([membership("user")], scope="self")
    res = svc.get(user_id="me", account_id=ACC)
    assert [c["id"] for c in res["cards"]] == ["my_payments"]
    assert card(res, "my_payments")["stats"] == {"outstanding": 130, "openCharges": 2, "overdueCharges": 1,
                                                  "overdueAmount": 30, "nextDueDate": "2026-12-10",
                                                  "nextDueAmount": 100}
    assert payments.calls == [("list_by_user", (ACC, "me"), {})]
    assert mems.calls == [("get_user_account_memberships", ("me", ACC), {})]
    assert res["scope"] == {"kind": "self", "workspaceIds": ["ws1"], "clubWideOmitted": False}
    dumped = json.dumps(res)
    for leak in ("other", "Other", "Person", "mail.test", "c3", "c4", "c5", "999"):
        assert leak not in dumped, leak


def test_a_coach_is_self_too():
    svc, _, _, _ = build([membership("coach"), membership("coach", "ws2")], scope="self")
    res = svc.get(user_id="me", account_id=ACC)
    assert res["scope"]["kind"] == "self" and [c["id"] for c in res["cards"]] == ["my_payments"]
    assert res["scope"]["workspaceIds"] == ["ws1", "ws2"]


def test_a_player_narrowing_to_an_own_workspace_keeps_that_workspace_charges():
    svc, _, _, _ = build([membership("user"), membership("user", "ws3")], scope="self",
                         charges=[charge("a", "me", group="ws1"), charge("b", "me", price="7", group="ws3")])
    res = svc.get(user_id="me", account_id=ACC, workspace_id="ws3")
    assert card(res, "my_payments")["stats"]["outstanding"] == 7


def test_a_player_asking_for_a_foreign_workspace_is_refused():
    svc, _, payments, _ = build([membership("user")], scope="self")
    with pytest.raises(ScopeError):
        svc.get(user_id="me", account_id=ACC, workspace_id="ws2")
    assert payments.calls == []


@pytest.mark.parametrize("mems", [[], [membership("admin", status="disabled")]])
def test_no_active_membership_is_refused(mems):
    svc, _, payments, _ = build(mems, scope="self")
    with pytest.raises(ScopeError):
        svc.get(user_id="me", account_id=ACC)
    assert payments.calls == []


# ---------------------------------------------------------------- account

def test_a_finance_admin_gets_the_seven_account_cards():
    svc, _, payments, deps = build([membership("admin", "ws2")])
    res = svc.get(user_id="me", account_id=ACC)
    assert [c["id"] for c in res["cards"]] == ACCOUNT_CARDS
    assert res["scope"] == {"kind": "account", "workspaceIds": None, "clubWideOmitted": False}
    assert [c[0] for c in payments.calls] == ["list_all"]
    assert card(res, "collection")["stats"] == {"billed": 100, "collected": 30, "pending": 70, "charges": 2,
                                                "paidFull": 1, "collectionPct": 30}
    assert card(res, "receivables")["stats"] == {"outstanding": 200, "overdueAmount": 100, "overdueCharges": 2,
                                                 "openCharges": 3, "debtors": 2}
    assert card(res, "top_debtors")["rows"] == [
        {"userId": "me", "name": "Person me", "outstanding": 130, "hasOverdue": True},
        {"userId": "other", "name": "Other Person", "outstanding": 70, "hasOverdue": True}]
    assert card(res, "budget")["stats"] == {"budgeted": 60, "spentInBudget": 40, "outOfBudget": 15,
                                            "outOfBudgetCount": 1, "spentAll": 55, "remaining": 20,
                                            "progressPct": 67, "over": False}
    assert card(res, "month_balance")["stats"] == {"expected": 40, "actual": -25}
    assert card(res, "cash")["stats"] == {"total": 500} and card(res, "cash")["rows"] == [
        {"id": "b1", "name": "Caja", "balance": 500}]
    assert card(res, "expenses_pending")["stats"] == {"pendingApprovalCount": 1, "pendingApprovalAmount": 15,
                                                      "approvedUnpaidCount": 0, "approvedUnpaidAmount": 0}
    assert deps["budget_quantity_repo"].calls == [("list_for_month", (ACC, None, "2026-11"), {})]
    assert deps["bank_account_svc"].calls == [("list_accounts", (None, ACC), {"active_only": True})]
    assert "mail.test" not in json.dumps(res)


def test_a_narrowed_admin_gets_four_cards_and_no_club_wide_reads():
    svc, _, _, deps = build([membership("admin")], scope="narrow")
    res = svc.get(user_id="me", account_id=ACC, workspace_id="ws2")
    assert [c["id"] for c in res["cards"]] == ["collection", "receivables", "top_debtors", "expenses_pending"]
    assert res["scope"] == {"kind": "account", "workspaceIds": ["ws2"], "clubWideOmitted": True}
    assert card(res, "receivables")["stats"]["outstanding"] == 70
    assert [r["userId"] for r in card(res, "top_debtors")["rows"]] == ["other"]
    assert card(res, "expenses_pending")["stats"]["pendingApprovalCount"] == 1
    assert deps["expense_repo"].calls[0][1][:2] == (ACC, "ws2")


def test_expense_rows_of_another_workspace_or_account_are_dropped_when_narrowed():
    svc, _, _, deps = build([membership("admin")], scope="narrow")
    deps["expense_repo"].list_filtered = lambda *a, **k: EXPENSES + [
        {**EXPENSES[1], "id": "e3", "account_id": "acc_foreign", "workspace_id": "ws1"}]
    res = svc.get(user_id="me", account_id=ACC, workspace_id="ws1")
    assert card(res, "expenses_pending")["stats"]["pendingApprovalCount"] == 0


# ---------------------------------------------------------------- envelope

def test_envelope_period_default_is_the_current_month_in_bogota_and_json_serializable():
    svc, _, _, _ = build([membership("admin")])
    res = svc.get(user_id="me", account_id=ACC)
    assert res["pillar"] == "financial" and res["period"] == "2026-11" and res["currency"] == "COP"
    assert res["generatedAt"] == CLOCK().isoformat()
    json.dumps(res)  # no Decimal anywhere
    assert set(res) == {"pillar", "scope", "period", "currency", "generatedAt", "cards"}


def test_explicit_period_and_account_currency():
    svc, _, _, deps = build([membership("admin")], account={"settings": {"currency": "USD"}})
    res = svc.get(user_id="me", account_id=ACC, period="2026-10")
    assert res["period"] == "2026-10" and res["currency"] == "USD"
    assert deps["budget_quantity_repo"].calls[0][1] == (ACC, None, "2026-10")
    assert card(res, "collection")["stats"]["charges"] == 1  # only c2 is due in October


@pytest.mark.parametrize("period", ["2026-13", "2026-1", "garbage", "2026-11-01"])
def test_invalid_period_is_a_value_error(period):
    svc, mems, _, _ = build([membership("admin")])
    with pytest.raises(ValueError):
        svc.get(user_id="me", account_id=ACC, period=period)


def test_the_timing_line_carries_no_names_or_ids(caplog):
    svc, _, _, _ = build([membership("admin")])
    with caplog.at_level(logging.INFO, logger="services.financial_insights_service"):
        svc.get(user_id="me", account_id=ACC)
    lines = [r.getMessage() for r in caplog.records if "financial insights" in r.getMessage()]
    assert len(lines) == 1 and lines[0].startswith("financial insights scope=account rows=4 ms=")
    for leak in ("me", "Person", "acc1", "mail"):
        assert leak not in lines[0].replace("ms=", "")


# ---------------------------------------------------------------- product (club only, whatever the router guard says)

@pytest.mark.parametrize("account,no_account", [
    ({"product": "tournament"}, False), ({"settings": {"account_type": "tournament"}}, False),
    ({"product": "galaxy"}, False), (None, True),
])
def test_a_non_club_or_missing_account_is_refused_before_any_money_read(account, no_account):
    svc, mems, payments, _ = build([membership("admin")], account=account, no_account=no_account, scope="self")
    with pytest.raises(ScopeError):
        svc.get(user_id="me", account_id=ACC)
    assert payments.calls == [] and mems.calls == []


def test_the_account_is_read_once_for_product_and_currency():
    svc, _, _, _ = build([membership("admin")], account={"product": "club", "settings": {"currency": "EUR"}})
    accounts = svc._accounts
    res = svc.get(user_id="me", account_id=ACC)
    assert res["currency"] == "EUR" and accounts.calls == [("get", (ACC,), {})]
