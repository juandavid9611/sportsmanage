from services.event_sync import EventSync

NOW = "2026-11-24T10:00:00+00:00"


class FakeSources:
    def __init__(self, calendars=(), tours=(), matches=()):
        self.items = {("calendar", c["id"]): c for c in calendars}
        self.items.update({("tour", t["id"]): t for t in tours})
        self.items.update({("match", m["id"]): m for m in matches})
        self.reads = []

    def get(self, kind, item_id, account_id):
        self.reads.append((kind, item_id))
        item = self.items.get((kind, item_id))
        return item if item and item["account_id"] == account_id else None


class RecordingRepo:
    def __init__(self, fail=False):
        self.upserts, self.deletes, self.fail = [], [], fail

    def upsert(self, item):
        if self.fail:
            raise RuntimeError("dynamo is down")
        self.upserts.append(item)

    def delete(self, event_id, account_id):
        self.deletes.append((event_id, account_id))


def cal(**over):
    return {"id": "c1", "account_id": "acc1", "title": "vs Rojos", "category": "match", "event_start": 1764000000000,
            "user_group": "ws1", "tour_id": "t1", **over}


def tour(**over):
    return {"id": "t1", "account_id": "acc1", "event_type": "match", "calendar_event_id": "c1",
            "scores": {"home": 1, "away": 0}, **over}


def match(**over):
    return {"id": "m1", "account_id": "acc1", "workspace_id": "ws1", "tournament_id": "ct1", "date": "2025-11-24",
            "rival": "Rojos", "calendar_event_id": None, **over}


def make(sources, repo=None, alerts=None):
    repo = repo or RecordingRepo()
    alerts = alerts if alerts is not None else []
    return EventSync(repo, sources, alert=lambda **kw: alerts.append(kw), clock=lambda: NOW), repo, alerts


def test_a_calendar_change_rebuilds_its_tour_backed_event_and_drops_the_calendar_only_id():
    sync, repo, _ = make(FakeSources([cal()], [tour()]))
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"])
    assert [e["id"] for e in repo.upserts] == ["t1"]
    assert repo.upserts[0]["scores"] == {"home": 1, "away": 0} and repo.upserts[0]["calendar_event_id"] == "c1"
    assert repo.deletes == [("cal_c1", "acc1")]


def test_linking_a_match_merges_it_and_deletes_the_match_only_event():
    linked = FakeSources([cal(club_match_id="m1")], [tour()], [match(calendar_event_id="c1")])
    sync, repo, _ = make(linked)
    sync.refresh("acc1", calendar_ids=["c1"], match_ids=["m1"])
    assert [e["id"] for e in repo.upserts] == ["t1"]
    assert repo.upserts[0]["opponent"] == "Rojos" and repo.upserts[0]["competition_id"] == "ct1"
    assert ("cm_m1", "acc1") in repo.deletes and ("t1", "acc1") not in repo.deletes


def test_unlinking_a_match_gives_it_back_its_own_event():
    sync, repo, _ = make(FakeSources([cal(club_match_id=None)], [tour()], [match()]))
    sync.refresh("acc1", calendar_ids=["c1"], match_ids=["m1"])
    assert sorted(e["id"] for e in repo.upserts) == ["cm_m1", "t1"]
    assert "opponent" not in next(e for e in repo.upserts if e["id"] == "t1")


def test_deleting_the_calendar_keeps_the_tour_as_a_tour_only_event():
    sync, repo, _ = make(FakeSources([], [tour()]))
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"])
    assert [(e["id"], e["origin"]) for e in repo.upserts] == [("t1", "tour_only")]
    assert repo.deletes == [("cal_c1", "acc1")]


def test_deleting_the_tour_leaves_a_calendar_only_event():
    sync, repo, _ = make(FakeSources([cal()], []))
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"])
    assert [e["id"] for e in repo.upserts] == ["cal_c1"]
    assert repo.deletes == [("t1", "acc1")]


def test_deleting_everything_deletes_every_candidate_id():
    sync, repo, _ = make(FakeSources())
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"], match_ids=["m1"])
    assert repo.upserts == []
    assert sorted(repo.deletes) == [("cal_c1", "acc1"), ("cm_m1", "acc1"), ("t1", "acc1")]


