from decimal import Decimal

import pytest

from core.participation_legacy import from_booker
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


def total_goals(events):
    return sum(int(b.get("goals") or 0) for t in events for b in t["bookers"].values())


def events(goals):
    return [{"id": "event_1", "bookers": {"u1": {"id": "u1", "goals": goals}}}]


def rows(goals):
    return [from_booker({"id": "event_1", "account_id": "acc1"}, "u1", {"name": "Ana", "goals": goals}, NOW)]


def make(mode, repo, clock=None, alerts=None):
    alerts = alerts if alerts is not None else []
    return ParticipationReads(repo, mode=lambda: mode, alert=lambda **kw: alerts.append(kw),
                              clock=clock or Clock()), alerts


def test_mode_defaults_to_on_and_garbage_falls_back_to_on(monkeypatch):
    monkeypatch.delenv("PARTICIPATION_READS", raising=False)
    assert reads_mode() == "on"
    for raw, expected in (("OFF", "off"), (" on ", "on"), ("shadow", "shadow"), ("nonsense", "on"), ("", "on")):
        monkeypatch.setenv("PARTICIPATION_READS", raw)
        assert reads_mode() == expected


def test_canonical_ignores_list_order_and_decimal_type():
    assert canonical([{"a": Decimal("2")}, {"a": 1}]) == canonical([{"a": 1}, {"a": 2}])
    assert canonical([{"a": 1}]) != canonical([{"a": 2}])
    assert canonical({"x": [3, 1, 2]}) == canonical({"x": [1, 2, 3]})


def test_off_never_touches_the_repo():
    repo = Repo(fail=True)
    reads, alerts = make("off", repo)
    assert reads.read("t", "acc1", events(5), total_goals) == 5
    assert repo.calls == 0 and alerts == []


def test_on_serves_participation_even_when_bookers_differ():
    reads, _ = make("on", Repo(rows(9)))
    assert reads.read("t", "acc1", events(5), total_goals) == 9


def test_on_falls_back_to_bookers_and_alerts_when_the_repo_fails():
    reads, alerts = make("on", Repo(fail=True))
    assert reads.read("t", "acc1", events(5), total_goals) == 5
    assert len(alerts) == 1 and alerts[0]["level"] == "error"


def test_shadow_serves_bookers_even_when_participation_differs():
    reads, _ = make("shadow", Repo(rows(9)))
    assert reads.read("t", "acc1", events(5), total_goals) == 5


def test_shadow_does_not_alert_when_both_agree():
    reads, alerts = make("shadow", Repo(rows(5)))
    assert reads.read("t", "acc1", events(5), total_goals) == 5
    assert alerts == []


def test_a_single_mismatch_does_not_alert_but_a_confirmed_one_does_once():
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(9)), clock)
    reads.read("t", "acc1", events(5), total_goals)
    assert alerts == []                       # first mismatch: maybe the index is still catching up
    reads.read("t", "acc1", events(5), total_goals)
    assert alerts == []                       # inside the 120 s throttle: no new comparison
    clock.now += 121
    reads.read("t", "acc1", events(5), total_goals)
    assert len(alerts) == 1                   # confirmed by the second comparison
    assert alerts[0]["level"] == "warning" and alerts[0]["suppress_sec"] == 3600
    assert alerts[0]["detail_fields"]["label"] == "t" and alerts[0]["detail_fields"]["account_id"] == "acc1"


def test_a_mismatch_that_clears_resets_the_suspicion():
    clock = Clock()
    repo = Repo(rows(9))
    reads, alerts = make("shadow", repo, clock)
    reads.read("t", "acc1", events(5), total_goals)       # mismatch (suspect)
    repo.rows = rows(5)
    clock.now += 121
    reads.read("t", "acc1", events(5), total_goals)       # agrees: suspicion cleared
    repo.rows = rows(9)
    clock.now += 121
    reads.read("t", "acc1", events(5), total_goals)       # mismatch again: only a first one
    assert alerts == []


def test_shadow_throttles_the_comparison_per_label_and_account():
    clock = Clock()
    repo = Repo(rows(5))
    reads, _ = make("shadow", repo, clock)
    reads.read("t", "acc1", events(5), total_goals)
    reads.read("t", "acc1", events(5), total_goals)
    assert repo.calls == 1
    reads.read("other", "acc1", events(5), total_goals)
    reads.read("t", "acc2", events(5), total_goals)
    assert repo.calls == 3


def test_shadow_failure_never_changes_the_result_and_alerts():
    reads, alerts = make("shadow", Repo(fail=True))
    assert reads.read("t", "acc1", events(5), total_goals) == 5
    assert len(alerts) == 1


def test_a_failing_alert_never_raises():
    def broken(**kw):
        raise RuntimeError("slack down")
    reads = ParticipationReads(Repo(fail=True), mode=lambda: "shadow", alert=broken, clock=Clock())
    assert reads.read("t", "acc1", events(5), total_goals) == 5


