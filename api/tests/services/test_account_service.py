import pytest
from pydantic import ValidationError

from api.schemas.accounts import (
    AccountBranding, AccountSettings, CreateAccount, UpdateAccount,
)
from services.account_service import AccountService, ProductChangeError


class FakeAccountRepo:
    """DynamoDB `SET field = value` semantics: each top-level field is replaced as a whole."""

    def __init__(self, items):
        self.items = {i["id"]: dict(i) for i in items}

    def get(self, account_id):
        return self.items.get(account_id)

    def put(self, item):
        self.items[item["id"]] = item

    def update(self, account_id, updates):
        self.items[account_id].update(updates)


class FakeMemberships:
    def __init__(self):
        self.created = []

    def create_membership(self, **kwargs):
        self.created.append(kwargs)


def tournament_account(**overrides):
    base = {
        "id": "a1", "name": "Liga", "product": "tournament",
        "settings": {"default_workspace": "ws_main", "timezone": "America/Bogota", "account_type": "tournament"},
        "subscription": {"plan": "free"},
        "branding": {"logo_url": "logo.png", "primary_color": "#fff"},
    }
    base.update(overrides)
    return base


def service(account=None):
    repo = FakeAccountRepo([account or tournament_account()])
    return AccountService(repo, FakeMemberships()), repo


def test_create_writes_product_and_keeps_the_legacy_account_type():
    repo = FakeAccountRepo([])
    svc = AccountService(repo, FakeMemberships())
    account = svc.create(
        CreateAccount(id="a9", name="Liga", settings=AccountSettings(account_type="tournament", default_workspace="ws_x")),
        owner_user_id="u1",
    )
    assert account["product"] == "tournament"
    assert account["settings"]["account_type"] == "tournament"
    assert repo.items["a9"]["product"] == "tournament"


def test_create_without_settings_is_a_club():
    svc = AccountService(FakeAccountRepo([]), FakeMemberships())
    account = svc.create(CreateAccount(id="a9", name="Club"))
    assert account["product"] == "club"
    assert account["settings"]["account_type"] == "club"


def test_partial_settings_update_keeps_the_other_settings():
    svc, repo = service()
    svc.update("a1", UpdateAccount(settings=AccountSettings(timezone="America/Lima")))
    assert repo.items["a1"]["settings"] == {
        "default_workspace": "ws_main", "timezone": "America/Lima", "account_type": "tournament",
    }


def test_partial_branding_update_keeps_the_other_branding_fields():
    svc, repo = service()
    svc.update("a1", UpdateAccount(branding=AccountBranding(primary_color="#000")))
    assert repo.items["a1"]["branding"] == {"logo_url": "logo.png", "primary_color": "#000"}


def test_changing_the_product_is_refused_and_nothing_is_written():
    svc, repo = service()
    with pytest.raises(ProductChangeError):
        svc.update("a1", UpdateAccount(settings=AccountSettings(account_type="club")))
    assert repo.items["a1"]["settings"]["account_type"] == "tournament"


def test_resending_the_same_product_is_accepted():
    svc, repo = service()
    svc.update("a1", UpdateAccount(settings=AccountSettings(account_type="tournament", timezone="America/Lima")))
    assert repo.items["a1"]["settings"]["timezone"] == "America/Lima"


def test_legacy_account_without_product_accepts_its_own_type():
    legacy = tournament_account()
    del legacy["product"]
    legacy["settings"]["account_type"] = "club"
    svc, repo = service(legacy)
    svc.update("a1", UpdateAccount(settings=AccountSettings(account_type="club", currency="USD")))
    assert repo.items["a1"]["settings"]["currency"] == "USD"


def test_unknown_account_type_is_rejected_by_the_schema():
    with pytest.raises(ValidationError):
        AccountSettings(account_type="federation")
