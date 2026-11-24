from datetime import datetime, timezone

import pytest

from services.event_reads import EventReads, event_reads_mode, projection, tour_view, tour_views
from services.insights_service import InsightsService
from tests.test_insights_service import FakeMemberships, FakeParticipations, FakeTours, FakeUsers, USERS, membership, row

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
START_MS = int(datetime(2026, 11, 20, 15, 0, tzinfo=timezone.utc).timestamp() * 1000)


def a_tour(tid="t1", kind="match", group="ws1", start=START_MS, scores=None):
    return {"id": tid, "eventType": kind, "group": group, "available": {"startDate": start},
            "scores": scores if scores is not None else {"home": 1, "away": 0}, "images": ["x"], "bookers": {}}


def an_event(eid="t1", kind="match", group="ws1", start="2026-11-20T15:00:00+00:00", **over):
    base = {"id": eid, "tour_id": eid, "account_id": "acc1", "type": kind, "workspace_id": group, "start_at": start,
            "scores": {"home": 1, "away": 0}, "title": "vs Rojos"}
    base.update(over)
    return base


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def reads(mode, clock=None, alerts=None):
    alerts = alerts if alerts is not None else []
    return EventReads(mode=lambda: mode, alert=lambda **kw: alerts.append(kw), clock=clock or Clock()), alerts


def identity(tours):
    return tours


def test_mode_parsing(monkeypatch):
    for raw, expected in (("off", "off"), ("ON", "on"), (" shadow ", "shadow"), ("", "shadow"), ("x", "shadow")):
        monkeypatch.setenv("EVENT_READS", raw)
        assert event_reads_mode() == expected
    monkeypatch.delenv("EVENT_READS")
    assert event_reads_mode() == "shadow"


def test_tour_view_and_projection_line_up_with_a_tour():
    assert projection([tour_view(an_event())]) == projection([a_tour()]) == [
        {"id": "t1", "kind": "match", "group": "ws1", "start": "2026-11-20T15:00:00+00:00", "home": 1, "away": 0}]


def test_only_tour_backed_events_are_served():
    events = [an_event(), {"id": "cm_m1", "type": "match", "club_match_id": "m1"}, {"id": "cal_c1", "type": "other"}]
    assert [v["id"] for v in tour_views(events)] == ["t1"]


def test_off_never_loads_events():
    svc, _ = reads("off")
    out = svc.read("l", "acc1", load_tours=lambda: [a_tour()], load_events=pytest.fail, compute=identity)
    assert [t["id"] for t in out] == ["t1"]


def test_on_serves_the_events_and_never_loads_tours():
    svc, _ = reads("on")
    out = svc.read("l", "acc1", load_tours=pytest.fail, load_events=lambda: [an_event(title="X")], compute=identity)
    assert out == [tour_view(an_event(title="X"))]


def test_on_falls_back_to_tours_and_alerts_when_events_fail():
    svc, alerts = reads("on")

    def boom():
        raise RuntimeError("ddb down")
    out = svc.read("l", "acc1", load_tours=lambda: [a_tour()], load_events=boom, compute=identity)
    assert out[0]["images"] == ["x"]
    assert alerts[0]["title"] == "Event read failed" and alerts[0]["detail_fields"]["error_type"] == "RuntimeError"


def test_shadow_serves_tours_and_alerts_only_on_a_confirmed_mismatch():
    clock = Clock()
    svc, alerts = reads("shadow", clock)
    differ = dict(load_tours=lambda: [a_tour()], load_events=lambda: [an_event(scores={"home": 5, "away": 0})],
                  compute=identity)
    assert svc.read("l", "acc1", **differ)[0]["images"] == ["x"]
    assert alerts == []                      # first sighting
    clock.now += 60
    svc.read("l", "acc1", **differ)
    assert alerts == []                      # throttled: no second check within 120 s
    clock.now += 120
    svc.read("l", "acc1", **differ)
    assert len(alerts) == 1 and alerts[0]["title"] == "Event read mismatch"
    assert alerts[0]["detail_fields"]["differing_items"] == 2 and "home" in alerts[0]["detail_fields"]["differing_fields"]