def test_alert_details_carry_no_player_names():
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(9)), clock)
    for _ in range(2):
        reads.read("t", "acc1", [{"id": "event_1", "bookers": {"u1": {"id": "u1", "name": "SECRET NAME", "goals": 5}}}],
                   lambda ts: [{"name": b.get("name"), "g": b.get("goals")} for t in ts for b in t["bookers"].values()])
        clock.now += 121
    assert alerts and "SECRET NAME" not in str(alerts) and "Ana" not in str(alerts)


# ---- fix round 1 ----

def rows_n(n, goals=5):
    return [from_booker({"id": "event_1", "account_id": "acc1"}, f"u{i}", {"name": "Ana", "goals": goals}, NOW)
            for i in range(n)]


def count_bookers(events):
    return [uid for t in events for uid in t["bookers"]]


def test_canonical_is_total_and_distinguishes_types():
    assert canonical(Decimal("NaN")) == canonical(float("nan"))
    assert canonical([Decimal("NaN")]) == canonical([float("nan")])
    canonical(Decimal("Infinity"))
    canonical(Decimal("sNaN"))
    assert canonical(Decimal("Infinity")) != canonical(Decimal("-Infinity"))
    assert canonical(float("inf")) == canonical(Decimal("Infinity"))
    assert canonical(True) != canonical(1)
    assert canonical([True]) != canonical([1])
    assert canonical([1, 2]) != canonical((1, 2))
    assert canonical({1: "a"}) != canonical({"1": "a"})
    assert canonical(2.0) == canonical(Decimal("2")) == canonical(2)


def test_canonical_falls_back_to_repr_on_unexpected_types():
    class Weird:
        def __repr__(self):
            return "weird!"
    canonical({"k": [Weird(), {1, 2}]})  # must not raise


def test_primary_compute_failure_propagates_in_every_mode():
    def boom(events):
        raise ValueError("bad")
    for mode in ("off", "shadow", "on"):
        reads, _ = make(mode, Repo(rows(5)))
        with pytest.raises(ValueError):
            reads.read("t", "acc1", events(5), boom)


def test_shadow_returns_primary_when_canonical_raises(monkeypatch):
    import services.participation_reads as mod

    def explode(value):
        raise RuntimeError("cannot canonicalize")
    monkeypatch.setattr(mod, "canonical", explode)
    reads, alerts = make("shadow", Repo(rows(9)))
    assert reads.read("t", "acc1", events(5), total_goals) == 5
    assert len(alerts) == 1 and alerts[0]["level"] == "error"


def test_shadow_with_non_finite_values_never_raises_and_nan_agrees():
    reads, alerts = make("shadow", Repo(rows(5)))
    served = [Decimal("Infinity"), Decimal("sNaN")]
    assert reads.read("t", "acc1", events(5), lambda ts: served) is served
    assert alerts == []
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(5)), clock)
    for _ in range(3):
        reads.read("t", "acc1", events(5), lambda ts: float("nan"))
        clock.now += 121
    assert alerts == []


def test_mismatch_alerts_are_gated_per_label_and_account_for_an_hour():
    clock = Clock()
    repo = Repo(rows_n(2))
    reads, alerts = make("shadow", repo, clock)
    reads.read("t", "acc1", events(5), count_bookers)      # 1 vs 2: suspect
    clock.now += 121
    reads.read("t", "acc1", events(5), count_bookers)
    assert len(alerts) == 1
    repo.rows = rows_n(3)                                  # sizes changed: a different digest
    clock.now += 121
    reads.read("t", "acc1", events(5), count_bookers)
    clock.now += 121
    reads.read("t", "acc1", events(5), count_bookers)
    assert len(alerts) == 1
    clock.now += 3600
    reads.read("t", "acc1", events(5), count_bookers)      # suspicion expired: first sighting again
    clock.now += 121
    reads.read("t", "acc1", events(5), count_bookers)
    assert len(alerts) == 2


def test_many_accounts_each_alert_once():
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows_n(2)), clock)
    for _ in range(2):
        for acc in ("a1", "a2", "a3"):
            reads.read("t", acc, events(5), count_bookers)
        clock.now += 121
    assert sorted(a["detail_fields"]["account_id"] for a in alerts) == ["a1", "a2", "a3"]


def test_error_alerts_are_gated_for_fifteen_minutes():
    clock = Clock()
    reads, alerts = make("on", Repo(fail=True), clock)
    for _ in range(3):
        reads.read("t", "acc1", events(5), total_goals)
        clock.now += 100
    assert len(alerts) == 1
    clock.now += 900
    reads.read("t", "acc1", events(5), total_goals)
    assert len(alerts) == 2


def test_error_alert_carries_only_the_exception_type_and_no_stack():
    class LeakyRepo(Repo):
        def list_by_account(self, account_id):
            raise ValueError("SECRET NAME " + "x" * 500)
    reads, alerts = make("on", LeakyRepo())
    reads.read("t", "acc1", events(5), total_goals)
    a = alerts[0]
    assert a["stack"] == ""
    fields = a["detail_fields"]
    assert set(fields) == {"label", "account_id", "error_type"}
    assert fields["error_type"] == "ValueError"
    assert "SECRET" not in str(a)