def test_another_accounts_sources_are_invisible():
    sync, repo, _ = make(FakeSources([cal(account_id="acc2")], [tour(account_id="acc2")]))
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"])
    assert repo.upserts == []
    assert all(account == "acc1" for _, account in repo.deletes)


def test_nothing_to_do_without_ids_or_account():
    sources = FakeSources([cal()], [tour()])
    sync, repo, _ = make(sources)
    sync.refresh("acc1")
    sync.refresh("acc1", calendar_ids=[None, ""])
    sync.refresh("", calendar_ids=["c1"])
    assert repo.upserts == repo.deletes == [] and sources.reads == []


def test_a_failure_never_raises_and_alerts_once_per_call():
    sync, repo, alerts = make(FakeSources([cal()], [tour()]), RecordingRepo(fail=True))
    sync.refresh("acc1", calendar_ids=["c1"])  # must not raise
    assert len(alerts) == 1
    assert alerts[0]["title"] == "Event sync failed" and alerts[0]["level"] == "error"
    assert alerts[0]["detail_fields"]["calendar_ids"] == "c1" and alerts[0]["suppress_sec"] == 900


def test_a_failing_alert_never_raises_either():
    def broken(**kw):
        raise RuntimeError("slack is down")
    EventSync(RecordingRepo(fail=True), FakeSources([cal()], [tour()]), alert=broken,
              clock=lambda: NOW).refresh("acc1", calendar_ids=["c1"])


def test_each_source_is_read_at_most_once_per_refresh():
    sources = FakeSources([cal(club_match_id="m1")], [tour()], [match(calendar_event_id="c1")])
    sync, repo, _ = make(sources)
    sync.refresh("acc1", calendar_ids=["c1"], tour_ids=["t1"], match_ids=["m1"])
    assert len(sources.reads) == len(set(sources.reads))
    assert [e["id"] for e in repo.upserts] == ["t1"]


def test_the_alert_key_depends_only_on_title_and_exception_type():
    sync, _, alerts = make(FakeSources([cal(), cal(id="c9", account_id="acc2", tour_id=None)], [tour()]),
                           RecordingRepo(fail=True))
    sync.refresh("acc1", calendar_ids=["c1"])
    sync.refresh("acc2", calendar_ids=["c9"])
    assert len(alerts) == 2
    assert alerts[0]["dedupe_key"] == alerts[1]["dedupe_key"] == "Event sync failed:RuntimeError"


def test_one_failing_write_does_not_skip_the_rest_and_alerts_once():
    class FlakyRepo(RecordingRepo):
        def upsert(self, item):
            if not self.upserts and not getattr(self, "tried", False):
                self.tried = True
                raise RuntimeError("conditional check failed")
            super().upsert(item)

    sync, repo, alerts = make(FakeSources([cal(club_match_id=None)], [tour()], [match()]), FlakyRepo())
    sync.refresh("acc1", calendar_ids=["c1"], match_ids=["m1"], tour_ids=["gone"])
    assert len(repo.upserts) == 1 and ("gone", "acc1") in repo.deletes
    assert len(alerts) == 1


class RecordingLineups:
    def __init__(self):
        self.calls = []

    def sync_matches(self, account_id, match_ids):
        self.calls.append((account_id, sorted(match_ids)))


def test_lineup_sync_runs_by_default_and_not_when_lineups_is_false():
    linked = FakeSources([cal(club_match_id="m1")], [tour()], [match(calendar_event_id="c1")])
    lineups, repo = RecordingLineups(), RecordingRepo()
    sync = EventSync(repo, linked, alert=lambda **kw: None, clock=lambda: NOW, lineup_sync=lineups)
    sync.refresh("acc1", calendar_ids=["c1"])
    assert lineups.calls == [("acc1", ["m1"])]
    sync.refresh("acc1", calendar_ids=["c1"], lineups=False)
    assert lineups.calls == [("acc1", ["m1"])] and len(repo.upserts) == 2
