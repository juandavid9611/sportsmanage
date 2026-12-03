"""GET /users and GET /users/{id} go through UserService._map_user / _map_users: the player card token (and its
issue date) of any club never reaches another member, or a teammate could forge the QR."""
from services.user_service import UserService


class FakeCognito:
    def get_user(self, email):
        return {"UserStatus": "CONFIRMED"}


class FakeRepo:
    def __init__(self, item):
        self.item = item

    def get(self, user_id, account_id):
        return dict(self.item)


ITEM = {"id": "u2", "email": "b@example.com", "user_name": "Compañero", "user_status": "active",
        "card_token_club1": "secret_" + "s" * 20, "card_issued_at_club1": "2026-12-03T15:00:00Z",
        "card_token_club2": "other_" + "o" * 20, "card_token": "legacy_" + "l" * 20, "card_issued_at": "x"}


def svc(item=ITEM):
    s = UserService.__new__(UserService)  # only the mapping is under test: no AWS clients
    s.repo, s.cog_wrapper, s.s3 = FakeRepo(item), FakeCognito(), None
    return s


def assert_clean(view):
    leaked = [k for k in view if k.startswith(("card_token", "card_issued_at"))]
    assert leaked == [], leaked
    assert "secret_" not in repr(view) and "other_" not in repr(view)


def test_get_user_view_has_no_card_token():
    view = svc().get("u2", "club1")
    assert view["name"] == "Compañero"
    assert_clean(view)


def test_list_view_has_no_card_token():
    views = svc()._map_users([dict(ITEM)], [{"Username": "u2", "UserStatus": "CONFIRMED"}])
    assert len(views) == 1
    assert_clean(views[0])
