"""plan_repair: the pure planning behind `migrations/reconcile_participation.py --repair`."""
from core.participation_legacy import compare, plan_repair

NOW = "2026-01-01T00:00:00+00:00"


def _event(tid, bookers, account="acc1"):
    return {"id": tid, "account_id": account, "bookers": bookers}


def _row(pid, account="acc1", **core):
    base = {"attended": False, "late": False, "yellow_card": False, "red_card": False, "mvp": False,
            "goals": 0, "assists": 0}
    return {"id": pid, "account_id": account, **base, **core}


def test_plan_repair_upserts_missing_and_different_and_deletes_extra():
    events = [_event("t1", {"u1": {"approved": True, "goals": 2}, "u2": {}, "u3": "bad"})]
    participations = [
        _row("t1#u1", attended=True, goals=1),  # different
        _row("t1#gone", account="acc9"),  # extra, account from the stored row
    ]
    upserts, deletes = plan_repair(events, participations, NOW)
    assert {u["id"] for u in upserts} == {"t1#u1", "t1#u2"}
    by_id = {u["id"]: u for u in upserts}
    assert by_id["t1#u1"]["goals"] == 2 and by_id["t1#u1"]["attended"] is True
    assert by_id["t1#u1"]["account_id"] == "acc1" and by_id["t1#u1"]["created_at"] == NOW
    assert deletes == [("t1#gone", "acc9")]


def test_plan_repair_is_empty_when_in_sync_and_skips_malformed():
    events = [_event("t1", {"u1": {}, "u2": "bad"})]
    participations = [_row("t1#u1")]
    assert compare(events, participations) == {"missing": [], "extra": [], "different": []}
    assert plan_repair(events, participations, NOW) == ([], [])


from core.participation_legacy import delete_still_valid, fresh_upsert, same_environment  # noqa: E402


def test_fresh_upsert_uses_fresh_values():
    event = _event("t1", {"u1": {"approved": True, "goals": 3, "name": "Ana"}})
    item = fresh_upsert(event, "u1", NOW)
    assert item["id"] == "t1#u1" and item["goals"] == 3 and item["attended"] is True
    assert item["name"] == "Ana" and item["account_id"] == "acc1"


def test_fresh_upsert_skips_when_event_or_booker_gone_or_malformed():
    assert fresh_upsert(None, "u1", NOW) is None
    assert fresh_upsert(_event("t1", {"u2": {}}), "u1", NOW) is None
    assert fresh_upsert(_event("t1", {"u1": "bad"}), "u1", NOW) is None
    assert fresh_upsert({"id": "t1", "account_id": "acc1"}, "u1", NOW) is None


def test_delete_still_valid_only_when_booker_is_a_dict():
    assert delete_still_valid(_event("t1", {"u1": {}}), "u1") is True
    assert delete_still_valid(None, "u1") is False
    assert delete_still_valid(_event("t1", {"u2": {}}), "u1") is False
    assert delete_still_valid(_event("t1", {"u1": "bad"}), "u1") is False


def test_same_environment():
    assert same_environment("JmanageInfraStack-dev-Event", "JmanageInfraStack-dev-Participation") is True
    assert same_environment("JmanageInfraStack-Event", "JmanageInfraStack-Participation") is True
    assert same_environment("JmanageInfraStack-dev-Event", "JmanageInfraStack-Participation") is False
    assert same_environment("JmanageInfraStack-Event", "JmanageInfraStack-dev-Participation") is False