def test_shadow_match_is_quiet_and_ignores_fields_the_reader_does_not_use():
    svc, alerts = reads("shadow")
    svc.read("l", "acc1", load_tours=lambda: [a_tour()], load_events=lambda: [an_event(title="Other title")],
             compute=identity)
    assert alerts == []


def test_shadow_failure_never_breaks_the_request():
    svc, alerts = reads("shadow")

    def boom():
        raise RuntimeError("ddb down")
    assert svc.read("l", "acc1", load_tours=lambda: [a_tour()], load_events=boom, compute=identity)[0]["id"] == "t1"
    assert alerts[0]["title"] == "Event read failed"


# ── InsightsService wiring ───────────────────────────────────────────

class FakeEventRepo:
    def __init__(self, events):
        self.events, self.calls = events, []

    def list_by_account_window(self, account_id, since, until):
        self.calls.append((account_id, since, until))
        return self.events


def insights(mode, tours, events):
    repo = FakeEventRepo(events)
    svc = InsightsService(FakeTours(tours), FakeParticipations([row("t1", "u1", goals=2)]), FakeUsers(USERS),
                          FakeMemberships([membership("admin")]), clock=lambda: NOW,
                          event_reads=reads(mode)[0], event_repo=repo)
    return svc, repo


def team_record(out):
    return next(c for c in out["cards"] if c["id"] == "team_record")["stats"]


def test_insights_on_reads_the_event_window():
    svc, repo = insights("on", tours=[], events=[an_event(scores={"home": 3, "away": 1})])
    out = svc.get("competitive", user_id="admin", account_id="acc1")
    assert team_record(out)["wins"] == 1 and team_record(out)["goalsFor"] == 3
    assert repo.calls == [("acc1", "2026-08-26T12:00:00+00:00", "2026-11-24T12:00:01+00:00")]


def test_insights_shadow_serves_the_tours():
    svc, _ = insights("shadow", tours=[a_tour(scores={"home": 0, "away": 2})], events=[an_event()])
    assert team_record(svc.get("competitive", user_id="admin", account_id="acc1"))["losses"] == 1


def test_insights_without_event_reads_behave_as_before():
    svc = InsightsService(FakeTours([a_tour()]), FakeParticipations([]), FakeUsers(USERS),
                          FakeMemberships([membership("admin")]), clock=lambda: NOW)
    assert team_record(svc.get("competitive", user_id="admin", account_id="acc1"))["played"] == 1


def insights_for(role, events, ws="ws1"):
    svc = InsightsService(FakeTours([]), FakeParticipations([row("t1", "u1", goals=2)]), FakeUsers(USERS),
                          FakeMemberships([membership(role, ws)]), clock=lambda: NOW,
                          event_reads=reads("on")[0], event_repo=FakeEventRepo(events))
    return svc


@pytest.mark.parametrize("role", ["coach", "user"])
def test_insights_on_scope_excludes_events_of_other_workspaces(role):
    events = [an_event("t1", group="ws1"), an_event("t2", group="ws2", scores={"home": 9, "away": 0})]
    out = insights_for(role, events).get("competitive", user_id="u1", account_id="acc1")
    if role == "coach":
        assert team_record(out)["played"] == 1 and team_record(out)["goalsFor"] == 1
    else:
        assert out["cards"][0]["stats"]["matchesTotal"] == 1


def test_insights_on_drops_events_outside_the_window():
    events = [an_event("t1"), an_event("t2", start="2026-12-01T15:00:00+00:00"),
              an_event("t3", start="2026-08-01T15:00:00+00:00")]
    out = insights_for("admin", events).get("competitive", user_id="admin", account_id="acc1")
    assert team_record(out)["played"] == 1
