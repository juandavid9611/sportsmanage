"""The shop is closed to non-admins unless SHOP_OPEN=true; the product reads and order creation carry the gate."""
import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

import app as app_module
from services.shop_gate import CLOSED_DETAIL, require_shop_open, shop_open


def test_closed_by_default(monkeypatch):
    monkeypatch.delenv("SHOP_OPEN", raising=False)
    assert shop_open() is False


@pytest.mark.parametrize("value", ["", "false", "1", "yes", "tru"])
def test_only_true_opens_it(monkeypatch, value):
    monkeypatch.setenv("SHOP_OPEN", value)
    assert shop_open() is False


def test_true_opens_it_whatever_the_case(monkeypatch):
    monkeypatch.setenv("SHOP_OPEN", " True ")
    assert shop_open() is True


def test_non_admin_is_refused_while_closed(monkeypatch):
    monkeypatch.delenv("SHOP_OPEN", raising=False)
    with pytest.raises(HTTPException) as e:
        require_shop_open(role="user")
    assert e.value.status_code == 403 and e.value.detail == CLOSED_DETAIL


def test_admin_always_passes(monkeypatch):
    monkeypatch.delenv("SHOP_OPEN", raising=False)
    assert require_shop_open(role="admin") is None


def test_non_admin_passes_when_open(monkeypatch):
    monkeypatch.setenv("SHOP_OPEN", "true")
    assert require_shop_open(role="user") is None


GATED = {
    ("GET", "/products"), ("GET", "/products/{product_id}"), ("GET", "/products_search"), ("POST", "/orders"),
}


def test_the_shop_routes_carry_the_gate():
    carried = {
        (m, r.path)
        for r in app_module.app.routes if isinstance(r, APIRoute)
        for m in r.methods
        if any(d.dependency is require_shop_open for d in r.dependencies)
    }
    assert carried == GATED
