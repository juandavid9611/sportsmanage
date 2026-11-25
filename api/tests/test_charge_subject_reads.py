import pytest

from services.charge_subject_reads import ChargeSubjectReads, reads_mode

A, B = {"id": "a"}, {"id": "b"}


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def env(monkeypatch):
    alerts, clock = [], Clock()
    reads = ChargeSubjectReads(clock=clock, alert=lambda title, fields, stack, **kw: alerts.append((title, fields)))
    return reads, alerts, clock, monkeypatch


def boom():
    raise RuntimeError("index missing")


def test_mode_parsing(monkeypatch):
    monkeypatch.delenv("CHARGE_SUBJECT_READS", raising=False)
    assert reads_mode() == "on"
    for raw, mode in (("OFF", "off"), (" on ", "on"), ("shadow", "shadow"), ("bogus", "on"), ("", "on")):
        monkeypatch.setenv("CHARGE_SUBJECT_READS", raw)
        assert reads_mode() == mode


def test_off_never_calls_the_subject_path(env):
    reads, alerts, _, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "off")
    assert reads.read("ft", "acc1", "t1", lambda: [A], boom) == [A] and alerts == []


def test_shadow_serves_legacy_and_alerts_only_on_a_confirmed_mismatch(env):
    reads, alerts, clock, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "shadow")
    assert reads.read("ft", "acc1", "t1", lambda: [A, B], lambda: [B, A]) == [A, B]
    assert reads.read("ft", "acc1", "t1", lambda: [A, B], lambda: [A]) == [A, B]  # throttled: not even compared
    clock.t = 200  # a comparison is allowed after the 120 s throttle
    assert reads.read("ft", "acc1", "t1", lambda: [A, B], lambda: [A]) == [A, B]  # first mismatch: suspect only
    assert alerts == []
    clock.t = 400
    reads.read("ft", "acc1", "t1", lambda: [A, B], lambda: [A])
    assert len(alerts) == 1 and "acc1" in str(alerts[0][1])
    assert set(alerts[0][1]) == {"label", "account_id", "legacy_rows", "subject_rows", "differing"}


def test_shadow_survives_a_failing_subject_path(env):
    reads, alerts, _, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "shadow")
    assert reads.read("ft", "acc1", "t1", lambda: [A], boom) == [A]
    assert len(alerts) == 1


def test_on_serves_subject_and_falls_back(env):
    reads, alerts, _, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "on")
    assert reads.read("ft", "acc1", "t1", lambda: [A], lambda: [B]) == [B]
    assert reads.read("ft", "acc1", "t1", lambda: [A], boom) == [A] and len(alerts) == 1


def test_drift_on_one_subject_is_not_cleared_by_a_match_on_another(env):
    reads, alerts, clock, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "shadow")
    reads.read("ft", "acc1", "x", lambda: [A, B], lambda: [A])  # X drifts: suspect
    clock.t = 200
    reads.read("ft", "acc1", "y", lambda: [A], lambda: [A])  # Y matches
    reads.read("ft", "acc1", "x", lambda: [A, B], lambda: [A])  # X still drifts: confirmed
    assert len(alerts) == 1


def test_a_match_clears_the_suspect_state(env):
    reads, alerts, clock, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "shadow")
    reads.read("ft", "acc1", "t1", lambda: [A, B], lambda: [A])  # suspect
    clock.t = 200
    reads.read("ft", "acc1", "t1", lambda: [A], lambda: [A])  # match clears
    clock.t = 400
    reads.read("ft", "acc1", "t1", lambda: [A, B], lambda: [A])  # suspect again, no alert
    assert alerts == []


def test_a_throttled_call_never_invokes_the_subject_path(env):
    reads, alerts, _, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "shadow")
    reads.read("ft", "acc1", "t1", lambda: [A], lambda: [A])
    assert reads.read("ft", "acc1", "t1", lambda: [A], boom) == [A] and alerts == []


def _raising_alert(*a, **k):
    raise RuntimeError("slack down")


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_a_raising_alert_never_reaches_the_request(monkeypatch, mode):
    monkeypatch.setenv("CHARGE_SUBJECT_READS", mode)
    reads = ChargeSubjectReads(clock=Clock(), alert=_raising_alert)
    assert reads.read("ft", "acc1", "t1", lambda: [A], boom) == [A]
    other = ChargeSubjectReads(clock=Clock(), alert=_raising_alert)
    for _ in range(2):  # a confirmed mismatch tries to alert too
        other._last_compare.clear()
        other.read("ft", "acc1", "t1", lambda: [A, B], lambda: [A] if mode == "shadow" else [B])


def test_shadow_passes_a_legacy_exception_through(env):
    reads, _, _, mp = env
    mp.setenv("CHARGE_SUBJECT_READS", "shadow")
    with pytest.raises(RuntimeError, match="index missing"):
        reads.read("ft", "acc1", "t1", boom, lambda: [A])