def test_a_stale_suspicion_expires():
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(9)), clock)
    reads.read("t", "acc1", events(5), total_goals)       # suspect
    clock.now += 10 * 120 + 1
    reads.read("t", "acc1", events(5), total_goals)       # too old: first sighting again
    assert alerts == []
    clock.now += 121
    reads.read("t", "acc1", events(5), total_goals)
    assert len(alerts) == 1


def test_a_check_error_clears_the_suspicion():
    clock = Clock()
    repo = Repo(rows(9))
    reads, alerts = make("shadow", repo, clock)
    reads.read("t", "acc1", events(5), total_goals)       # suspect
    repo.fail = True
    clock.now += 121
    reads.read("t", "acc1", events(5), total_goals)       # error alert
    repo.fail = False
    clock.now += 121
    reads.read("t", "acc1", events(5), total_goals)       # mismatch: first sighting again
    assert len(alerts) == 1 and alerts[0]["level"] == "error"


# ---- final fix wave ----

import logging

from services.participation_reads import describe_difference


def _items(goals_b=2):
    return [{"id": "a", "goals": 1}, {"id": "b", "goals": goals_b}, {"id": "c", "goals": 3}]


def test_matching_shadow_check_logs_once_and_throttle_stays_quiet(caplog):
    caplog.set_level(logging.INFO)
    reads, _ = make("shadow", Repo(rows(5)))
    reads.read("t", "acc1", events(5), total_goals)
    reads.read("t", "acc1", events(5), total_goals)
    lines = [r.getMessage() for r in caplog.records if "participation read matches" in r.getMessage()]
    assert lines == ["participation read matches label=t account=acc1"]


def test_mismatch_does_not_log_matches(caplog):
    caplog.set_level(logging.INFO)
    reads, _ = make("shadow", Repo(rows(9)))
    reads.read("t", "acc1", events(5), total_goals)
    assert "participation read matches" not in caplog.text


def test_describe_difference_changed_field_in_one_of_three():
    d = describe_difference(_items(2), _items(7))
    assert d == {"differing_items": 2, "differing_fields": ["goals"]}


def test_describe_difference_item_only_on_one_side():
    d = describe_difference(_items(), _items()[:2])
    assert d == {"differing_items": 1, "differing_fields": []}


def test_describe_difference_workspace_shape_uses_user_id():
    a = [{"user": {"id": "u1"}, "goals": 1}]
    b = [{"user": {"id": "u1"}, "goals": 2}]
    assert describe_difference(a, b) == {"differing_items": 2, "differing_fields": ["goals"]}


def test_describe_difference_dicts():
    d = describe_difference({"x": 1, "y": 2, "z": 3}, {"x": 1, "y": 9, "z": 4})
    assert d == {"differing_items": 2, "differing_fields": ["y", "z"]}


def test_describe_difference_other_and_never_raises():
    assert describe_difference(1, 2) == {"differing_items": 1, "differing_fields": []}
    for a, b in ((None, None), (None, [1]), ([1, "x", None], {"a": 1}), ([{"id": 1}], [object()])):
        out = describe_difference(a, b)
        assert set(out) == {"differing_items", "differing_fields"}


def test_describe_difference_caps_field_names_at_ten():
    a = {f"k{i:02d}": 1 for i in range(15)}
    b = {f"k{i:02d}": 2 for i in range(15)}
    d = describe_difference(a, b)
    assert d["differing_items"] == 15 and len(d["differing_fields"]) == 10


def test_mismatch_alert_has_counts_and_field_names_but_no_values(caplog):
    caplog.set_level(logging.INFO)
    clock = Clock()
    reads, alerts = make("shadow", Repo(rows(9)), clock)
    compute = lambda ts: [{"id": b["id"], "secret": "SECRET-" + str(b.get("goals")), "name": b.get("name")}
                          for t in ts for b in t["bookers"].values()]
    src = [{"id": "event_1", "bookers": {"u1": {"id": "u1", "name": "SECRET NAME", "goals": 5}}}]
    for _ in range(2):
        reads.read("t", "acc1", src, compute)
        clock.now += 121
    detail = alerts[0]["detail_fields"]
    assert detail["differing_items"] == 2
    assert detail["differing_fields"] == "name,secret"
    assert detail["bookers_size"] == 1 and detail["participation_size"] == 1
    for text in (str(alerts), caplog.text):
        assert "SECRET" not in text and "Ana" not in text
    assert "name,secret" in caplog.text


def test_shadow_ignores_lineup_rows_and_counts_explicit_booker_rows():
    booker = {**rows(5)[0], "source": "booker"}
    lineup = {**from_booker({"id": "event_1", "account_id": "acc1"}, "u2", {"name": "Beto", "goals": 50}, NOW),
              "id": "lineup#m1#r1", "source": "lineup"}
    clock = Clock()
    reads, alerts = make("shadow", Repo([booker, lineup]), clock)
    assert reads.read("t", "acc1", events(5), total_goals) == 5
    clock.now += 121
    assert reads.read("t", "acc1", events(5), total_goals) == 5
    assert alerts == []
    on, _ = make("on", Repo([booker, lineup]))
    assert on.read("t", "acc1", events(5), total_goals) == 5
