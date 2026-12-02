"""GET /shop/jersey-numbers: wiring, identity from the token, camelCase shape and error mapping (fake service)."""
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.order_rules import ShopError


class FakeJersey:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def numbers(self, account_id, workspace_id, user_id):
        self.calls.append((account_id, workspace_id, user_id))
        if self.error:
            raise self.error
        return [{"number": n, "status": "mine" if n == 7 else "free"} for n in range(100)]


def build(svc, role="user"):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import shop
    app = FastAPI()
    app.include_router(shop.router)
    app.dependency_overrides[di.get_jersey_number_service] = lambda: svc
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1"}
    app.dependency_overrides[auth.get_account_id] = lambda: "acc"
    app.dependency_overrides[auth.get_account_role] = lambda: role
    return TestClient(app)


def test_returns_the_100_numbers_for_the_caller():
    svc = FakeJersey()
    res = build(svc).get("/shop/jersey-numbers", params={"workspace_id": "w1", "user_id": "evil"})
    assert res.status_code == 200
    body = res.json()
    assert body["workspaceId"] == "w1" and len(body["numbers"]) == 100
    assert body["numbers"][7] == {"number": 7, "status": "mine"}
    assert svc.calls == [("acc", "w1", "u1")]


def test_workspace_is_required_and_membership_errors_map_to_403():
    assert build(FakeJersey()).get("/shop/jersey-numbers").status_code == 422
    res = build(FakeJersey(ShopError("forbidden", "No tienes acceso a este workspace"))).get(
        "/shop/jersey-numbers", params={"workspace_id": "w9"})
    assert res.status_code == 403


def test_needs_an_account_role():
    svc = FakeJersey()
    assert build(svc, role="guest").get("/shop/jersey-numbers", params={"workspace_id": "w1"}).status_code == 401
    assert svc.calls == []
