"""plan_repair: the pure planning behind `migrations/reconcile_participation.py --repair`."""
from core.participation import compare, plan_repair

NOW = "2026-01-01T00:00:00+00:00"


def _tour(tid, bookers, account="acc1"):
    return {"id": tid, "account_id": account, "bookers": bookers}


def _row(pid, account="acc1", **core):
    base = {"attended": False, "late": False, "yellow_card": False, "red_card": False, "mvp": False,
            "goals": 0, "assists": 0}
    return {"id": pid, "account_id": account, **base, **core}


def test_plan_repair_upserts_missing_and_different_and_deletes_extra():
    tours = [_tour("t1", {"u1": {"approved": True, "goals": 2}, "u2": {}, "u3": "bad"})]
    participations = [
        _row("t1#u1", attended=True, goals=1),  # different
        _row("t1#gone", account="acc9"),  # extra, account from the stored row
    ]
    upserts, deletes = plan_repair(tours, participations, NOW)
    assert {u["id"] for u in upserts} == {"t1#u1", "t1#u2"}
    by_id = {u["id"]: u for u in upserts}
    assert by_id["t1#u1"]["goals"] == 2 and by_id["t1#u1"]["attended"] is True
    assert by_id["t1#u1"]["account_id"] == "acc1" and by_id["t1#u1"]["created_at"] == NOW
    assert deletes == [("t1#gone", "acc9")]


def test_plan_repair_is_empty_when_in_sync_and_skips_malformed():
    tours = [_tour("t1", {"u1": {}, "u2": "bad"})]
    participations = [_row("t1#u1")]
    assert compare(tours, participations) == {"missing": [], "extra": [], "different": []}
    assert plan_repair(tours, participations, NOW) == ([], [])
