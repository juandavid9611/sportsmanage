"""GET /insights/financial end to end, one test per role: the real router, the real auth chain (gate, account id,
CLUB_ONLY soft guard) and the real FinancialInsightsService over moto tables. Only the JWT, the membership store and the
account record are faked."""
import json
from decimal import Decimal
from unittest import mock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from repositories.ddb_session import expense_table
from tests.finance.installments_support import ACC, put_bank, put_pr

with mock.patch("requests.get") as _jwks:
    _jwks.return_value.json.return_value = {"keys": []}
    import auth
    import di
    from api import insights

PLAYER, COACH, ADMIN, OTHER = "u_player", "u_coach", "u_admin", "u_other"


class Creds:
    def __init__(self, sub):
        self.claims = {"sub": sub}


class Memberships:
    """The membership store (the only source of scope)."""
    def __init__(self, rows):
        self.rows = rows

    def get_user_memberships(self, user_id):
        return [m for m in self.rows if m["user_id"] == user_id]

    def get_user_account_memberships(self, user_id, account_id, include_workspaceless=False):
        return [m for m in self.rows if m["user_id"] == user_id and m["account_id"] == account_id]


class Accounts:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account if account_id == ACC else None


def membership(user, role, ws="ws1", status="active"):
    return {"user_id": user, "account_id": ACC, "workspace_id": ws, "role": role, "status": status}


MEMBERSHIPS = [
    membership(PLAYER, "user"), membership(COACH, "coach"), membership(ADMIN, "admin", "ws2"),
    membership("u_gone", "user", status="disabled"), membership(OTHER, "user", "ws2"),
]


@pytest.fixture
def client(finance_db, monkeypatch):
    put_pr("p1", user=PLAYER, total="100000", due="2026-11-15", created_time=1)
    put_pr("p2", user=PLAYER, status="overdue", total="50000", paid="20000", due="2026-10-01", created_time=2)
    put_pr("c1", user=COACH, total="7000", due="2026-11-20", created_time=3)
    put_pr("o1", user=OTHER, group="ws2", total="30000", due="2026-11-10", created_time=4)
    put_pr("x1", user=PLAYER, account="acc_other", total="999999", due="2026-11-10", created_time=5)
    expense_table().put_item(Item={"id": "e1", "account_id": ACC, "workspace_id": "ws1", "expense_date": "2026-11-03",
                                   "status": "pendiente", "total_amount": Decimal("15000")})
    put_bank(finance_db, "bac_1")

    def make(user, account=None, warn=False):
        if warn:
            monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
        else:
            monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
        mems, accounts = Memberships(MEMBERSHIPS), Accounts(account or {"id": ACC, "product": "club"})
        from repositories.bank_account_repo_ddb import BankAccountRepo
        from repositories.bank_adjustment_repo_ddb import BankAdjustmentRepo
        from repositories.budget_item_repo_ddb import BudgetItemRepo
        from repositories.budget_quantity_repo_ddb import BudgetQuantityRepo
        from repositories.expense_payment_repo_ddb import ExpensePaymentRepo
        from repositories.expense_repo_ddb import ExpenseRepo
        from repositories.payment_requests_repo_ddb import PaymentRequestsRepo
        from services.bank_account_service import BankAccountService
        from services.financial_insights_service import FinancialInsightsService
        fin = FinancialInsightsService(
            mems, accounts, PaymentRequestsRepo(), ExpenseRepo(), BudgetItemRepo(), BudgetQuantityRepo(),
            BankAccountService(BankAccountRepo(), BankAdjustmentRepo(), ExpensePaymentRepo(), accounts, None))
        app = FastAPI()
        app.include_router(insights.router, dependencies=[Depends(auth.RequireProduct("club", soft=True))])
        app.dependency_overrides[auth.auth] = lambda: Creds(user)
        app.dependency_overrides[di.get_membership_service] = lambda: mems
        app.dependency_overrides[di.get_account_service] = lambda: accounts
        app.dependency_overrides[di.get_insights_service] = lambda: None  # financial must not need Participation
        app.dependency_overrides[di.get_financial_insights_service] = lambda: fin
        return TestClient(app)

    return make


def _get(client):
    return client.get("/insights/financial", params={"period": "2026-11"}, headers={"X-Account-Id": ACC})


def test_no_membership_is_refused(client):
    assert _get(client("u_stranger")).status_code == 403   # no membership at all: the auth chain refuses
    assert _get(client("u_gone")).status_code == 403       # only a disabled membership: the scope refuses


def test_a_player_gets_only_their_own_charges(client):
    res = _get(client(PLAYER))
    assert res.status_code == 200
    body = res.json()
    assert body["scope"] == {"kind": "self", "workspaceIds": ["ws1"], "clubWideOmitted": False}
    assert [c["id"] for c in body["cards"]] == ["my_payments"]
    assert body["cards"][0]["stats"]["outstanding"] == 130000 and body["cards"][0]["stats"]["overdueAmount"] == 30000
    dumped = json.dumps(body)
    for leak in (OTHER, COACH, "Jugador", "example.com", "999999", "7000"):
        assert leak not in dumped, leak


def test_a_coach_sees_no_club_money(client):
    body = _get(client(COACH)).json()
    assert body["scope"]["kind"] == "self" and [c["id"] for c in body["cards"]] == ["my_payments"]
    assert body["cards"][0]["stats"]["outstanding"] == 7000


def test_a_workspace_admin_gets_the_club_cards(client):
    body = _get(client(ADMIN)).json()
    assert body["scope"] == {"kind": "account", "workspaceIds": None, "clubWideOmitted": False}
    assert [c["id"] for c in body["cards"]] == ["collection", "receivables", "top_debtors", "budget",
                                                "month_balance", "cash", "expenses_pending"]
    cards = {c["id"]: c for c in body["cards"]}
    assert cards["collection"]["stats"]["billed"] == 137000          # p1 + c1 + o1; the other club's x1 never
    assert cards["receivables"]["stats"]["outstanding"] == 167000
    assert cards["expenses_pending"]["stats"]["pendingApprovalAmount"] == 15000
    assert cards["cash"]["rows"] == [{"id": "bac_1", "name": "Caja", "balance": 0}]
    assert "example.com" not in json.dumps(body)


def test_a_tournament_account_is_refused_even_in_warn_mode(client):
    tournament = {"id": ACC, "product": "tournament"}
    warned = _get(client(ADMIN, account=tournament, warn=True))
    # the soft guard lets it through in warn mode; the service refuses it
    assert warned.status_code == 403 and warned.json()["detail"] == "You do not have access to that scope."
    assert _get(client(ADMIN, account=tournament)).status_code == 403  # enforce: the router guard refuses first
