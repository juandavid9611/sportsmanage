"""Resumen financiero (`GET /finance/summary`): the KPI math (core/finance_summary.py) and the service filters."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from core import finance_summary as fs
from services.bank_account_service import FinanceError
from services.finance_summary_service import FinanceSummaryService

D = Decimal
TODAY = date(2026, 12, 15)


# ── periods ──────────────────────────────────────────────────────────────────

def test_default_period_is_the_current_month():
    assert fs.resolve_period(None, None, TODAY) == (date(2026, 12, 1), date(2026, 12, 31))


@pytest.mark.parametrize("args", [("2026-12-01", None), ("2026-12-10", "2026-12-01"), ("01/12/2026", "2026-12-31"),
                                  ("2020-01-01", "2026-12-31")])
def test_bad_periods(args):
    with pytest.raises(fs.PeriodError):
        fs.resolve_period(*args, TODAY)


@pytest.mark.parametrize("start, end, expected", [
    (date(2026, 3, 1), date(2026, 3, 31), (date(2026, 2, 1), date(2026, 2, 28))),       # month -> month before
    (date(2026, 10, 1), date(2026, 12, 31), (date(2026, 7, 1), date(2026, 9, 30))),     # quarter -> quarter before
    (date(2026, 1, 1), date(2026, 12, 31), (date(2025, 1, 1), date(2025, 12, 31))),     # year -> year before
    (date(2026, 12, 10), date(2026, 12, 16), (date(2026, 12, 3), date(2026, 12, 9))),   # 7 days -> 7 days before
])
def test_previous_period(start, end, expected):
    assert fs.previous_period(start, end) == expected


def test_series_months_end_with_the_month():
    months = fs.series_months(date(2026, 2, 10), 3)
    assert months == [(date(2025, 12, 1), date(2025, 12, 31)), (date(2026, 1, 1), date(2026, 1, 31)),
                      (date(2026, 2, 1), date(2026, 2, 28))]


# ── measures ─────────────────────────────────────────────────────────────────

def charge(cid, price, status, due, paid=None, user="u1", group="ws1"):
    row = {"id": cid, "account_id": "acc1", "user_price": D(price), "payment_status": status, "due_date": due,
           "user_id": user, "user_group": group}
    if paid is not None:
        row["paid_amount"] = D(paid)
    return row


def test_collection_rate_uses_the_charges_of_the_period():
    rows = [charge("a", 100, "paid", "2026-12-05T00:00:00"),            # legacy paid row: paid = total
            charge("b", 100, "partial", "2026-12-20", paid=40),
            charge("c", 100, "pending", "2026-12-28", paid=0),
            charge("d", 500, "canceled", "2026-12-10"),                  # canceled: never billed
            charge("e", 100, "paid", "2026-11-30", paid=100)]           # another month
    month = fs.charges_in(rows, date(2026, 12, 1), date(2026, 12, 31))
    assert [r["id"] for r in month] == ["a", "b", "c"]
    assert fs.billed(month) == 300 and fs.collected(month) == 140
    assert fs.ratio_pct(fs.collected(month), fs.billed(month)) == D("46.7")
    assert fs.ratio_pct(D(10), D(0)) is None


def test_cash_months_and_traffic_light():
    assert fs.cash_months(D(900), [D(300), D(300), D(300)]) == D("3.0")
    assert fs.cash_months(D(500), [D(0), D(600), D(900)]) == D("1.0")
    assert fs.cash_months(D(500), [D(0), D(0), D(0)]) is None           # nothing spent: covers indefinitely
    assert [fs.cash_months_level(v) for v in (None, D(3), D("2.9"), D(1), D("0.9"))] == [
        "success", "success", "warning", "warning", "error"]


def test_change_vs_previous_period():
    assert fs.change(D(150), D(100), "pct") == D("50.0")
    assert fs.change(D(50), D(-100), "pct") == D("150.0")  # from a loss to a profit is an improvement
    assert fs.change(D(10), D(0), "pct") is None           # no base
    assert fs.change(D("46.7"), D("50.0"), "pts") == D("-3.3")
    assert fs.change(None, D(1), "pct") is None


def test_balance_at_a_date():
    bank = {"id": "b1", "opening_balance": D(500), "opening_balance_date": "2026-11-18"}
    movements = [{"amount": D(100), "date": "2026-11-20"}, {"amount": D(300), "date": "2026-12-01"},
                 {"amount": D(999), "date": "2026-11-25", "voided_at": "x"}]
    payments = [{"amount": D(50), "paid_at": "2026-11-30"}]
    assert fs.balance_at(bank, movements, payments, date(2026, 11, 17)) == 0   # before the opening
    assert fs.balance_at(bank, movements, payments, date(2026, 11, 30)) == 550
    assert fs.balance_at(bank, movements, payments, date(2026, 12, 31)) == 850


def test_receivables_and_reconciliation():
    rows = [charge("a", 100, "overdue", "2026-10-01", paid=20, user="u1"),
            charge("b", 50, "pending", "2026-12-01", user="u1"),
            charge("c", 70, "approval_pending", "2026-12-02", user="u2"),
            charge("d", 100, "paid", "2026-12-03", paid=100, user="u3")]
    owed = fs.receivables(rows)
    assert owed["amount"] == 200 and owed["debtors"] == 2 and owed["charges"] == 3
    assert owed["overdue_amount"] == 80 and owed["overdue_charges"] == 1
    paid = [charge("p1", 100, "paid", "2026-12-01", paid=100), charge("p2", 100, "partial", "2026-12-01", paid=60)]
    assert fs.reconciliation(paid, {"p1": D(100), "p2": D(10)}) == {"charges": 1, "amount": D(50)}


# ── the service ──────────────────────────────────────────────────────────────

class Repo:
    def __init__(self, rows):
        self.rows = rows

    def list_all(self, account_id):
        return [r for r in self.rows if r["account_id"] == account_id]

    def list_filtered(self, account_id):
        return self.list_all(account_id)

    def list_by_account(self, account_id):
        return self.list_all(account_id)

    def list_by_bank_account(self, bank_id, account_id):
        return [r for r in self.list_all(account_id) if r["bank_account_id"] == bank_id]


class Workspaces:
    def get(self, workspace_id, account_id):
        return {"id": workspace_id} if account_id == "acc1" and workspace_id in ("ws1", "ws2") else None


def build(charges=(), expenses=(), banks=(), movements=(), payments=()):
    return FinanceSummaryService(Repo(list(charges)), Repo(list(expenses)), Repo(list(banks)), Repo(list(movements)),
                                 Repo(list(payments)), Workspaces(),
                                 clock=lambda: datetime(2026, 12, 15, 17, tzinfo=timezone.utc))


def club():
    banks = [{"id": "b1", "account_id": "acc1", "name": "Davivienda", "opening_balance": D(500),
              "opening_balance_date": "2026-09-01", "currency": "COP"},
             {"id": "b2", "account_id": "acc1", "name": "Caja", "opening_balance": D(100),
              "opening_balance_date": "2026-09-01"},
             {"id": "bx", "account_id": "acc2", "name": "Otro club", "opening_balance": D(10 ** 6),
              "opening_balance_date": "2026-01-01"}]
    charges = [charge("c1", 300, "paid", "2026-12-05", paid=300, group="ws1"),
               charge("c2", 200, "partial", "2026-12-07", paid=100, user="u2", group="ws2"),
               charge("c3", 100, "overdue", "2026-11-05", paid=0, user="u3", group="ws1"),
               charge("c4", 400, "paid", "2026-11-10", paid=400, group="ws1"),
               {**charge("cx", 9999, "paid", "2026-12-05", paid=9999), "account_id": "acc2"}]
    movements = [  # c1 credited to b1; c2 not credited; an income in b2; a voided income
        {"id": "adj_pr_c1_s", "account_id": "acc1", "bank_account_id": "b1", "source": "payment_request",
         "payment_request_id": "c1", "amount": D(300), "date": "2026-12-06"},
        {"id": "inc_1", "account_id": "acc1", "bank_account_id": "b2", "source": "income", "amount": D(50),
         "date": "2026-12-08", "category_workspace_id": "ws2"},
        {"id": "inc_2", "account_id": "acc1", "bank_account_id": "b2", "source": "income", "amount": D(70),
         "date": "2026-12-09", "voided_at": "2026-12-10"},
        {"id": "inc_x", "account_id": "acc2", "bank_account_id": "bx", "source": "income", "amount": D(5),
         "date": "2026-12-09"}]
    expenses = [{"id": "e1", "account_id": "acc1", "workspace_id": "ws1", "status": "pagado",
                 "total_amount": D(150), "expense_date": "2026-12-02"},
                {"id": "e2", "account_id": "acc1", "workspace_id": "ws2", "status": "pendiente",
                 "total_amount": D(80), "expense_date": "2026-12-03"},
                {"id": "e0", "account_id": "acc1", "workspace_id": "ws1", "status": "pagado",
                 "total_amount": D(90), "expense_date": "2026-10-03"}]
    payments = [{"id": "p1", "account_id": "acc1", "bank_account_id": "b1", "expense_id": "e1", "amount": D(150),
                 "paid_at": "2026-12-03"},
                {"id": "p0", "account_id": "acc1", "bank_account_id": "b1", "expense_id": "e0", "amount": D(90),
                 "paid_at": "2026-10-04"}]
    return build(charges, expenses, banks, movements, payments)


def test_summary_of_the_month():
    out = club().get("acc1")
    assert out["period"] == {"from": "2026-12-01", "to": "2026-12-31", "previous_from": "2026-11-01",
                             "previous_to": "2026-11-30"}
    k = out["kpis"]
    assert out["income"] == {"payment_income": 400, "other_income": 50, "total_income": 450, "expenses_paid": 150,
                             "net_balance": 300}
    assert k["total_income"]["value"] == 450 and k["total_income"]["previous"] == 400
    assert k["total_income"]["change"] == 12.5 and k["total_income"]["change_unit"] == "pct"
    assert k["expenses_paid"]["up_is_good"] is False and k["expenses_paid"]["previous"] == 0
    # cash today: b1 500 + 300 - 150 - 90 = 560; b2 100 + 50 = 150 (the voided income does not count)
    assert k["cash_balance"]["value"] == 710
    assert [a["balance"] for a in out["accounts"]] == [150, 560]  # sorted by name: Caja, Davivienda
    assert k["collection_rate"]["value"] == 80.0 and k["collection_rate"]["billed"] == 500
    assert k["collection_rate"]["previous"] == 80.0 and k["collection_rate"]["change"] == 0.0
    assert k["receivables"]["value"] == 200 and k["receivables"]["debtors"] == 2
    assert k["receivables"]["change"] is None  # a snapshot: nothing to compare with
    # last 3 full months of expense payments (Sep 0, Oct 90, Nov 0) -> average 30 -> 710 / 30
    assert k["cash_months"]["value"] == 23.7 and k["cash_months"]["level"] == "success"
    assert k["operating_margin"]["value"] == 66.7
    assert len(k["total_income"]["series"]) == 12 and k["total_income"]["series"][-2:] == [400, 450]
    assert out["months"][-1] == "2026-12"
    # c2 collected 100 but no account got it
    assert out["reconciliation"] == {"charges": 1, "amount": 100}
    assert out["expenses_by_status"]["pagado"] == {"count": 1, "amount": 150}
    assert out["expenses_by_status"]["pendiente"] == {"count": 1, "amount": 80}


def test_summary_by_category_and_by_account():
    by_cat = club().get("acc1", workspace_id="ws2")
    assert by_cat["income"] == {"payment_income": 100, "other_income": 50, "total_income": 150, "expenses_paid": 0,
                                "net_balance": 150}
    assert by_cat["kpis"]["cash_balance"]["value"] == 710  # the cash is the club's
    by_bank = club().get("acc1", bank_account_id="b1")
    assert by_bank["income"]["payment_income"] == 300  # what was credited to Davivienda in the month
    assert by_bank["income"]["other_income"] == 0 and by_bank["income"]["expenses_paid"] == 150
    assert by_bank["kpis"]["cash_balance"]["value"] == 560
    assert by_bank["scope"]["payment_income_basis"] == "credited" and by_bank["reconciliation"] is None


def test_summary_validations():
    svc = club()
    for kwargs in ({"workspace_id": "ws-foreign"}, {"bank_account_id": "bx"}, {"date_from": "2026-12-01"}):
        with pytest.raises(FinanceError) as err:
            svc.get("acc1", **kwargs)
        assert err.value.status_code == 422


def test_an_empty_club():
    out = build().get("acc1", date_from="2026-12-10", date_to="2026-12-16")
    assert out["income"]["total_income"] == 0 and out["kpis"]["collection_rate"]["value"] is None
    assert out["kpis"]["cash_months"]["value"] is None and out["kpis"]["operating_margin"]["value"] is None
    assert out["period"]["previous_from"] == "2026-12-03" and out["accounts"] == []


# ── HTTP ─────────────────────────────────────────────────────────────────────

def test_http_permissions(finance_db):
    import os
    from unittest import mock

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from tests.finance.test_expenses_support import FakeMembership

    os.environ.setdefault("USER_POOL_ID", "test-pool")
    os.environ.setdefault("USER_POOL_API_CLIENT_ID", "test-client")
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
    import di
    from api.finance_summary import router

    def client(role, is_club=True):
        app = FastAPI()
        app.include_router(router)

        class ClubSvc:
            def get(self, account_id):
                return {"id": account_id, "settings": {"account_type": "club" if is_club else "tournament"}}

        app.dependency_overrides[auth.get_account_id] = lambda: "acc1"
        app.dependency_overrides[di.get_membership_service] = lambda: FakeMembership({("u1", "ws1"): role})
        app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1"}
        app.dependency_overrides[di.get_account_service] = lambda: ClubSvc()
        app.dependency_overrides[di.get_finance_summary_service] = club
        return TestClient(app)

    ok = client("admin").get("/finance/summary", params={"date_from": "2026-12-01", "date_to": "2026-12-31"})
    assert ok.status_code == 200 and ok.json()["income"]["total_income"] == 450
    assert client("admin").get("/finance/summary", params={"date_from": "x", "date_to": "y"}).status_code == 422
    assert client("user").get("/finance/summary").status_code == 403
    assert client("admin", is_club=False).get("/finance/summary").status_code == 403


# ── phase 2: charts ──────────────────────────────────────────────────────────

def test_receivables_aging_buckets():
    today = date(2026, 12, 15)
    rows = [charge("a", 100, "pending", "2026-12-20"),                 # not due yet
            charge("b", 100, "pending", None, user="u2"),              # no due date: current
            charge("c", 100, "overdue", "2026-12-14", paid=40),        # 1 day late -> 60 owed
            charge("d", 100, "overdue", "2026-11-15"),                 # 30 days
            charge("e", 100, "overdue", "2026-11-14"),                 # 31 days
            charge("f", 100, "overdue", "2026-09-16"),                 # 90 days
            charge("g", 100, "overdue", "2026-09-15"),                 # 91 days
            charge("h", 100, "paid", "2026-01-01", paid=100)]          # nothing owed
    aging = {b["key"]: b for b in fs.receivables_aging(rows, today)}
    assert list(aging) == ["current", "d1_30", "d31_60", "d61_90", "d90_plus"]
    assert (aging["current"]["amount"], aging["current"]["charges"]) == (200, 2)
    assert (aging["d1_30"]["amount"], aging["d1_30"]["charges"]) == (160, 2)
    assert aging["d31_60"]["amount"] == 100 and aging["d61_90"]["amount"] == 100 and aging["d90_plus"]["amount"] == 100
    assert aging["d31_60"]["due_from"] == "2026-10-16" and aging["d31_60"]["due_to"] == "2026-11-14"
    assert aging["d90_plus"]["due_from"] is None and aging["d90_plus"]["due_to"] == "2026-09-15"


def test_income_composition_and_concentration():
    rows = [{**charge("a", 700, "paid", "2026-12-01", paid=700), "category": "monthly"},
            {**charge("b", 100, "paid", "2026-12-02", paid=100), "category": "order"},
            {**charge("c", 100, "partial", "2026-12-03", paid=50), "category": " monthly "}]
    credited = [{"source": "income", "category": "Patrocinio", "amount": D(150), "date": "2026-12-05"},
                {"source": "income", "category": "Rifa", "amount": D(99), "date": "2026-12-05", "voided_at": "x"}]
    out = fs.income_composition(rows, credited, date(2026, 12, 1), date(2026, 12, 31), by_account=False)
    assert out["total"] == 1000
    assert [(i["source"], i["key"], i["amount"], i["share"]) for i in out["items"]] == [
        ("charge", "monthly", 750, D("75.0")), ("income", "Patrocinio", 150, D("15.0")),
        ("charge", "order", 100, D("10.0"))]
    assert out["concentration"] == {"source": "charge", "key": "monthly", "share": D("75.0")}
    even = fs.income_composition(rows[1:], credited, date(2026, 12, 1), date(2026, 12, 31), by_account=False)
    assert even["concentration"] is None  # 50 / 33 / 17


def test_expense_composition_and_sporting_share():
    expenses = [{"id": "e1", "category": "Entrenador"}, {"id": "e2", "category": "Cancha"}]
    payments = [{"expense_id": "e1", "amount": D(300), "paid_at": "2026-12-02"},
                {"expense_id": "e2", "amount": D(100), "paid_at": "2026-12-03"},
                {"expense_id": "e2", "amount": D(999), "paid_at": "2026-11-03"}]  # another month
    out = fs.expense_composition(expenses, payments, date(2026, 12, 1), date(2026, 12, 31), D(1000))
    assert [(i["key"], i["amount"], i["share"]) for i in out["items"]] == [("Entrenador", 300, D("75.0")),
                                                                           ("Cancha", 100, D("25.0"))]
    assert out["sporting_amount"] == 300 and out["sporting_share_of_income"] == D("30.0")
    assert fs.expense_composition(expenses, payments, date(2026, 12, 1), date(2026, 12, 31), D(0))[
        "sporting_share_of_income"] is None


def test_expense_funnel():
    expenses = [{"status": s, "total_amount": D(a), "expense_date": "2026-12-05"}
                for s, a in (("pendiente", 10), ("aprobado", 20), ("pagado", 30), ("rechazado", 40))]
    expenses.append({"status": "pagado", "total_amount": D(999), "expense_date": "2026-10-01"})
    funnel = {s["key"]: (s["count"], s["amount"])
              for s in fs.expense_funnel(expenses, date(2026, 12, 1), date(2026, 12, 31))}
    assert funnel == {"registered": (4, 100), "approved": (2, 50), "paid": (1, 30), "rejected": (1, 40)}


def test_summary_carries_the_charts():
    charts = club().get("acc1")["charts"]
    monthly = charts["monthly"]
    assert len(monthly) == 12 and monthly[-1]["month"] == "2026-12"
    assert monthly[-2]["income"] == 400 and monthly[-1]["income"] == 450 and monthly[-1]["expenses"] == 150
    assert monthly[-1]["cumulative_net"] == sum(m["net"] for m in monthly) == 400 - 90 + 300
    assert monthly[-1]["cash"] == 710
    assert charts["income_composition"]["total"] == 450
    assert charts["expense_composition"]["items"] == [{"key": "Otros", "amount": 150, "share": 100.0}]
    assert [b["key"] for b in charts["aging"]] == ["current", "d1_30", "d31_60", "d61_90", "d90_plus"]
    assert charts["expense_funnel"][0] == {"key": "registered", "count": 2, "amount": 230}
