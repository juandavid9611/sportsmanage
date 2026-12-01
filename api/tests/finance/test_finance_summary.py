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


def club(extra_banks=(), extra_movements=(), extra_expenses=(), extra_payments=()):
    banks = [{"id": "b1", "account_id": "acc1", "name": "Davivienda", "opening_balance": D(500),
              "opening_balance_date": "2026-09-01", "currency": "COP", "is_active": True},
             {"id": "b2", "account_id": "acc1", "name": "Caja", "opening_balance": D(100),
              "opening_balance_date": "2026-09-01"},  # legacy row without is_active: active
             {"id": "bx", "account_id": "acc2", "name": "Otro club", "opening_balance": D(10 ** 6),
              "opening_balance_date": "2026-01-01"}, *extra_banks]
    charges = [{**charge("c1", 300, "paid", "2026-12-05", paid=300, group="ws1"), "concept": "Mensualidad diciembre",
                "payment_request_to": {"name": "Ana Pérez", "email": "ana@example.test"}, "category": "monthly"},
               charge("c2", 200, "partial", "2026-12-07", paid=100, user="u2", group="ws2"),
               charge("c3", 100, "overdue", "2026-11-05", paid=0, user="u3", group="ws1"),
               charge("c4", 400, "paid", "2026-11-10", paid=400, group="ws1"),
               {**charge("cx", 9999, "paid", "2026-12-05", paid=9999), "account_id": "acc2"}]
    movements = [  # c1 credited to b1 in Dec, c4 in Nov; c2 never credited; an income in b2; a voided income
        {"id": "adj_pr_c1_s", "account_id": "acc1", "bank_account_id": "b1", "source": "payment_request",
         "payment_request_id": "c1", "amount": D(300), "date": "2026-12-06"},
        {"id": "adj_pr_c4_s", "account_id": "acc1", "bank_account_id": "b1", "source": "payment_request",
         "payment_request_id": "c4", "amount": D(400), "date": "2026-11-12"},
        {"id": "inc_1", "account_id": "acc1", "bank_account_id": "b2", "source": "income", "amount": D(50),
         "date": "2026-12-08", "category_workspace_id": "ws2"},
        {"id": "inc_2", "account_id": "acc1", "bank_account_id": "b2", "source": "income", "amount": D(70),
         "date": "2026-12-09", "voided_at": "2026-12-10"},
        {"id": "inc_x", "account_id": "acc2", "bank_account_id": "bx", "source": "income", "amount": D(5),
         "date": "2026-12-09"}, *extra_movements]
    expenses = [{"id": "e1", "account_id": "acc1", "workspace_id": "ws1", "status": "pagado",
                 "total_amount": D(150), "expense_date": "2026-12-02", "bank_account_id": "b1"},
                {"id": "e2", "account_id": "acc1", "workspace_id": "ws2", "status": "pendiente",
                 "total_amount": D(80), "expense_date": "2026-12-03"},
                {"id": "e0", "account_id": "acc1", "workspace_id": "ws1", "status": "pagado",
                 "total_amount": D(90), "expense_date": "2026-10-03", "bank_account_id": "b1"}, *extra_expenses]
    payments = [{"id": "p1", "account_id": "acc1", "bank_account_id": "b1", "expense_id": "e1", "amount": D(150),
                 "paid_at": "2026-12-03"},
                {"id": "p0", "account_id": "acc1", "bank_account_id": "b1", "expense_id": "e0", "amount": D(90),
                 "paid_at": "2026-10-04"}, *extra_payments]
    return build(charges, expenses, banks, movements, payments)


