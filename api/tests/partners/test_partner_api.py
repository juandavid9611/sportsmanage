"""HTTP surface of the partner routes: the real routers and guards; identity, roles and the service are given."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import auth
import di
from api import partner_portal, partners, users
from tests.partners.support import CLUB, invite_and_accept, make_world, new_partner


class Accounts:
    def get(self, account_id):
        return {"id": account_id, "product": "club"}


def client(world, role, sub="admin1"):
    app = FastAPI()
    for r in (partners.router, partner_portal.router, users.router):
        app.include_router(r)
    app.dependency_overrides[di.get_partner_service] = lambda: world.svc if world else None
    app.dependency_overrides[di.get_account_service] = lambda: Accounts()
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": sub}
    app.dependency_overrides[auth.get_user_accounts] = lambda: {
        "account_ids": [CLUB], "accounts_roles": {CLUB: role}, "user_id": sub}
    app.dependency_overrides[auth.get_account_id] = lambda: CLUB
    return TestClient(app)


def test_admin_creates_and_lists_in_camel_case(finance_db):
    world = make_world()
    c = client(world, "admin")
    res = c.post("/partners", json={"name": "La Oficina", "type": "comercial", "contactPhone": "3001234567"})
    assert res.status_code == 201
    body = res.json()
    assert body["linkStatus"] == "active" and body["ownedByThisClub"] is True and body["contactPhone"] == "3001234567"
    assert [p["name"] for p in c.get("/partners").json()] == ["La Oficina"]


def test_validation_and_domain_errors_map_to_http(finance_db):
    world = make_world()
    c = client(world, "admin")
    assert c.post("/partners", json={"name": "", "type": "comercial"}).status_code == 422
    assert c.post("/partners", json={"name": "X", "type": "otro"}).status_code == 422
    assert c.post("/partners", json={"name": "X", "type": "salud", "contactEmail": "sin-arroba"}).status_code == 422
    assert c.post("/partners", json={"name": "X", "type": "salud", "logoUrl": "javascript:alert(1)"}).status_code == 422
    assert c.post("/partners", json={"name": "X", "type": "salud", "website": "no es un sitio"}).status_code == 422
    for bad in ("javascript:alert(1).a", "data:text/html,x.y", "vbscript:x.y"):
        assert c.post("/partners", json={"name": "X", "type": "salud", "website": bad}).status_code == 422
    for site in ("laoficina.co", "https://laoficina.co/menu", "@la.oficina", "laoficina.co:8080/menu"):
        assert c.post("/partners", json={"name": f"X {site}", "type": "salud", "website": site}).status_code == 201
    assert c.get("/partners/nope").status_code == 404
    partner = new_partner(world)
    assert c.post(f"/partners/{partner['id']}/invitations", json={"email": "sin-arroba"}).status_code == 400


@pytest.mark.parametrize("role", ["user", "coach", "aliado_comercial", "aliado_salud"])
def test_non_admins_cannot_manage_partners(finance_db, role):
    world = make_world()
    c = client(world, role)
    assert c.get("/partners").status_code in (401, 403)
    assert c.post("/partners", json={"name": "X", "type": "salud"}).status_code in (401, 403)


def test_portal_me_for_a_partner_user_and_refused_for_club_roles(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    res = client(world, "aliado_salud", sub=user_id).get("/partner-portal/me")
    assert res.status_code == 200
    assert res.json()["partner"]["name"] == "Elite Motion Lab" and res.json()["role"] == "aliado_salud"
    assert client(world, "admin").get("/partner-portal/me").status_code == 401
    # a partner role without a partner row (inconsistent data) is refused by the service
    assert client(world, "aliado_salud", sub="ghost").get("/partner-portal/me").status_code == 403


def test_partner_user_reads_only_its_own_user_row(finance_db):
    world = make_world()

    class Users:
        def get(self, user_id, account_id):
            return {"id": user_id}

    app_client = client(world, "aliado_comercial", sub="shop1")
    app_client.app.dependency_overrides[di.get_user_service] = lambda: Users()
    assert app_client.get("/users/shop1").status_code == 200
    assert app_client.get("/users/player1").status_code == 401


def test_routes_answer_503_where_the_tables_do_not_exist():
    assert client(None, "admin").get("/partners").status_code == 503
