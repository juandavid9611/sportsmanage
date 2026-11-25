"""The five readers of per-person attendance/stats go through ParticipationReads (off / shadow / on)."""
import json
import os
from datetime import datetime, timezone

import pytest

os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from core.participation_legacy import from_booker
from services.participation_reads import ParticipationReads
from services.public_club_service import PublicClubService
from services.user_service import UserService
from services.votation_service import VotationService
from tests.services.test_public_club_service import (
    FakeAccountRepo, FakeEventRepo as FakePublicEventRepo, FakeMembershipRepo, FakeS3, FakeTournamentRepo,
    FakeWorkspaceRepo, NOW, account, iso,
)

STAMP = "2026-11-24T10:00:00"
ACC = "acc1"
MODES = ("off", "shadow", "on")


class Repo:
    def __init__(self, rows=None, fail=False):
        self.rows, self.fail, self.calls = rows or [], fail, 0

    def list_by_account(self, account_id):
        self.calls += 1
        if self.fail:
            raise RuntimeError("dynamo down")
        return list(self.rows)


def reads(mode, repo):
    return ParticipationReads(repo, mode=lambda: mode, alert=lambda **kw: None)


def rows_for(events, overrides=None):
    """Participation rows mirroring the events' bookers (as the sync would write them)."""
    out = []
    for event in events:
        for uid, b in event.get("bookers", {}).items():
            b = {**b, **((overrides or {}).get((event["id"], uid), {}))}
            out.append(from_booker({"id": event["id"], "account_id": ACC}, uid, b, STAMP))
    return out


def bk(uid, approved=True, late=False, goals=0, assists=0, mvp=False):
    return {"id": uid, "name": f"Name {uid}", "avatarUrl": None, "approved": approved, "late": late,
            "goals": goals, "assists": assists, "mvp": mvp}


# ── UserService ──────────────────────────────────────────────────────────────

class FakeEventRepo:
    def __init__(self, events):
        self.events = events

    def list_all_of_workspace(self, workspace_id, account_id, type=None):
        return [dict(e) for e in self.events]

    def list_by_account(self, account_id):
        return [dict(e) for e in self.events]


USERS = [{"id": "u1", "name": "Ana", "avatarUrl": "https://cdn/ana.png"},
         {"id": "u2", "name": "Beto", "avatarUrl": None}]

USER_EVENTS = [
    {"id": "t1", "has_details": True, "account_id": ACC, "type": "match",
     "bookers": {"u1": bk("u1", goals=2, assists=1), "u2": bk("u2", late=True, goals=1)}},
    {"id": "t2", "has_details": True, "account_id": ACC, "type": "training",
     "bookers": {"u1": bk("u1", late=True), "u2": bk("u2", approved=False, assists=2)}},
    {"id": "t3", "has_details": True, "account_id": ACC, "type": "match", "bookers": {}},
    # A migrated calendar-only event had no event: never counted (same numbers as before).
    {"id": "cal_c9", "account_id": ACC, "type": "match"},
]


def user_svc(events, participation_reads="unset"):
    kwargs = {} if participation_reads == "unset" else {"participation_reads": participation_reads}
    svc = UserService(None, None, None, None, event_repo=FakeEventRepo(events), membership_svc=None,
                      get_account_svc=None, **kwargs)
    svc.get = lambda user_id, account_id: {"id": user_id}
    svc.list_users = lambda account_id, group=None, include_disabled=False: [dict(u) for u in USERS]
    return svc


USER_READERS = {
    "assists_stats": lambda s: s.get_assists_stats("u1", ACC, "ws"),
    "workspace_assists_stats": lambda s: s.get_workspace_assists_stats(ACC, "ws"),
    "top_goals_and_assists": lambda s: s.get_top_goals_and_assists(ACC, "ws"),
}


@pytest.mark.parametrize("name", USER_READERS)
def test_user_reader_parity_in_every_mode(name):
    read = USER_READERS[name]
    baseline = read(user_svc(USER_EVENTS))
    assert baseline
    for mode in MODES:
        svc = user_svc(USER_EVENTS, reads(mode, Repo(rows_for(USER_EVENTS))))
        assert read(svc) == baseline, mode


