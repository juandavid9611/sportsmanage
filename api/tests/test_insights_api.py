"""GET /insights/{pillar}: wiring, validation and error mapping. The service is a fake (no AWS)."""
from unittest import mock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from core.insights import ScopeError
from core.product import CLUB, TOURNAMENT
from services.insights_service import UnknownPillar

ACC = "acc1"


class FakeInsights:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result or {"pillar": "competitive", "cards": []}, error, []

    def get(self, pillar, **kwargs):
        self.calls.append((pillar, kwargs))
        if self.error:
            raise self.error
        return self.result


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


def build(svc, account=None, guarded=False, role="user", authenticated=True, overrides=True, fin=None):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import insights
    app = FastAPI()
    deps = [Depends(auth.RequireProduct(CLUB, soft=True))] if guarded else []
    app.include_router(insights.router, dependencies=deps)
    app.dependency_overrides[di.get_insights_service] = lambda: svc
    app.dependency_overrides[di.get_financial_insights_service] = lambda: fin
    if overrides:
        if authenticated:
            app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1"}
        app.dependency_overrides[auth.get_account_id] = lambda: ACC
        app.dependency_overrides[auth.get_account_role] = lambda: role
    if account is not None:
        app.dependency_overrides[di.get_account_service] = lambda: FakeAccountSvc(account)
    return TestClient(app)


def test_passes_identity_and_query_through_and_returns_the_dict():
    svc = FakeInsights({"pillar": "training", "cards": [1]})
    res = build(svc).get("/insights/training", params={"workspace_id": "ws1", "days": 30})
    assert res.status_code == 200 and res.json() == {"pillar": "training", "cards": [1]}
    assert svc.calls == [("training", {"user_id": "u1", "account_id": ACC, "workspace_id": "ws1", "days": 30})]


def test_defaults_are_no_workspace_and_90_days():
    svc = FakeInsights()
    assert build(svc).get("/insights/competitive").status_code == 200
    assert svc.calls[0][1]["workspace_id"] is None and svc.calls[0][1]["days"] == 90


def test_client_cannot_spoof_identity_or_account():
    svc = FakeInsights()
    res = build(svc).get("/insights/competitive", params={"user_id": "evil", "sub": "evil", "account_id": "evil"})
    assert res.status_code == 200
    assert svc.calls[0][1]["user_id"] == "u1" and svc.calls[0][1]["account_id"] == ACC


@pytest.mark.parametrize("role", ["guest", "", "viewer"])
def test_role_outside_admin_coach_user_is_refused(role):
    svc = FakeInsights()
    assert build(svc, role=role).get("/insights/competitive").status_code in (401, 403) and svc.calls == []


def test_route_requires_an_authenticated_user():
    svc = FakeInsights()
    res = build(svc, authenticated=False).get("/insights/competitive")
    assert res.status_code in (401, 403) and svc.calls == []


def test_no_credentials_at_all_is_refused():
    svc = FakeInsights()
    res = build(svc, overrides=False).get("/insights/competitive")
    assert res.status_code in (401, 403) and svc.calls == []


@pytest.mark.parametrize("days", [3, 6, 366, 400])
def test_days_out_of_range_is_422(days):
    svc = FakeInsights()
    assert build(svc).get("/insights/competitive", params={"days": days}).status_code == 422
    assert svc.calls == []


def test_scope_error_is_403():
    res = build(FakeInsights(error=ScopeError("x"))).get("/insights/competitive")
    assert res.status_code == 403 and res.json()["detail"] == "You do not have access to that scope."


def test_unknown_pillar_is_404():
    assert build(FakeInsights(error=UnknownPillar("nope"))).get("/insights/nope").status_code == 404


def test_missing_service_is_503():
    assert build(None).get("/insights/competitive").status_code == 503


def test_other_errors_are_not_swallowed():
    with pytest.raises(RuntimeError):
        build(FakeInsights(error=RuntimeError("boom"))).get("/insights/competitive")


def test_club_guard_refuses_a_tournament_account_in_enforce_mode(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    svc = FakeInsights()
    res = build(svc, account={"id": ACC, "product": TOURNAMENT}, guarded=True).get("/insights/competitive")
    assert res.status_code == 403 and svc.calls == []


def test_club_guard_lets_a_club_account_through(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    res = build(FakeInsights(), account={"id": ACC, "product": CLUB}, guarded=True).get("/insights/competitive")
    assert res.status_code == 200


def test_get_insights_service_is_none_without_the_table(monkeypatch):
    import di
    monkeypatch.delenv("PARTICIPATION_TABLE_NAME", raising=False)
    assert di.get_insights_service() is None
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "")
    assert di.get_insights_service() is None


def test_get_insights_service_is_none_when_building_fails(monkeypatch):
    import di
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "t")
    monkeypatch.setattr(di, "get_event_repo", mock.Mock(side_effect=RuntimeError("no aws")))
    assert di.get_insights_service() is None


