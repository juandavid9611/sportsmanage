"""HTTP surface of the partners' shop: real routers and guards over the real service (moto tables)."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import auth
import di
from api import partner_portal, partner_portal_shop, partner_shop
from tests.partners.support import CLUB, WS
from tests.partners.test_partner_shop import shop  # noqa: F401  (fixture)


class Accounts:
    def get(self, account_id):
        return {"id": account_id, "product": "club"}


def client(svc, role, sub):
    app = FastAPI()
    for r in (partner_portal.router, partner_portal_shop.router, partner_shop.router):
        app.include_router(r)
    app.dependency_overrides[di.get_partner_shop_service] = lambda: svc
    app.dependency_overrides[di.get_account_service] = lambda: Accounts()
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": sub}
    app.dependency_overrides[auth.get_user_accounts] = lambda: {
        "account_ids": [CLUB], "accounts_roles": {CLUB: role}, "user_id": sub}
    app.dependency_overrides[auth.get_account_id] = lambda: CLUB
    return TestClient(app)


def test_partner_publishes_member_orders_partner_moves_it(shop):  # noqa: F811
    partner = client(shop["svc"], "aliado_comercial", shop["fl_user"])
    res = partner.post("/partner-portal/products", json={"name": "Proteína", "price": 150000, "priceSale": 120000,
                                                          "stock": None, "category": "Suplementos y nutrición"})
    assert res.status_code == 201, res.text
    product = res.json()
    assert product["priceSale"] == 120000 and product["inventoryType"] == "unlimited"

    assert product["clubPrice"] == 120000 and product["playerPrice"] is None

    admin = client(shop["svc"], "admin", "admin1")
    url = f"/partner-shop/admin/products/{shop['fl']['id']}/{product['id']}/price"
    assert admin.put(url, json={"playerPrice": 110000, "clubPrice": 120000}).status_code == 400
    res = admin.put(url, json={"playerPrice": 130000, "clubPrice": 120000})
    assert res.status_code == 200 and res.json()["product"]["playerPrice"] == 130000, res.text

    member = client(shop["svc"], "user", "player1")
    assert member.put(url, json={"playerPrice": 120000, "clubPrice": 120000}).status_code in (401, 403)
    catalog = member.get("/partner-shop/products", params={"partnerId": shop["fl"]["id"]}).json()
    assert [(c["partnerName"], c["product"]["name"]) for c in catalog] == [("FL Shop 10", "Proteína")]
    res = member.post("/partner-shop/orders", json={"partnerId": shop["fl"]["id"], "workspaceId": WS[CLUB],
                                                    "contactConsent": True,
                                                    "lines": [{"productId": product["id"], "quantity": 2}]})
    assert res.status_code == 201, res.text
    order = res.json()
    assert order["statusLabel"] == "Recibido" and order["buyer"]["team"] == "Sub-15 A" and order["total"] == 260000
    assert "clubPrice" not in catalog[0]["product"] and order["clubEarnings"] is None

    res = partner.put(f"/partner-portal/orders/{order['id']}/status", json={"status": "ready"})
    assert res.status_code == 200 and res.json()["statusLabel"] == "Listo para entregar"
    assert partner.put(f"/partner-portal/orders/{order['id']}/status", json={"status": "pagado"}).status_code == 422
    assert partner.get("/partner-portal/summary").json()["ordersThisMonth"] == 1
    assert member.get("/partner-shop/orders/mine").json()[0]["status"] == "ready"
    partner.put(f"/partner-portal/orders/{order['id']}/status", json={"status": "delivered"})
    assert admin.get("/partner-shop/admin/settlements").json()[0]["clubEarnings"] == 20000
    assert partner.get("/partner-portal/summary").json()["settlements"][0]["clubEarnings"] == 20000


def test_errors_and_role_gates(shop):  # noqa: F811
    member = client(shop["svc"], "user", "player1")
    assert member.post("/partner-shop/orders", json={"partnerId": shop["fl"]["id"], "contactConsent": False,
                                                     "lines": [{"productId": "x", "quantity": 1}]}).status_code == 400
    assert member.post("/partner-shop/orders", json={"partnerId": "nope", "contactConsent": True,
                                                     "lines": [{"productId": "x", "quantity": 1}]}).status_code == 404
    for path in ("orders", "products", "settlements"):
        assert member.get(f"/partner-shop/admin/{path}").status_code in (401, 403)
    assert member.get("/partner-portal/orders").status_code in (401, 403)
    assert client(shop["svc"], "admin", "admin1").get("/partner-shop/admin/orders").status_code == 200
    health = client(shop["svc"], "aliado_salud", shop["lab_user"])
    assert health.get("/partner-portal/products").status_code in (401, 403)
    assert health.get("/partner-shop/products").status_code in (401, 403)


@pytest.mark.parametrize("path", ["/partner-portal/products", "/partner-shop/products"])
def test_shop_unavailable_without_tables(path):
    role = "aliado_comercial" if path.startswith("/partner-portal") else "user"
    assert client(None, role, "u1").get(path).status_code == 503
