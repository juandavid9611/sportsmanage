import logging

import pytest
from fastapi import HTTPException

from auth import ClubAccountChecker, RequireProduct, product_enforcement
from core.product import CLUB, TOURNAMENT


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


def call(checker, account):
    return checker(account_id="a1", account_svc=FakeAccountSvc(account))


def test_matching_product_passes():
    assert call(RequireProduct(CLUB), {"id": "a1", "product": CLUB}) is True


def test_legacy_account_matches_through_settings_account_type():
    assert call(RequireProduct(TOURNAMENT), {"id": "a1", "settings": {"account_type": TOURNAMENT}}) is True


def test_hard_guard_refuses_the_other_product():
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB), {"id": "a1", "product": TOURNAMENT})
    assert exc.value.status_code == 403
    assert exc.value.detail == "This feature is only available for club accounts."


def test_soft_guard_warns_and_lets_the_request_through(monkeypatch, caplog):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    with caplog.at_level(logging.WARNING):
        assert call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT}) is True
    assert "product mismatch" in caplog.text


def test_soft_guard_enforces_by_default(monkeypatch):
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT})
    assert exc.value.status_code == 403


def test_soft_guard_enforces_when_the_switch_is_on(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT})
    assert exc.value.status_code == 403


def test_unknown_account_is_refused_even_in_warn_mode(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), None)
    assert exc.value.status_code == 403


def test_unknown_product_value_never_matches(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    with pytest.raises(HTTPException):
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "settings": {"account_type": "federation"}})


def test_existing_club_checker_stays_a_hard_guard(monkeypatch):
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    with pytest.raises(HTTPException):
        call(ClubAccountChecker(), {"id": "a1", "product": TOURNAMENT})
    assert call(ClubAccountChecker(), {"id": "a1", "product": CLUB}) is True


def test_enforcement_mode_defaults_to_enforce(monkeypatch):
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    assert product_enforcement() == "enforce"
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "")
    assert product_enforcement() == "enforce"
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "ENFORCE")
    assert product_enforcement() == "enforce"


def test_enforcement_warn_is_the_explicit_way_back(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    assert product_enforcement() == "warn"
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", " WARN ")
    assert product_enforcement() == "warn"


def test_unknown_product_is_refused_in_warn_mode_too(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "settings": {"account_type": "federation"}})
    assert exc.value.status_code == 403


def test_soft_warning_names_the_route(monkeypatch, caplog):
    from types import SimpleNamespace

    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    request = SimpleNamespace(method="GET", url=SimpleNamespace(path="/events/42"))
    checker = RequireProduct(CLUB, soft=True)
    with caplog.at_level(logging.WARNING):
        assert checker(account_id="a1", account_svc=FakeAccountSvc({"id": "a1", "product": TOURNAMENT}), request=request) is True
    assert "GET /events/42" in caplog.text
