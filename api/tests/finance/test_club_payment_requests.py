"""GET /payment_requests/club: the income side of the finance budget is the club's (Daniel, 2026-11-18).

Any active admin of at least one category of a club reads the payment requests of ALL its categories; players,
plain members and other clubs never do. `GET /payment_requests` keeps its rules (a player only sees his own).
"""
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.finance.installments_support import ACC, make_service, put_pr
from tests.finance.test_expenses_support import FOREIGN_WS, OTHER_WS, WS, FakeMembership

FEM, MASTER = WS, OTHER_WS


@pytest.fixture
def make_client(finance_db):
    with mock.patch("requests.get") as fake_get:  # auth.py downloads the JWKS at import time
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import payments

    roles = {("u_fem", FEM): "admin", ("u_master", MASTER): "admin", ("player", FEM): "user",
             ("coach", MASTER): "coach", ("gone", MASTER): "admin:disabled", ("other_club", FOREIGN_WS): "admin"}
    membership = FakeMembership(roles)

    class ClubSvc:
        def __init__(self, club):
            self.club = club

        def get(self, account_id):
            return {"id": account_id, "settings": {"account_type": "club" if self.club else "tournament"}}

    svc = make_service(membership=membership)

    def build(user, *, account=ACC, account_role="user", club=True):
        app = FastAPI()
        app.include_router(payments.router)
        app.dependency_overrides[auth.get_current_user] = lambda: {"sub": user}
        app.dependency_overrides[auth.get_account_id] = lambda: account
        app.dependency_overrides[auth.get_account_role] = lambda: account_role
        app.dependency_overrides[di.get_membership_service] = lambda: membership
        app.dependency_overrides[di.get_account_service] = lambda: ClubSvc(club)
        app.dependency_overrides[di.get_payment_request_service] = lambda: svc
        return TestClient(app)

    return build


def ids(response):
    assert response.status_code == 200, response.text
    return sorted(row["id"] for row in response.json())


def seed():
    put_pr("fem1", group=FEM, user="player", total="100000", paid="40000", status="partial")
    put_pr("fem2", group=FEM, user="someone", total="50000")
    put_pr("mas1", group=MASTER, user="m_player", total="80000", status="paid")
    put_pr("foreign", group=FOREIGN_WS, user="x", account="acc2", total="999")


def test_admin_of_one_category_sees_the_requests_of_every_category_of_the_club(make_client):
    seed()
    fem_admin = make_client("u_fem")  # account role 'user': a category admin is not an account admin
    assert ids(fem_admin.get("/payment_requests/club")) == ["fem1", "fem2", "mas1"]
    rows = {r["id"]: r for r in fem_admin.get("/payment_requests/club").json()}
    assert rows["mas1"]["group"] == MASTER and rows["mas1"]["totalAmount"] == 80000
    assert rows["fem1"]["paidAmount"] == 40000 and rows["mas1"]["paidAmount"] == 80000  # legacy paid row
    assert ids(make_client("u_master").get("/payment_requests/club")) == ["fem1", "fem2", "mas1"]


def test_workspace_id_is_only_a_filter(make_client):
    seed()
    client = make_client("u_fem")
    assert ids(client.get("/payment_requests/club", params={"workspace_id": MASTER})) == ["mas1"]
    assert ids(client.get("/payment_requests/club", params={"workspace_id": FEM})) == ["fem1", "fem2"]


def test_other_tenant_gets_nothing_and_never_leaks(make_client):
    seed()
    # an admin of the other club sees only that club's rows
    assert ids(make_client("other_club", account="acc2").get("/payment_requests/club")) == ["foreign"]
    # an admin of club ACC pointing at the other account is not an admin there: 403, no data
    assert make_client("u_fem", account="acc2").get("/payment_requests/club").status_code == 403


@pytest.mark.parametrize("user", ["player", "coach", "gone", "nobody", "other_club"])
def test_who_is_not_a_club_finance_admin_gets_403(make_client, user):
    seed()
    assert make_client(user).get("/payment_requests/club").status_code == 403


def test_tournament_accounts_have_no_finance(make_client):
    seed()
    assert make_client("u_fem", club=False).get("/payment_requests/club").status_code == 403


def test_the_player_list_does_not_change(make_client):
    seed()
    player = make_client("player")
    # a player still gets only his own requests, whatever he asks for
    assert ids(player.get("/payment_requests")) == ["fem1"]
    assert ids(player.get("/payment_requests", params={"user_id": "someone"})) == ["fem1"]
    # an account admin still lists the whole account; the new route did not shadow the detail route
    admin = make_client("u_fem", account_role="admin")
    assert ids(admin.get("/payment_requests")) == ["fem1", "fem2", "mas1"]
    assert admin.get("/payment_requests/fem1").json()["id"] == "fem1"
    assert admin.get("/payment_requests/club").json() != {}  # served by the list route, not as an id