def test_summary_of_the_month():
    out = club().get("acc1")
    assert out["period"] == {"from": "2026-12-01", "to": "2026-12-31", "previous_from": "2026-11-01",
                             "previous_to": "2026-11-30"}
    k = out["kpis"]
    # the charge money counts when it reached an account: c1 (Dec), not c2 (never credited) nor c4 (Nov)
    assert out["income"] == {"payment_income": 300, "other_income": 50, "total_income": 350, "expenses_paid": 150,
                             "net_balance": 200}
    assert k["total_income"]["value"] == 350 and k["total_income"]["previous"] == 400
    assert k["total_income"]["change"] == -12.5 and k["total_income"]["change_unit"] == "pct"
    assert k["expenses_paid"]["up_is_good"] is False and k["expenses_paid"]["previous"] == 0
    # cash today: b1 500 + 300 + 400 - 150 - 90 = 960; b2 100 + 50 = 150 (the voided income does not count)
    assert k["cash_balance"]["value"] == 1110
    assert [(a["name"], a["balance"]) for a in out["accounts"]] == [("Caja", 150), ("Davivienda", 960)]
    # billed by due date: Dec c1 300 (paid 300) + c2 200 (paid 100)
    assert k["collection_rate"]["value"] == 80.0 and k["collection_rate"]["billed"] == 500
    assert k["collection_rate"]["previous"] == 80.0 and k["collection_rate"]["change"] == 0.0
    assert k["receivables"]["value"] == 200 and k["receivables"]["debtors"] == 2
    assert k["receivables"]["change"] is None  # a snapshot: nothing to compare with
    # last 3 full months of expense payments (Sep 0, Oct 90, Nov 0) -> average 30 -> 1110 / 30
    assert k["cash_months"]["value"] == 37.0 and k["cash_months"]["level"] == "success"
    assert k["operating_margin"]["value"] == 57.1
    assert len(k["total_income"]["series"]) == 12 and k["total_income"]["series"][-2:] == [400, 350]
    assert out["months"][-1] == "2026-12"
    # c2 collected 100 but no account got it
    assert out["reconciliation"] == {"charges": 1, "amount": 100}
    assert out["expenses_by_status"]["pagado"] == {"count": 1, "amount": 150}
    assert out["expenses_by_status"]["pendiente"] == {"count": 1, "amount": 80}


def test_a_charge_paid_in_another_month_than_its_due_date():
    """Due 10 Nov, credited 5 Dec -> December income, not November; the net equals the cash change."""
    late = {"id": "adj_pr_c3_s", "account_id": "acc1", "bank_account_id": "b2", "source": "payment_request",
            "payment_request_id": "c3", "amount": D(100), "date": "2026-12-05"}
    nov = club(extra_movements=[late]).get("acc1", date_from="2026-11-01", date_to="2026-11-30")
    dec = club(extra_movements=[late]).get("acc1")
    assert nov["income"]["payment_income"] == 400 and dec["income"]["payment_income"] == 400  # c1 300 + c3 100
    # December: net 400 + 50 - 150 = 300 = the change of the cash from 30 Nov (810) to today (1110 + 100)
    assert dec["income"]["net_balance"] == 300
    assert dec["kpis"]["cash_balance"]["value"] - nov["kpis"]["cash_balance"]["value"] == 300


def test_the_cash_matches_the_bank_screen():
    """Inactive accounts and rows dated tomorrow are in the bank screen's balance, so they are in the cash."""
    from services.bank_account_service import BankAccountService

    inactive = {"id": "b3", "account_id": "acc1", "name": "Vieja", "opening_balance": D(1000),
                "opening_balance_date": "2026-01-01", "is_active": False}
    tomorrow = {"id": "p2", "account_id": "acc1", "bank_account_id": "b1", "expense_id": "e1", "amount": D(10),
                "paid_at": "2026-12-16"}
    svc = club(extra_banks=[inactive], extra_payments=[tomorrow])
    out = svc.get("acc1")
    banks = BankAccountService(svc.banks, svc.adjustments, svc.expense_payments, None, None)
    screen = sum(banks.balance_of(b, "acc1") for b in svc.banks.list_by_account("acc1"))
    assert out["kpis"]["cash_balance"]["value"] == screen == 960 - 10 + 150 + 1000
    assert ("Vieja", False, 1000) in [(a["name"], a["is_active"], a["balance"]) for a in out["accounts"]]
    # a closed month is still read at its end (the payment dated tomorrow is not in November)
    nov = svc.get("acc1", date_from="2026-11-01", date_to="2026-11-30")
    assert nov["kpis"]["cash_balance"]["value"] == 500 + 400 - 90 + 100 + 1000


def test_summary_by_category_and_by_account():
    by_cat = club().get("acc1", workspace_id="ws2")
    assert by_cat["income"] == {"payment_income": 0, "other_income": 50, "total_income": 50, "expenses_paid": 0,
                                "net_balance": 50}
    assert by_cat["kpis"]["cash_balance"]["value"] == 1110  # the cash is the club's
    by_bank = club().get("acc1", bank_account_id="b1")
    assert by_bank["income"]["payment_income"] == 300  # what was credited to Davivienda in the month
    assert by_bank["income"]["other_income"] == 0 and by_bank["income"]["expenses_paid"] == 150
    assert by_bank["kpis"]["cash_balance"]["value"] == 960
    assert by_bank["scope"]["payment_income_basis"] == "credited" and by_bank["reconciliation"] is None