@pytest.mark.parametrize("name", USER_READERS)
def test_user_reader_off_never_touches_the_repo(name):
    read = USER_READERS[name]
    repo = Repo(fail=True)
    assert read(user_svc(USER_EVENTS, reads("off", repo))) == read(user_svc(USER_EVENTS, None))
    assert repo.calls == 0


@pytest.mark.parametrize("name", USER_READERS)
def test_user_reader_on_falls_back_when_the_repo_fails(name):
    read = USER_READERS[name]
    repo = Repo(fail=True)
    svc = user_svc(USER_EVENTS, reads("on", repo))
    assert read(svc) == read(user_svc(USER_EVENTS))
    assert repo.calls >= 1


def test_wins_draws_loses_counts_the_match_events_with_details():
    events = [{"id": "w1", "has_details": True, "type": "match", "title": "Vs A", "scores": {"home": 2, "away": 1}},
              {"id": "w2", "has_details": True, "type": "match", "title": "Vs B", "scores": {"home": 1, "away": 1}},
              {"id": "w3", "has_details": True, "type": "match", "title": "Vs C", "scores": {"home": 0, "away": 3}},
              {"id": "w4", "has_details": True, "type": "training", "title": "E", "scores": {"home": 0, "away": 0}},
              {"id": "cm_m1", "type": "match", "title": "sin detalle"}]
    out = user_svc(events).get_wins_draws_loses(ACC, "ws")
    assert (out["wins"], out["draws"], out["loses"]) == (1, 1, 1)
    assert out["wins_list"] == [{"name": "Vs A", "scores": {"home": 2, "away": 1}}]


def test_analytics_never_crash_on_missing_scores_or_stats():
    events = [{"id": "n1", "has_details": True, "type": "match", "title": "sin marcador"},
              {"id": "n2", "has_details": True, "type": "match", "title": "a medias", "scores": {"home": 1}},
              {"id": "n3", "has_details": True, "type": "match", "title": "ok", "scores": {"home": 2, "away": 0},
               "bookers": {"u1": {"id": "u1", "name": "Ana", "goals": None}}}]
    out = user_svc(events).get_wins_draws_loses(ACC, "ws")
    assert (out["wins"], out["draws"], out["loses"]) == (1, 0, 0)
    assert user_svc(events).get_top_goals_and_assists(ACC, "ws") == []


def test_a_friendly_counts_like_a_match_in_every_match_reader():
    events = [{"id": "f1", "has_details": True, "type": "match", "category": "friendly", "title": "Amistoso",
               "scores": {"home": 2, "away": 0}, "bookers": {"u1": bk("u1", goals=1)}}]
    assert user_svc(events).get_wins_draws_loses(ACC, "ws")["wins"] == 1
    assert user_svc(events).get_assists_stats("u1", ACC, "ws")[0]["total"] == 1


def test_assists_stats_on_serves_participation():
    rows = rows_for(USER_EVENTS, {("t1", "u1"): {"approved": False}})
    out = {m: USER_READERS["assists_stats"](user_svc(USER_EVENTS, reads(m, Repo(rows)))) for m in MODES}
    assert out["on"][0]["current"] == 0
    assert out["shadow"][0]["current"] == out["off"][0]["current"] == 1


def test_workspace_assists_stats_on_serves_participation():
    rows = rows_for(USER_EVENTS, {("t1", "u1"): {"approved": False}})
    out = {m: USER_READERS["workspace_assists_stats"](user_svc(USER_EVENTS, reads(m, Repo(rows)))) for m in MODES}
    assert out["on"][0]["stats"][0]["current"] == 0
    assert out["shadow"][0]["stats"][0]["current"] == out["off"][0]["stats"][0]["current"] == 1


def test_top_goals_on_serves_participation():
    rows = rows_for(USER_EVENTS, {("t1", "u1"): {"goals": 5}})
    out = {m: USER_READERS["top_goals_and_assists"](user_svc(USER_EVENTS, reads(m, Repo(rows)))) for m in MODES}
    assert out["on"][0]["goals"] == 5
    assert out["shadow"][0]["goals"] == out["off"][0]["goals"] == 2


# ── VotationService ──────────────────────────────────────────────────────────

def vms(day):
    return datetime(2026, 11, day, 12, tzinfo=timezone.utc).isoformat()


