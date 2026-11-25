from services.participation_sync import ParticipationSync

NOW = "2026-11-24T10:00:00"


class RecordingRepo:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def upsert(self, item):
        if self.fail:
            raise RuntimeError("dynamo is down")
        self.calls.append(("upsert", item["id"], {k: item[k] for k in ("attended", "goals", "late")}))

    def delete(self, pid, account_id):
        self.calls.append(("delete", pid, account_id))

    def delete_by_event(self, event_id, account_id):
        self.calls.append(("delete_by_event", event_id, account_id))
        return 0


def event(bookers, **extra):
    return {"id": "event_1", "account_id": "acc1", "calendar_event_id": "cal_1", "bookers": bookers, **extra}


def b(user_id="u1", **kw):
    base = {"id": user_id, "name": "N", "approved": True, "goals": 0, "late": False}
    base.update(kw)
    return base


def make(repo=None, alerts=None):
    repo = repo or RecordingRepo()
    alerts = alerts if alerts is not None else []
    return ParticipationSync(repo, alert=lambda **kw: alerts.append(kw), clock=lambda: NOW), repo, alerts


def test_a_new_event_mirrors_every_booker():
    sync, repo, _ = make()
    sync.sync(None, event({"u1": b("u1"), "u2": b("u2")}))
    assert [c[:2] for c in repo.calls] == [("upsert", "event_1#u1"), ("upsert", "event_1#u2")]


def test_only_changed_bookers_are_written():
    sync, repo, _ = make()
    sync.sync(event({"u1": b("u1"), "u2": b("u2")}), event({"u1": b("u1", goals=2), "u2": b("u2")}))
    assert repo.calls == [("upsert", "event_1#u1", {"attended": True, "goals": 2, "late": False})]


def test_an_update_that_does_not_touch_bookers_writes_nothing():
    sync, repo, _ = make()
    sync.sync(event({"u1": b("u1")}, event_name="A"), event({"u1": b("u1")}, event_name="B"))
    assert repo.calls == []


def test_a_removed_booker_deletes_its_participation():
    sync, repo, _ = make()
    sync.sync(event({"u1": b("u1"), "u2": b("u2")}), event({"u1": b("u1")}))
    assert repo.calls == [("delete", "event_1#u2", "acc1")]


def test_deleting_the_event_deletes_every_participation_of_the_event():
    sync, repo, _ = make()
    sync.sync(event({"u1": b("u1")}), None)
    assert repo.calls == [("delete_by_event", "event_1", "acc1")]


def test_nothing_to_sync_when_both_are_none():
    sync, repo, _ = make()
    sync.sync(None, None)
    assert repo.calls == []


def test_a_failing_write_never_raises_and_alerts():
    sync, repo, alerts = make(RecordingRepo(fail=True))
    sync.sync(None, event({"u1": b("u1")}))  # must not raise
    assert len(alerts) == 1
    assert alerts[0]["title"] == "Participation sync failed"
    assert alerts[0]["detail_fields"]["event_id"] == "event_1"
    assert alerts[0]["level"] == "error"
    assert alerts[0]["suppress_sec"] == 900


def test_a_failing_alert_never_raises_either():
    repo = RecordingRepo(fail=True)

    def broken_alert(**kw):
        raise RuntimeError("slack is down")

    ParticipationSync(repo, alert=broken_alert, clock=lambda: NOW).sync(None, event({"u1": b("u1")}))


def test_a_malformed_booker_is_skipped_not_fatal():
    sync, repo, alerts = make()
    sync.sync(None, event({"u1": "garbage", "u2": b("u2")}))
    assert [c[1] for c in repo.calls] == ["event_1#u2"]
    assert alerts == []


def test_a_malformed_booker_is_skipped_with_a_warning(caplog):
    sync, repo, alerts = make()
    with caplog.at_level("WARNING"):
        sync.sync(None, event({"u1": b("u1"), "u2": "garbage"}))
    assert [c[:2] for c in repo.calls] == [("upsert", "event_1#u1")]
    assert alerts == []
    messages = [r.getMessage() for r in caplog.records]
    assert any("event_1" in m and "u2" in m for m in messages)
