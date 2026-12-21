"""The seed script: four partners, idempotent by name, never on production."""

import pytest

from migrations import seed_partners
from tests.partners.support import CLUB, make_world


def test_plan_has_the_four_partners_and_skips_existing_names():
    assert [p["name"] for p in seed_partners.plan(set())] == ["La Oficina", "FL Shop 10", "Vass Red", "Elite Motion Lab"]
    assert [p["type"] for p in seed_partners.SEED_PARTNERS].count("salud") == 1
    assert [p["name"] for p in seed_partners.plan({"vass red", "la oficina"})] == ["FL Shop 10", "Elite Motion Lab"]


def test_seeding_twice_creates_each_partner_once(finance_db):
    world = make_world()
    for _ in range(2):
        existing = {p["name"].lower() for p in world.svc.list_for_account(CLUB)}
        for partner in seed_partners.plan(existing):
            world.svc.create(CLUB, partner, actor_id="seed")
    names = sorted(p["name"] for p in world.svc.list_for_account(CLUB))
    assert names == ["Elite Motion Lab", "FL Shop 10", "La Oficina", "Vass Red"]


@pytest.mark.parametrize("env", [{"ENV": "prod"}, {"PARTNER_TABLE_NAME": "Partner-prod-123"}])
def test_refuses_production(monkeypatch, env):
    for name in ("PARTNER_TABLE_NAME", "PARTNER_LINK_TABLE_NAME", "PARTNER_USER_TABLE_NAME"):
        monkeypatch.setenv(name, f"{name}-dev")
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(SystemExit):
        seed_partners.refuse_production()