def test_the_account_filter_narrows_the_funnel_and_the_status_counts():
    other = {"id": "e3", "account_id": "acc1", "workspace_id": "ws1", "status": "aprobado",
             "total_amount": D(70), "expense_date": "2026-12-04", "bank_account_id": "b2"}
    all_banks = club(extra_expenses=[other]).get("acc1")
    by_bank = club(extra_expenses=[other]).get("acc1", bank_account_id="b1")
    assert all_banks["expenses_by_status"]["aprobado"]["count"] == 1
    assert by_bank["expenses_by_status"]["aprobado"]["count"] == 0
    assert [s["count"] for s in by_bank["charts"]["expense_funnel"]] == [1, 1, 1, 0]  # only e1 is on b1


def test_the_reconciliation_ignores_voided_credits():
    voided = {"id": "adj_pr_c2_s", "account_id": "acc1", "bank_account_id": "b1", "source": "payment_request",
              "payment_request_id": "c2", "amount": D(100), "date": "2026-12-08", "voided_at": "2026-12-09"}
    assert club(extra_movements=[voided]).get("acc1")["reconciliation"] == {"charges": 1, "amount": 100}


def test_summary_validations():
    svc = club()
    for kwargs, status in (({"workspace_id": "ws-foreign"}, 404), ({"bank_account_id": "bx"}, 404),
                           ({"date_from": "2026-12-01"}, 422)):
        with pytest.raises(FinanceError) as err:
            svc.get("acc1", **kwargs)
        assert err.value.status_code == status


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
    assert ok.status_code == 200 and ok.json()["income"]["total_income"] == 350
    assert client("admin").get("/finance/summary", params={"date_from": "x", "date_to": "y"}).status_code == 422
    assert client("user").get("/finance/summary").status_code == 403
    assert client("admin", is_club=False).get("/finance/summary").status_code == 403
    moves = client("admin").get("/finance/movements", params={"kind": "charge,income"})
    assert moves.status_code == 200 and moves.json()["totals"]["in"] == 350
    assert client("admin").get("/finance/movements", params={"kind": "nope"}).status_code == 422
    assert client("user").get("/finance/movements").status_code == 403
    assert client("admin", is_club=False).get("/finance/movements").status_code == 403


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
            {**charge("c", 100, "partial", "2026-11-03", paid=50), "category": " monthly "}]

    def credit(cid, amount, day="2026-12-05", **extra):
        return {"source": "payment_request", "payment_request_id": cid, "amount": D(amount), "date": day, **extra}

    credited = [credit("a", 700), credit("b", 100), credit("c", 50),   # c is due in Nov, credited in Dec: counts
                credit("b", 999, voided_at="x"), credit("a", 1, day="2026-11-30"),  # voided / another month
                {"source": "income", "category": "Patrocinio", "amount": D(150), "date": "2026-12-05"},
                {"source": "income", "category": "Rifa", "amount": D(99), "date": "2026-12-05", "voided_at": "x"}]
    out = fs.income_composition(rows, credited, date(2026, 12, 1), date(2026, 12, 31))
    assert out["total"] == 1000
    assert [(i["source"], i["key"], i["amount"], i["share"]) for i in out["items"]] == [
        ("charge", "monthly", 750, D("75.0")), ("income", "Patrocinio", 150, D("15.0")),
        ("charge", "order", 100, D("10.0"))]
    assert out["concentration"] == {"source": "charge", "key": "monthly", "share": D("75.0")}
    even = fs.income_composition(rows, [credit("b", 100), credit("c", 50), credited[5]], date(2026, 12, 1),
                                 date(2026, 12, 31))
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
    assert monthly[-2]["income"] == 400 and monthly[-1]["income"] == 350 and monthly[-1]["expenses"] == 150
    assert monthly[-1]["cumulative_net"] == sum(m["net"] for m in monthly) == -90 + 400 + 200
    assert monthly[-1]["cash"] == 1110
    assert charts["income_composition"]["total"] == 350
    assert charts["expense_composition"]["items"] == [{"key": "Otros", "amount": 150, "share": 100.0}]
    assert [b["key"] for b in charts["aging"]] == ["current", "d1_30", "d31_60", "d61_90", "d90_plus"]
    assert charts["expense_funnel"][0] == {"key": "registered", "count": 2, "amount": 230}


