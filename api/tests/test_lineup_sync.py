from services.lineup_sync import LineupSync, lineup_mirror_on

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


class FakeParticipations:
    def __init__(self, rows=(), fail=False):
        self.rows = {r["id"]: r for r in rows}
        self.fail = fail
        self.upserts, self.deletes = [], []

    def list_by_match(self, match_id, account_id):
        return [r for r in self.rows.values() if r.get("club_match_id") == match_id and r["account_id"] == account_id]

    def upsert(self, item):
        if self.fail:
            raise RuntimeError("ddb down")
        self.upserts.append(item["id"])
        self.rows[item["id"]] = item

    def delete(self, row_id, account_id):
        self.deletes.append(row_id)
        self.rows.pop(row_id, None)


class FakeRoster:
    """`list_by_tournament` is the eventually consistent query (it can lag: `stale`); `get` is consistent."""

    def __init__(self, entries, stale=False):
        self.entries, self.stale = entries, stale

    def list_by_tournament(self, tournament_id, account_id):
        return [] if self.stale else [e for e in self.entries if e["tournament_id"] == tournament_id]

    def get(self, entry_id, account_id, consistent=False):
        return next((e for e in self.entries if e["id"] == entry_id), None)


ROSTER = FakeRoster([{"id": "r1", "tournament_id": "ct1", "user_id": "u1"}])


def match(**over):
    return {"id": "m1", "account_id": "acc1", "tournament_id": "ct1", "calendar_event_id": None,
            "lineup": {"entries": [{"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 90}]},
            **over}


def make(sources, parts=None, alerts=None, roster=ROSTER):
    parts = parts or FakeParticipations()
    alerts = alerts if alerts is not None else []
    return LineupSync(parts, sources, roster, alert=lambda **kw: alerts.append(kw), clock=lambda: NOW), parts, alerts


def test_an_unlinked_match_mirrors_under_its_match_only_event():
    sync, parts, _ = make(FakeSources(matches=[match()]))
    sync.sync_matches("acc1", ["m1"])
    assert parts.rows["lineup#m1#r1"]["event_id"] == "cm_m1"


def test_a_linked_match_follows_its_tour_backed_event():
    sources = FakeSources([{"id": "c1", "account_id": "acc1", "tour_id": "t1", "club_match_id": "m1"}],
                          [{"id": "t1", "account_id": "acc1", "calendar_event_id": "c1"}],
                          [match(calendar_event_id="c1")])
    sync, parts, _ = make(sources, FakeParticipations([{"id": "lineup#m1#r1", "account_id": "acc1",
                                                        "club_match_id": "m1", "event_id": "cm_m1", "source": "lineup"}]))
    sync.sync_matches("acc1", ["m1"])
    assert parts.rows["lineup#m1#r1"]["event_id"] == "t1"


def test_rows_of_removed_entries_and_of_a_deleted_match_are_deleted():
    old = {"id": "lineup#m1#gone", "account_id": "acc1", "club_match_id": "m1", "source": "lineup"}
    sync, parts, _ = make(FakeSources(matches=[match()]), FakeParticipations([old]))
    sync.sync_matches("acc1", ["m1"])
    assert sorted(parts.rows) == ["lineup#m1#r1"]
    sync2, parts2, _ = make(FakeSources(), parts)
    sync2.sync_matches("acc1", ["m1"])
    assert parts2.rows == {}


def test_another_accounts_match_is_never_mirrored():
    sync, parts, _ = make(FakeSources(matches=[match(account_id="acc2")]))
    sync.sync_matches("acc1", ["m1"])
    assert parts.rows == {}


def test_a_failure_never_raises_alerts_and_does_not_stop_other_matches():
    sync, parts, alerts = make(FakeSources(matches=[match(), match(id="m2")]), FakeParticipations(fail=True))
    sync.sync_matches("acc1", ["m1", "m2", None])
    assert [a["detail_fields"]["match_id"] for a in alerts] == ["m1", "m2"]
    assert alerts[0]["title"] == "Lineup sync failed"


def test_the_mirror_is_off_unless_explicitly_on(monkeypatch):
    monkeypatch.delenv("LINEUP_MIRROR", raising=False)
    assert lineup_mirror_on() is False
    for raw, expected in (("on", True), (" ON ", True), ("off", False), ("shadow", False), ("1", False)):
        monkeypatch.setenv("LINEUP_MIRROR", raw)
        assert lineup_mirror_on() is expected


def test_resaving_an_unchanged_lineup_writes_nothing_and_one_stat_writes_one_row():
    roster = FakeRoster([{"id": "r1", "tournament_id": "ct1", "user_id": "u1"},
                         {"id": "r2", "tournament_id": "ct1", "user_id": "u2"}])
    entries = [{"roster_entry_id": "r1", "called_up": True, "goals": 0},
               {"roster_entry_id": "r2", "called_up": True, "goals": 0}]
    sources = FakeSources(matches=[match(lineup={"entries": entries})])
    sync, parts, _ = make(sources, roster=roster)
    sync.sync_matches("acc1", ["m1"])
    assert sorted(parts.upserts) == ["lineup#m1#r1", "lineup#m1#r2"]
    parts.upserts.clear()
    sync.sync_matches("acc1", ["m1"])
    assert parts.upserts == []
    entries[0]["goals"] = 1
    sync.sync_matches("acc1", ["m1"])
    assert parts.upserts == ["lineup#m1#r1"]


def test_a_row_without_the_lineup_source_is_never_deleted():
    foreign = {"id": "t1#u1", "account_id": "acc1", "club_match_id": "m1"}
    sync, parts, _ = make(FakeSources(matches=[match()]), FakeParticipations([foreign]))
    sync.sync_matches("acc1", ["m1"])
    assert parts.deletes == [] and "t1#u1" in parts.rows


def test_a_roster_entry_added_just_before_the_save_is_mirrored():
    roster = FakeRoster([{"id": "r1", "tournament_id": "ct1", "user_id": "u1"}], stale=True)
    sync, parts, _ = make(FakeSources(matches=[match()]), roster=roster)
    sync.sync_matches("acc1", ["m1"])
    assert "lineup#m1#r1" in parts.rows


def test_each_source_is_read_once_per_match():
    sources = FakeSources([{"id": "c1", "account_id": "acc1", "tour_id": "t1", "club_match_id": "m1"}],
                          [{"id": "t1", "account_id": "acc1", "calendar_event_id": "c1"}],
                          [match(calendar_event_id="c1")])
    sync, _, _ = make(sources)
    sync.sync_matches("acc1", ["m1"])
    assert len(sources.reads) == len(set(sources.reads))
