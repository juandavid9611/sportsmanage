"""GET /calendar is compared with the workspace's Events (fields next-events reads). Served data never changes."""
from decimal import Decimal
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.calendar_events_shadow import CalendarEventsShadow
from services.event_reads import EventReads
from tests.test_event_reads import Clock

ACC = "acc1"
START_MS = 1764000000000  # 2025-11-24T16:00:00Z


def cal_item(**over):
    base = {"id": "c1", "title": "vs Rojos", "start": Decimal(START_MS), "location": "Cancha 1",
            "description": "Traer peto", "color": "#00AB55", "participants": {"u1": "Ana"}, "group": "ws1"}
    base.update(over)
    return base


def an_event(**over):
    base = {"id": "t1", "account_id": ACC, "calendar_event_id": "c1", "title": "vs Rojos",
            "start_at": "2025-11-24T16:00:00+00:00", "location": "Cancha 1", "description": "Traer peto",
            "color": "#00AB55", "participants": {"u1": "Ana"}, "workspace_id": "ws1"}
    base.update(over)
    return base


class FakeRepo:
    def __init__(self, events, fail=False):
        self.events, self.fail, self.calls = events, fail, 0

    def list_by_workspace(self, workspace_id, account_id):
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        return [e for e in self.events if e["workspace_id"] == workspace_id and e["account_id"] == account_id]


def shadow(events, mode="on", fail=False):
    clock, alerts = Clock(), []
    reads = EventReads(mode=lambda: "on", alert=lambda **kw: alerts.append(kw), clock=clock)
    repo = FakeRepo(events, fail=fail)
    return CalendarEventsShadow(reads, repo, mode=lambda: mode), repo, clock, alerts


def test_matching_sources_do_not_alert():
    sh, repo, clock, alerts = shadow([an_event(), an_event(id="t2", calendar_event_id=None, title="tour only")])
    sh.check(ACC, "ws1", [cal_item()])
    assert repo.calls == 1 and alerts == []


def test_a_mismatch_seen_twice_alerts_with_field_names_only():
    sh, _, clock, alerts = shadow([an_event(participants={})])
    sh.check(ACC, "ws1", [cal_item()])
    clock.now += 121
    sh.check(ACC, "ws1", [cal_item()])
    assert len(alerts) == 1 and alerts[0]["title"] == "Event read mismatch"
    assert alerts[0]["detail_fields"]["differing_fields"] == "participants"
    assert "Ana" not in repr(alerts[0])


def test_the_check_is_rate_limited_per_workspace():
    sh, repo, clock, _ = shadow([an_event()])
    sh.check(ACC, "ws1", [cal_item()])
    sh.check(ACC, "ws1", [cal_item()])
    assert repo.calls == 1


def test_off_no_workspace_or_a_failing_repo_never_raise_or_query():
    sh, repo, _, _ = shadow([an_event()], mode="off")
    sh.check(ACC, "ws1", [cal_item()])
    sh2, repo2, _, alerts = shadow([an_event()], fail=True)
    sh2.check(ACC, None, [cal_item()])
    sh2.check(ACC, "ws1", [cal_item()])
    assert repo.calls == 0 and repo2.calls == 1 and alerts[0]["title"] == "Event read failed"


class RecordingShadow:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def check(self, account_id, workspace_id, items):
        self.calls.append((account_id, workspace_id, [dict(i) for i in items]))
        if self.fail:
            raise RuntimeError("must not escape")


class FakeCalendar:
    def list_calendar_events(self, account_id, group=None):
        return [{"id": "c1", "title": "vs Rojos", "start": 1}]


def client(shadow_dep):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import calendar
    app = FastAPI()
    app.include_router(calendar.router)
    app.dependency_overrides[di.get_calendar_service] = lambda: FakeCalendar()
    app.dependency_overrides[di.get_calendar_events_shadow] = lambda: shadow_dep
    app.dependency_overrides[auth.get_account_id] = lambda: ACC
    app.dependency_overrides[auth.get_account_role] = lambda: "user"
    return TestClient(app)


def test_get_calendar_feeds_the_shadow_and_serves_the_same_items():
    rec = RecordingShadow()
    res = client(rec).get("/calendar", params={"workspace_id": "ws1"})
    assert res.json() == [{"id": "c1", "title": "vs Rojos", "start": 1}]
    assert rec.calls == [(ACC, "ws1", [{"id": "c1", "title": "vs Rojos", "start": 1}])]


def test_get_calendar_without_a_shadow_is_unchanged():
    assert client(None).get("/calendar", params={"workspace_id": "ws1"}).json()[0]["id"] == "c1"


def test_shadow_state_is_bounded_when_workspace_ids_vary():
    sh, repo, clock, _ = shadow([an_event()])
    for i in range(1105):
        sh.check(ACC, f"ws-{i}", [cal_item()])
    reads = sh._reads
    assert len(reads._last_check) <= 1001 and len(reads._suspect) <= 1001 and len(reads._last_alert) <= 1001
