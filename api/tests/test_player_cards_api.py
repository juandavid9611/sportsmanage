"""HTTP layer of the player card: the public check (identical 404s, headers, no auth, serialized allowlist), the
member routes' auth, and the token redaction in logs. The service runs on the in-memory fakes of its unit tests."""
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.request_context import redact_path
from tests.services.test_player_card_service import TOKEN, membership, player, service

ALLOWED = {"userId", "accountId", "name", "avatarUrl", "shirtNumber", "categories", "active", "issuedAt", "club",
           "verifiedAt"}


def build(svc, authenticated=False):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import player_cards
    app = FastAPI()
    app.include_router(player_cards.router)
    app.include_router(player_cards.public_router)
    app.dependency_overrides[di.get_player_card_service] = lambda: svc
    if authenticated:
        app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1"}
        app.dependency_overrides[auth.get_account_id] = lambda: "club1"
        app.dependency_overrides[auth.get_account_role] = lambda: "user"
    return TestClient(app)


@pytest.fixture
def client():
    svc, _ = service(users={"u1": player(card_token_club1=TOKEN), "u2": player(id="u2")},
                     rows=[membership(), membership("ws2", role="coach"), membership(user="u2")])
    return build(svc)


def test_valid_check_needs_no_auth_and_serializes_only_the_allowlist(client):
    res = client.get(f"/public/player-cards/club1/u1/{TOKEN}")
    assert res.status_code == 200
    body = res.json()
    assert set(body) == ALLOWED
    assert all(set(c) == {"id", "name"} for c in body["categories"])
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("path", [
    f"/public/player-cards/club1/nobody/{TOKEN}",          # unknown user
    "/public/player-cards/club1/u1/" + "x" * 24,           # wrong token
    f"/public/player-cards/club1/u2/{TOKEN}",              # user without a token
    f"/public/player-cards/club2/u1/{TOKEN}",              # another club
    "/public/player-cards/club1/u1/short",                 # malformed token
])
def test_every_miss_is_the_same_uncached_404(client, path):
    res = client.get(path)
    assert res.status_code == 404
    assert res.json() == {"detail": "Not found"}
    assert res.headers["cache-control"] == "no-store"


def test_rotated_token_is_404_and_the_new_one_verifies():
    svc, _ = service(users={"u1": player(card_token_club1=TOKEN)})
    svc._token_factory = lambda: "new_" + "n" * 20
    client = build(svc, authenticated=True)
    res = client.post("/player-cards/me/rotate")
    assert res.status_code == 200 and res.json()["token"] == "new_" + "n" * 20
    assert client.get(f"/public/player-cards/club1/u1/{TOKEN}").status_code == 404
    assert client.get("/public/player-cards/club1/u1/" + "new_" + "n" * 20).status_code == 200


def test_me_returns_only_the_callers_card_uncached():
    svc, _ = service(users={"u1": player(), "u2": player(id="u2", user_name="Otro")},
                     rows=[membership(), membership(user="u2")])
    client = build(svc, authenticated=True)
    res = client.get("/player-cards/me")
    assert res.status_code == 200 and res.json()["userId"] == "u1" and res.json()["rh"] == "O+"
    assert res.headers["cache-control"] == "no-store"
    assert client.post("/player-cards/me/rotate").headers["cache-control"] == "no-store"


@pytest.mark.parametrize("method,path", [("get", "/player-cards/me"), ("post", "/player-cards/me/rotate")])
def test_member_routes_refuse_without_auth(client, method, path):
    assert getattr(client, method)(path).status_code in (401, 403)


def test_redact_path_hides_only_the_card_token():
    assert redact_path(f"/public/player-cards/club1/u1/{TOKEN}") == "/public/player-cards/club1/u1/***"
    assert redact_path("/public/player-cards/") == "/public/player-cards/"
    assert redact_path("/events/abc") == "/events/abc"