VOTE_EVENTS = [
    {"id": "v1", "has_details": True, "account_id": ACC, "type": "training", "start_at": vms(3),
     "bookers": {"u1": bk("u1", goals=1), "u2": bk("u2", approved=False)}},
    {"id": "v2", "has_details": True, "account_id": ACC, "type": "training", "start_at": vms(10),
     "bookers": {"u1": bk("u1"), "u2": bk("u2")}},
    {"id": "v3", "has_details": True, "account_id": ACC, "type": "match", "start_at": vms(12),
     "bookers": {"u1": bk("u1", goals=2, assists=1, mvp=True), "u2": bk("u2", goals=1)}},
    {"id": "v4", "has_details": True, "account_id": ACC, "type": "match", "start_at": "2026-08-03T12:00:00+00:00",
     "bookers": {"u1": bk("u1", goals=9)}},
    {"id": "cal_v5", "account_id": ACC, "type": "training", "start_at": vms(4)},  # no details: never counted
]


class FakeVoteEventRepo:
    def __init__(self, events):
        self.events = events
        self.calls = []

    def list_all_of_workspace(self, workspace_id, account_id, type=None):
        self.calls.append((account_id, workspace_id, type))
        return [dict(e) for e in self.events if e["type"] == type]


def votation(events, participation_reads="unset"):
    kwargs = {} if participation_reads == "unset" else {"participation_reads": participation_reads}
    return VotationService(None, FakeVoteEventRepo(events), None, None, **kwargs)


def preview(svc, min_pct=40):
    return svc.preview_candidates("ws", min_pct, ACC, month="2026-11")


def test_votation_parity_in_every_mode():
    baseline = preview(votation(VOTE_EVENTS))
    assert len(baseline) == 2
    for mode in MODES:
        assert preview(votation(VOTE_EVENTS, reads(mode, Repo(rows_for(VOTE_EVENTS))))) == baseline, mode


def test_votation_off_never_touches_the_repo():
    repo = Repo(fail=True)
    assert preview(votation(VOTE_EVENTS, reads("off", repo))) == preview(votation(VOTE_EVENTS, None))
    assert repo.calls == 0


def test_votation_empty_window_returns_empty_in_every_mode():
    for mode in MODES:
        svc = votation([], reads(mode, Repo()))
        assert preview(svc) == []


def test_votation_on_serves_participation():
    rows = rows_for(VOTE_EVENTS, {("v3", "u1"): {"goals": 7}})
    got = {m: preview(votation(VOTE_EVENTS, reads(m, Repo(rows)))) for m in MODES}
    goals = lambda res: {c["id"]: c["goals"] for c in res}["u1"]  # noqa: E731
    assert goals(got["on"]) == 1 + 7 + 0
    assert goals(got["shadow"]) == goals(got["off"]) == 1 + 2


def test_votation_on_falls_back_when_the_repo_fails():
    repo = Repo(fail=True)
    assert preview(votation(VOTE_EVENTS, reads("on", repo))) == preview(votation(VOTE_EVENTS))
    assert repo.calls >= 1


# ── PublicClubService ────────────────────────────────────────────────────────

def public_booker(uid, approved=True):
    return {"id": f"id-{uid}", "name": f"Secret {uid}", "approved": approved, "late": False, "goals": 3,
            "assists": 1, "avatarUrl": None}


PUBLIC_EVENTS = [
    {"id": "p1", "has_details": True, "account_id": ACC, "type": "match", "title": "Vs Rojo", "start_at": iso(-3),
     "scores": {"home": 2, "away": 1},
     "bookers": {"id-a": public_booker("a"), "id-b": public_booker("b", approved=False)}},
    {"id": "p2", "has_details": True, "account_id": ACC, "type": "training", "title": "Entreno", "start_at": iso(-1),
     "bookers": {"id-a": public_booker("a")}},
    {"id": "cm_p3", "account_id": ACC, "type": "match", "title": "sin detalle", "start_at": iso(-2)},
]


def public(events, participation_reads="unset"):
    kwargs = {} if participation_reads == "unset" else {"participation_reads": participation_reads}
    return PublicClubService(
        account_repo=FakeAccountRepo({"vittoriacd": account()}), membership_repo=FakeMembershipRepo([]),
        workspace_repo=FakeWorkspaceRepo(1), event_repo=FakePublicEventRepo(events), tournament_repo=FakeTournamentRepo([]),
        s3=FakeS3(), clock=lambda: NOW, **kwargs)


