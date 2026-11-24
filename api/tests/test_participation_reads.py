from decimal import Decimal

import pytest

from core.participation import from_booker
from services.participation_reads import ParticipationReads, canonical, reads_mode

NOW = "2026-11-24T10:00:00"


class Repo:
    def __init__(self, rows=None, fail=False):
        self.rows, self.fail, self.calls = rows or [], fail, 0

    def list_by_account(self, account_id):
        self.calls += 1
        if self.fail:
            raise RuntimeError("dynamo down")
        return list(self.rows)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def total_goals(tours):
    return sum(int(b.get("goals") or 0) for t in tours for b in t["bookers"].values())


def tours(goals):
    return [{"id": "tour_1", "bookers": {"u1": {"id": "u1", "goals": goals}}}]


def rows(goals):
    return [from_booker({"id": "tour_1", "account_id": "acc1"}, "u1", {"name": "Ana", "goals": goals}, NOW)]


def make(mode, repo, clock=None, alerts=None):
    alerts = alerts if alerts is not None else []
    return ParticipationReads(repo, mode=lambda: mode, alert=lambda **kw: alerts.append(kw),
                              clock=clock or Clock()), alerts


def test_mode_defaults_to_shadow_and_ignores_garbage(monkeypatch):
    monkeypatch.delenv("PARTICIPATION_READS", raising=False)
    assert reads_mode() == "shadow"
    for raw, expected in (("OFF", "off"), (" on ", "on"), ("shadow", "shadow"), ("nonsense", "shadow"), ("", "shadow")):
        monkeypatch.setenv("PARTICIPATION_READS", raw)
        assert reads_mode() == expected


def test_canonical_ignores_list_order_and_decimal_type():
    assert canonical([{"a": Decimal("2")}, {"a": 1}]) == canonical([{"a": 1}, {"a": 2}])
    assert canonical([{"a": 1}]) != canonical([{"a": 2}])
    assert canonical({"x": [3, 1, 2]}) == canonical({"x": [1, 2, 3]})


def test_off_never_touches_the_repo():
    repo = Repo(fail=True)
    reads, alerts = make("off", repo)
    assert reads.read("t", "acc1", tours(5), total_goals) == 5
    assert repo.calls == 0 and alerts == []


def test_on_serves_participation_even_when_bookers_differ():
    reads, _ = make("on", Repo(rows(9)))
    assert reads.read("t", "acc1", tours(5), total_goals) == 9


def test_on_falls_back_to_bookers_and_alerts_when_the_repo_fails():
    reads, alerts = make("on", Repo(fail=True))
    assert reads.read("t", "acc1", tours(5), total_goals) == 5
    assert len(alerts) == 1 and alerts[0]["level"] == "error"


def test_shadow_serves_bookers_even_when_participation_differs():
    reads, _ = make("shadow", Repo(rows(9)))
    assert reads.read("t", "acc1", tours(5), total_goals) == 5


def test_shadow_does_not_alert_when_both_agree():
    reads, alerts = make("shadow", Repo(rows(5)))
    assert reads.read("t", "acc1", tours(5), total_goals) == 5
    assert alerts == []


def test_a_single_mismatch_does_not_alert_but_a_confirmed_one_does_once():
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(9)), clock)
    reads.read("t", "acc1", tours(5), total_goals)
    assert alerts == []                       # first mismatch: maybe the index is still catching up
    reads.read("t", "acc1", tours(5), total_goals)
    assert alerts == []                       # inside the 120 s throttle: no new comparison
    clock.now += 121
    reads.read("t", "acc1", tours(5), total_goals)
    assert len(alerts) == 1                   # confirmed by the second comparison
    assert alerts[0]["level"] == "warning" and alerts[0]["suppress_sec"] == 3600
    assert alerts[0]["detail_fields"]["label"] == "t" and alerts[0]["detail_fields"]["account_id"] == "acc1"


def test_a_mismatch_that_clears_resets_the_suspicion():
    clock = Clock()
    repo = Repo(rows(9))
    reads, alerts = make("shadow", repo, clock)
    reads.read("t", "acc1", tours(5), total_goals)       # mismatch (suspect)
    repo.rows = rows(5)
    clock.now += 121
    reads.read("t", "acc1", tours(5), total_goals)       # agrees: suspicion cleared
    repo.rows = rows(9)
    clock.now += 121
    reads.read("t", "acc1", tours(5), total_goals)       # mismatch again: only a first one
    assert alerts == []


def test_shadow_throttles_the_comparison_per_label_and_account():
    clock = Clock()
    repo = Repo(rows(5))
    reads, _ = make("shadow", repo, clock)
    reads.read("t", "acc1", tours(5), total_goals)
    reads.read("t", "acc1", tours(5), total_goals)
    assert repo.calls == 1
    reads.read("other", "acc1", tours(5), total_goals)
    reads.read("t", "acc2", tours(5), total_goals)
    assert repo.calls == 3


def test_shadow_failure_never_changes_the_result_and_alerts():
    reads, alerts = make("shadow", Repo(fail=True))
    assert reads.read("t", "acc1", tours(5), total_goals) == 5
    assert len(alerts) == 1


def test_a_failing_alert_never_raises():
    def broken(**kw):
        raise RuntimeError("slack down")
    reads = ParticipationReads(Repo(fail=True), mode=lambda: "shadow", alert=broken, clock=Clock())
    assert reads.read("t", "acc1", tours(5), total_goals) == 5


def test_alert_details_carry_no_player_names():
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(9)), clock)
    for _ in range(2):
        reads.read("t", "acc1", [{"id": "tour_1", "bookers": {"u1": {"id": "u1", "name": "SECRET NAME", "goals": 5}}}],
                   lambda ts: [{"name": b.get("name"), "g": b.get("goals")} for t in ts for b in t["bookers"].values()])
        clock.now += 121
    assert alerts and "SECRET NAME" not in str(alerts) and "Ana" not in str(alerts)