def test_an_unlabeled_income_counts_in_the_category_of_its_account():
    """Same rule as /incomes: every income has a club category, so the categories add up to the club total."""
    legacy = {"id": "inc_old", "account_id": "acc1", "bank_account_id": "b2", "workspace_id": "ws1",
              "source": "income", "amount": D(20), "date": "2026-12-10"}
    svc = club(extra_movements=[legacy])
    total = svc.get("acc1")["income"]["other_income"]
    by_ws = [svc.get("acc1", workspace_id=ws)["income"]["other_income"] for ws in ("ws1", "ws2")]
    assert by_ws == [20, 50] and sum(by_ws) == total == 70


def test_a_charge_paid_without_an_account_is_not_income_but_shows_in_the_reconciliation():
    """A legacy charge marked paid without choosing an account has no movement: it adds 0 to the income (no money
    reached an account) and the reconciliation shows it."""
    out = club().get("acc1")  # c2 (due 7 Dec) collected 100 and has no movement
    assert out["income"]["payment_income"] == 300  # only c1, credited
    assert out["kpis"]["collection_rate"]["collected"] == 400  # billed basis still counts c2's 100
    assert out["reconciliation"] == {"charges": 1, "amount": 100}


# ── movements (`GET /finance/movements`) ─────────────────────────────────────

def test_movements_are_the_rows_the_summary_adds_up():
    svc = club()
    summary = svc.get("acc1")
    page = svc.movements("acc1")
    assert [(r["kind"], r["date"], r["amount"]) for r in page["items"]] == [
        ("income", "2026-12-08", 50), ("charge", "2026-12-06", 300), ("expense", "2026-12-03", 150)]
    charge_row = page["items"][1]
    assert charge_row["detail"] == "Mensualidad diciembre" and charge_row["person"] == "Ana Pérez"  # never the e-mail
    assert charge_row["bank_name"] == "Davivienda" and charge_row["type"] == "monthly"
    assert charge_row["workspace_id"] == "ws1" and charge_row["payment_request_id"] == "c1"
    expense_row = page["items"][2]
    assert expense_row["kind"] == "expense" and expense_row["expense_id"] == "e1" and expense_row["type"] == "Otros"
    t = page["totals"]
    assert t["charge"] == summary["income"]["payment_income"] and t["income"] == summary["income"]["other_income"]
    assert t["in"] == summary["income"]["total_income"] and t["out"] == summary["income"]["expenses_paid"]
    assert t["net"] == summary["income"]["net_balance"] and t["count"] == 3
    # the voided income and the other club's rows never appear
    assert {r["id"] for r in page["items"]} == {"inc_1", "adj_pr_c1_s", "p1"}


def test_movements_filters_and_pages():
    svc = club()
    charges = svc.movements("acc1", date_from="2026-11-01", date_to="2026-12-31", kinds=["charge"])
    assert [r["payment_request_id"] for r in charges["items"]] == ["c1", "c4"]
    assert charges["totals"]["charge"] == 700 and charges["totals"]["count"] == 2
    assert svc.movements("acc1", bank_account_id="b2")["totals"]["count"] == 1  # only the income in Caja
    assert svc.movements("acc1", workspace_id="ws2")["totals"]["in"] == 50
    assert svc.movements("acc1", kinds=["expense"], type_key="Otros")["totals"]["out"] == 150
    first = svc.movements("acc1", limit=2)
    second = svc.movements("acc1", limit=2, cursor=first["next_cursor"])
    assert len(first["items"]) == 2 and [r["id"] for r in second["items"]] == ["p1"]
    assert second["next_cursor"] is None and second["totals"]["count"] == 3
    for kwargs in ({"kinds": ["nope"]}, {"limit": 0}, {"limit": fs.MAX_MOVEMENTS_PAGE + 1}, {"cursor": "bad"}):
        with pytest.raises(FinanceError) as err:
            svc.movements("acc1", **kwargs)
        assert err.value.status_code == 422


def test_movements_answer_the_screen_in_one_capped_response():
    """One request: up to the cap, the totals of everything, and a cursor only when there is more."""
    many = [{"id": f"inc_{i:04d}", "account_id": "acc1", "bank_account_id": "b2", "source": "income",
             "amount": D(1), "date": "2026-12-10", "created_at": f"2026-12-10T00:00:{i % 60:02d}"} for i in range(30)]
    full = club(extra_movements=many).movements("acc1")
    assert full["next_cursor"] is None and len(full["items"]) == 33 and full["totals"]["count"] == 33
    capped = club(extra_movements=many).movements("acc1", limit=10)
    assert len(capped["items"]) == 10 and capped["next_cursor"] and capped["totals"]["count"] == 33
