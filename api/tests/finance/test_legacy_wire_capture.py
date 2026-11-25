"""The golden fixtures of the old event routes are what the current code answers (see legacy_wire_capture.py).

This test lives only as long as the old services do (it is deleted with them); the fixtures stay until R4 and are
what the legacy adapters are checked against."""
import json
import os

import pytest

from tests.finance.legacy_wire_capture import FIXTURES, capture, dumps


@pytest.fixture
def captured(finance_db, monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("LINEUP_MIRROR", raising=False)
    return capture(finance_db)


def test_golden_fixtures_match_the_current_old_routes(captured):
    if os.environ.get("UPDATE_LEGACY_WIRE") == "1":
        FIXTURES.mkdir(parents=True, exist_ok=True)
        for name, content in captured.items():
            (FIXTURES / name).write_text(dumps(content), encoding="utf-8")
    for name, content in captured.items():
        stored = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        assert stored == json.loads(dumps(content)), name


def test_the_flow_covers_every_old_route_and_both_pairings(captured):
    steps = captured["flow.json"]["steps"]
    routes = {(s["request"]["method"], s["request"]["path"].split("/")[1]) for s in steps}
    assert {("GET", "calendar"), ("POST", "calendar"), ("PUT", "calendar"), ("DELETE", "calendar"),
            ("GET", "tours"), ("POST", "tours"), ("PUT", "tours"), ("PATCH", "tours"), ("DELETE", "tours"),
            ("GET", "club-tournaments"), ("POST", "club-tournaments"), ("PUT", "club-tournaments"),
            ("PATCH", "club-tournaments"), ("DELETE", "club-tournaments")} <= routes
    sources = captured["stored_sources.json"]
    paired = [c for c in sources["calendar"] if c.get("tour_id") and c.get("club_match_id")]
    assert len(paired) == 1  # a calendar event paired to a tour and a match
    assert any(not t.get("calendar_event_id") for t in sources["tour"])  # a detail-only tour
    assert any(not m.get("calendar_event_id") for m in sources["club_match"])  # a match-only match
    assert all(s["status"] < 500 for s in steps)