# ---------------------------------------------------------------- financial (its own service, no Participation)

class FakeFinancial:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def get(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return {"pillar": "financial", "cards": []}


def test_financial_passes_identity_workspace_and_period():
    fin = FakeFinancial()
    res = build(FakeInsights(), fin=fin).get("/insights/financial", params={"workspace_id": "ws1", "period": "2026-11"})
    assert res.status_code == 200 and res.json() == {"pillar": "financial", "cards": []}
    assert fin.calls == [{"user_id": "u1", "account_id": ACC, "workspace_id": "ws1", "period": "2026-11"}]


def test_financial_defaults_and_days_is_accepted_and_ignored():
    fin = FakeFinancial()
    assert build(FakeInsights(), fin=fin).get("/insights/financial", params={"days": 30}).status_code == 200
    assert fin.calls == [{"user_id": "u1", "account_id": ACC, "workspace_id": None, "period": None}]


def test_financial_works_without_participation():
    fin = FakeFinancial()
    assert build(None, fin=fin).get("/insights/financial").status_code == 200 and len(fin.calls) == 1


def test_financial_cannot_spoof_identity():
    fin = FakeFinancial()
    build(FakeInsights(), fin=fin).get("/insights/financial", params={"user_id": "evil", "account_id": "evil"})
    assert fin.calls[0]["user_id"] == "u1" and fin.calls[0]["account_id"] == ACC


@pytest.mark.parametrize("period", ["2026-13", "2026-1", "202611", "garbage"])
def test_financial_bad_period_is_422(period):
    fin = FakeFinancial()
    assert build(FakeInsights(), fin=fin).get("/insights/financial", params={"period": period}).status_code == 422
    assert fin.calls == []


def test_financial_scope_error_is_403():
    res = build(FakeInsights(), fin=FakeFinancial(error=ScopeError("x"))).get("/insights/financial")
    assert res.status_code == 403 and res.json()["detail"] == "You do not have access to that scope."


@pytest.mark.parametrize("error", [ValueError("secret@mail.test bad"), RuntimeError("Secret Person"), KeyError("x")])
def test_an_internal_error_is_a_500_not_a_period_422_and_is_logged_without_its_message(error, caplog):
    import logging
    with caplog.at_level(logging.ERROR, logger="api.insights"):
        res = build(FakeInsights(), fin=FakeFinancial(error=error)).get("/insights/financial",
                                                                         params={"period": "2026-11"})
    assert res.status_code == 500 and "period" not in res.text
    logged = " ".join(r.getMessage() + (r.exc_text or "") for r in caplog.records)
    assert type(error).__name__ in logged and "secret" not in logged.lower()


def test_financial_missing_service_is_503():
    assert build(FakeInsights(), fin=None).get("/insights/financial").status_code == 503


def test_other_pillars_never_reach_the_financial_service():
    fin, svc = FakeFinancial(), FakeInsights()
    assert build(svc, fin=fin).get("/insights/competitive").status_code == 200
    assert fin.calls == [] and len(svc.calls) == 1


def test_financial_gate_refuses_other_roles():
    fin = FakeFinancial()
    assert build(FakeInsights(), fin=fin, role="guest").get("/insights/financial").status_code in (401, 403)
    assert fin.calls == []


def test_financial_club_guard_refuses_a_tournament_account_in_enforce_mode(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    fin = FakeFinancial()
    res = build(FakeInsights(), fin=fin, account={"id": ACC, "product": TOURNAMENT}, guarded=True).get(
        "/insights/financial")
    assert res.status_code == 403 and fin.calls == []


def test_get_financial_insights_service_builds_without_participation(monkeypatch):
    import di
    from services.financial_insights_service import FinancialInsightsService
    monkeypatch.delenv("PARTICIPATION_TABLE_NAME", raising=False)
    for var in ("PAYMENT_REQUEST_TABLE_NAME", "EXPENSE_TABLE_NAME", "BUDGET_ITEM_TABLE_NAME",
                "BUDGET_QUANTITY_TABLE_NAME", "BANK_ACCOUNT_TABLE_NAME", "BANK_ADJUSTMENT_TABLE_NAME",
                "EXPENSE_PAYMENT_TABLE_NAME", "MEMBERSHIPS_TABLE_NAME", "ACCOUNT_TABLE_NAME", "WORKSPACE_TABLE_NAME"):
        monkeypatch.setenv(var, f"t-{var}")
    assert isinstance(di.get_financial_insights_service(), FinancialInsightsService)


def test_get_financial_insights_service_is_none_when_building_fails(monkeypatch):
    import di
    monkeypatch.setattr(di, "get_membership_service", mock.Mock(side_effect=RuntimeError("no aws")))
    assert di.get_financial_insights_service() is None
