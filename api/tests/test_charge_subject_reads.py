from services.charge_subject_reads import ChargeSubjectReads

A, B = {"id": "a"}, {"id": "b"}


def boom():
    raise RuntimeError("index missing")


def _reads(alerts):
    return ChargeSubjectReads(alert=lambda title, fields, stack, **kw: alerts.append((title, fields)))


def test_serves_the_subject_read_and_never_calls_the_fallback():
    alerts = []
    assert _reads(alerts).read("ft", "acc1", lambda: [B, A], boom) == [B, A] and alerts == []


def test_a_failing_subject_read_falls_back_and_alerts_without_row_data():
    alerts = []
    assert _reads(alerts).read("ft", "acc1", boom, lambda: [A]) == [A]
    assert len(alerts) == 1 and alerts[0][1] == {"label": "ft", "account_id": "acc1"}


def test_a_raising_alert_never_reaches_the_request():
    def raising_alert(*a, **k):
        raise RuntimeError("slack down")

    assert ChargeSubjectReads(alert=raising_alert).read("ft", "acc1", boom, lambda: [A]) == [A]