def overview(svc):
    return svc.get_overview("vittoriacd")


def test_public_parity_in_every_mode_and_no_booker_leaks():
    baseline = overview(public(PUBLIC_EVENTS))
    assert baseline["stats"]["averageAttendancePct"] == pytest.approx(66.7)
    for mode in MODES:
        got = overview(public(PUBLIC_EVENTS, reads(mode, Repo(rows_for(PUBLIC_EVENTS)))))
        assert got == baseline, mode
        text = json.dumps(got)
        assert "Secret" not in text and "id-a" not in text and "id-b" not in text


def test_public_off_never_touches_the_repo():
    repo = Repo(fail=True)
    assert overview(public(PUBLIC_EVENTS, reads("off", repo))) == overview(public(PUBLIC_EVENTS, None))
    assert repo.calls == 0


def test_public_on_serves_participation_without_leaking():
    rows = rows_for(PUBLIC_EVENTS, {("p1", "id-b"): {"approved": True}})
    got = {m: overview(public(PUBLIC_EVENTS, reads(m, Repo(rows)))) for m in MODES}
    assert got["on"]["stats"]["averageAttendancePct"] == 100.0
    assert got["shadow"]["stats"]["averageAttendancePct"] == got["off"]["stats"]["averageAttendancePct"]
    assert "Secret" not in json.dumps(got["on"]) and "id-b" not in json.dumps(got["on"])


def test_public_on_falls_back_when_the_repo_fails():
    repo = Repo(fail=True)
    assert overview(public(PUBLIC_EVENTS, reads("on", repo))) == overview(public(PUBLIC_EVENTS))
    assert repo.calls >= 1


# ── hardening ────────────────────────────────────────────────────────────────

def test_votation_matches_in_window_but_no_trainings_returns_empty_in_every_mode():
    only_matches = [t for t in VOTE_EVENTS if t["type"] == "match"]
    assert preview(votation(only_matches)) == []
    for mode in MODES:
        assert preview(votation(only_matches, reads(mode, Repo(rows_for(only_matches))))) == []


def test_shadow_parity_raises_no_alert():
    alerts = []
    shadow = ParticipationReads(Repo(rows_for(USER_EVENTS)), mode=lambda: "shadow", alert=lambda **kw: alerts.append(kw))
    svc = user_svc(USER_EVENTS, shadow)
    for _ in range(3):
        USER_READERS["top_goals_and_assists"](svc)
    assert alerts == []


def test_on_mode_empty_name_is_empty_string_not_none():
    events = [{"id": "t1", "has_details": True, "account_id": ACC, "type": "match", "bookers": {"u1": {**bk("u1", goals=1), "name": ""}}}]
    got = USER_READERS["top_goals_and_assists"](user_svc(events, reads("on", Repo(rows_for(events)))))
    assert got[0]["name"] == ""


# ── DI: one process-wide ParticipationReads ──────────────────────────────────

@pytest.fixture
def di_mod(monkeypatch):
    import di
    di._reset_participation_reads_for_tests()
    yield di
    di._reset_participation_reads_for_tests()


def test_di_reads_is_a_process_wide_instance(di_mod, monkeypatch):
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "participation-test")
    first = di_mod.get_participation_reads()
    assert first is not None and di_mod.get_participation_reads() is first
    for name in ("UserRepo", "S3Adapter", "VotationRepo"):
        monkeypatch.setattr(di_mod, name, lambda: None)
    for name in ("get_cognito_wrapper", "get_event_repo", "get_membership_service", "get_notification_orchestator"):
        monkeypatch.setattr(di_mod, name, lambda: None)
    assert di_mod.get_user_service()._participation_reads is first
    assert di_mod.get_votation_service()._participation_reads is first


def test_di_reads_none_without_env_and_not_cached_as_none(di_mod, monkeypatch):
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "")
    assert di_mod.get_participation_reads() is None
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "participation-test")
    assert di_mod.get_participation_reads() is not None


def test_di_reads_none_when_construction_fails(di_mod, monkeypatch):
    monkeypatch.setenv("PARTICIPATION_TABLE_NAME", "participation-test")
    import services.participation_reads as pr

    def boom(*a, **k):
        raise RuntimeError("no table")
    monkeypatch.setattr(pr, "ParticipationReads", boom)
    assert di_mod.get_participation_reads() is None
