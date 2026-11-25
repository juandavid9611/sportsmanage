from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import auth
from auth import ClubAccountChecker, RequireProduct, product_enforcement
from core.product import CLUB, TOURNAMENT
from utils import slack_alerts


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


def fake_request(template="/events/{event_id}", path="/events/42", method="GET"):
    route = SimpleNamespace(path=template) if template else None
    return SimpleNamespace(method=method, url=SimpleNamespace(path=path), scope={"route": route})


@pytest.fixture
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr(slack_alerts, "send_slack_alert", lambda **kw: calls.append(kw))
    slack_alerts._LAST_SENT.clear()
    return calls


@pytest.fixture
def recorder(monkeypatch):
    calls = []
    monkeypatch.setattr(auth, "alert_with_stack", lambda **kw: calls.append(kw))
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    return calls


def call(checker, account, request=None):
    return checker(account_id="a1", account_svc=FakeAccountSvc(account), request=request)


# ---- 1. per-call suppression window


def test_long_suppress_window_sends_once(sent):
    for _ in range(2):
        slack_alerts.alert_with_stack("t", {"k": "v"}, "", level="warning", suppress_sec=3600)
    assert len(sent) == 1


def test_zero_suppress_window_sends_every_time(sent):
    for _ in range(2):
        slack_alerts.alert_with_stack("t", {"k": "v"}, "", level="warning", suppress_sec=0)
    assert len(sent) == 2


def test_default_suppress_window_is_unchanged(sent):
    for _ in range(2):
        slack_alerts.alert_with_stack("t", {"k": "v"}, "", level="warning")
    assert len(sent) == 1


# ---- 2. RequireProduct alerts


def test_warn_mode_mismatch_alerts_once(recorder, monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    assert call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT}, fake_request()) is True
    assert len(recorder) == 1
    alert = recorder[0]
    assert alert["level"] == "warning"
    assert "allowed (warn mode)" in alert["title"]
    assert alert["detail_fields"]["route"] == "/events/{event_id}"
    assert alert["detail_fields"]["method"] == "GET"
    assert alert["detail_fields"]["account_id"] == "a1"
    assert alert["suppress_sec"] == 3600


def test_route_falls_back_to_the_concrete_path(recorder, monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT}, fake_request(template=None))
    assert recorder[0]["detail_fields"]["route"] == "/events/42"


def test_hard_guard_block_alerts(recorder):
    with pytest.raises(HTTPException):
        call(ClubAccountChecker(), {"id": "a1", "product": TOURNAMENT}, fake_request())
    assert len(recorder) == 1
    assert "blocked" in recorder[0]["title"]


def test_soft_guard_in_enforce_mode_alerts_blocked(recorder, monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    with pytest.raises(HTTPException):
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT}, fake_request())
    assert len(recorder) == 1
    assert recorder[0]["title"].endswith("blocked")


def test_unknown_product_alerts_blocked(recorder, monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    with pytest.raises(HTTPException):
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "settings": {"account_type": "federation"}}, fake_request())
    assert len(recorder) == 1
    assert recorder[0]["title"].endswith("blocked")


def test_missing_account_alerts(recorder, monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), None, fake_request())
    assert exc.value.status_code == 403
    assert len(recorder) == 1
    assert "account not found" in recorder[0]["title"]
    assert recorder[0]["detail_fields"]["account_product"] == "missing"


def test_matching_product_sends_nothing(recorder):
    assert call(RequireProduct(CLUB), {"id": "a1", "product": CLUB}, fake_request()) is True
    assert recorder == []


def test_alert_without_a_request_still_works(recorder, monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    assert call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT}) is True
    assert recorder[0]["detail_fields"]["route"] == "-"


def _boom(**kw):
    raise RuntimeError("slack is down")


def test_failing_alert_does_not_change_the_warn_outcome(monkeypatch):
    monkeypatch.setattr(auth, "alert_with_stack", _boom)
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "warn")
    assert call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT}, fake_request()) is True


def test_failing_alert_does_not_change_the_block_outcome(monkeypatch):
    monkeypatch.setattr(auth, "alert_with_stack", _boom)
    monkeypatch.delenv("PRODUCT_ENFORCEMENT", raising=False)
    with pytest.raises(HTTPException) as exc:
        call(ClubAccountChecker(), {"id": "a1", "product": TOURNAMENT}, fake_request())
    assert exc.value.status_code == 403
    assert exc.value.detail == "This feature is only available for club accounts."
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), None, fake_request())
    assert exc.value.status_code == 403


# ---- 3. mistyped PRODUCT_ENFORCEMENT


def test_unknown_enforcement_value_alerts_and_fails_closed(recorder, monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforced")
    assert product_enforcement() == "enforce"
    assert len(recorder) == 1
    alert = recorder[0]
    assert alert["title"] == "PRODUCT_ENFORCEMENT has an unknown value"
    assert alert["level"] == "warning"
    assert alert["suppress_sec"] == 3600
    assert alert["detail_fields"] == {"value": "enforced", "effective_mode": "enforce"}


@pytest.mark.parametrize("value", ["warn", "enforce", "ENFORCE", " Warn ", ""])
def test_valid_enforcement_values_send_nothing(recorder, monkeypatch, value):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", value)
    product_enforcement()
    assert recorder == []


def test_unset_enforcement_sends_nothing(recorder):
    assert product_enforcement() == "enforce"
    assert recorder == []


def test_failing_alert_does_not_break_enforcement_lookup(monkeypatch):
    monkeypatch.setattr(auth, "alert_with_stack", _boom)
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforced")
    assert product_enforcement() == "enforce"


def test_unknown_enforcement_value_blocks_a_mismatch(recorder, monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforced")
    with pytest.raises(HTTPException) as exc:
        call(RequireProduct(CLUB, soft=True), {"id": "a1", "product": TOURNAMENT}, fake_request())
    assert exc.value.status_code == 403
