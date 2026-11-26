"""The readers of per-person attendance and stats read the Participation rows directly (plan participation-fold-in
P1.5): the users analytics, the votation preview, the public overview and the insights count only attendance records
(a user's row with `attended`; sign-up-only, call-up-only and guest rows never count). Ported from the reader tests of
the old read switch (test_participation_reader_wiring.py, test_participation_interim_readers.py): the same fixtures,
now as rows, and the SAME expected numbers (captured from the old readers on the old fixtures)."""
import json
import os
from datetime import datetime, timezone

import pytest

os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from core.participation import attendance_by_event, is_attendance_record
from services.participation_service import ParticipationService
from services.public_club_service import PublicClubService
from services.user_service import UserService
from services.votation_service import VotationService
from tests.services.test_public_club_service import (
    FakeAccountRepo, FakeEventRepo as FakePublicEventRepo, FakeMembershipRepo, FakeS3, FakeTournamentRepo,
    FakeWorkspaceRepo, NOW, account, iso,
)
from tests.test_insights_service import build as build_insights, event as insights_event, membership, row as insights_row

ACC = "acc1"


def rec(event_id, uid, attended=True, late=False, goals=0, assists=0, mvp=False, name=None):
    """An attendance record (a user's row with `attended`)."""
    return {"id": f"{event_id}#{uid}", "account_id": ACC, "event_id": event_id, "user_id": uid,
            "name": f"Name {uid}" if name is None else name, "rsvp": "yes", "attended": attended, "late": late,
            "goals": goals, "assists": assists, "mvp": mvp}


def others(event_id):
    """What else P1 stores on an event besides attendance records; no reader may count any of it."""
    return [
        {"id": f"{event_id}#u-signup", "account_id": ACC, "event_id": event_id, "user_id": "u-signup",
         "name": "Solo inscrito", "rsvp": "yes"},
        {"id": f"{event_id}#guest#r9", "account_id": ACC, "event_id": event_id, "user_id": "guest#r9", "guest": True,
         "name": "Invitado", "roster_entry_id": "r9", "called_up": True, "goals": 5, "assists": 4, "mvp": True},
        {"id": f"{event_id}#u-callup", "account_id": ACC, "event_id": event_id, "user_id": "u-callup",
         "roster_entry_id": "r8", "called_up": True, "goals": 3},
    ]


class Repo:
    """The ParticipationRepo reads the service uses (the repo itself hides other accounts and old call-up rows)."""

    def __init__(self, rows):
        self.rows, self.calls = list(rows), []

    def rows_for_events(self, event_ids, account_id):
        self.calls.append(("events", len(list(event_ids))))
        return {e: [r for r in self.rows if r["event_id"] == e] for e in event_ids}

    def list_by_account(self, account_id):
        self.calls.append(("account",))
        return list(self.rows)


def people(rows):
    return ParticipationService(Repo(rows), roster=None, writes=None)


# ── the rule ──

def test_only_users_attendance_records_count():
    assert is_attendance_record(rec("e", "u1")) and is_attendance_record(rec("e", "u2", attended=False))
    assert not any(is_attendance_record(r) for r in others("e"))
    assert not is_attendance_record({**rec("e", "guest#r1"), "guest": True})
    grouped = attendance_by_event([rec("e", "u2"), rec("e", "u1"), rec("x", "u1"), *others("e")], ["e"])
    assert list(grouped) == ["e"] and list(grouped["e"]) == ["u1", "u2"]


def test_few_events_are_read_by_event_and_a_history_by_account():
    svc = people([rec("e1", "u1")])
    assert list(svc.attendance_by_event([{"id": "e1"}], ACC)) == ["e1"]
    assert svc.repo.calls == [("events", 1)]
    many = [{"id": f"e{i}"} for i in range(30)]
    assert list(svc.attendance_by_event(many, ACC)) == ["e1"] and svc.repo.calls[-1] == ("account",)
    assert svc.attendance_by_event([], ACC) == {} and len(svc.repo.calls) == 2


# ── UserService ──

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
    {"id": "t1", "has_details": True, "account_id": ACC, "type": "match"},
    {"id": "t2", "has_details": True, "account_id": ACC, "type": "training"},
    {"id": "t3", "has_details": True, "account_id": ACC, "type": "match"},
    # A migrated calendar-only event had no details: never counted, even with rows.
    {"id": "cal_c9", "account_id": ACC, "type": "match"},
]
USER_ROWS = [
    rec("t1", "u1", goals=2, assists=1), rec("t1", "u2", late=True, goals=1),
    rec("t2", "u1", late=True), rec("t2", "u2", attended=False, assists=2),
    rec("cal_c9", "u1", goals=7),
    *others("t1"), *others("t2"), *others("t3"),
]


def user_svc(events, rows):
    svc = UserService(None, None, None, None, event_repo=FakeEventRepo(events), membership_svc=None,
                      get_account_svc=None, participations=people(rows))
    svc.get = lambda user_id, account_id: {"id": user_id}
    svc.list_users = lambda account_id, group=None, include_disabled=False: [dict(u) for u in USERS]
    return svc


def stat(id_, current, total, late, cover=None):
    out = {"id": id_, "title": id_, "current": current, "total": total, "late_arrives": late}
    return {"id": id_, "coverUrl": cover, **out} if cover else out


def test_assists_stats():
    assert user_svc(USER_EVENTS, USER_ROWS).get_assists_stats("u1", ACC, "ws") == [
        {"id": "Partidos", "coverUrl": "assets/images/about/testimonials.webp", "title": "Partidos", "current": 1,
         "total": 2, "late_arrives": 0},
        {"id": "Entrenamientos", "coverUrl": "assets/images/about/vision.webp", "title": "Entrenamientos",
         "current": 1, "total": 1, "late_arrives": 1}]


def test_workspace_assists_stats():
    assert user_svc(USER_EVENTS, USER_ROWS).get_workspace_assists_stats(ACC, "ws") == [
        {"user": {"id": "u1", "name": "Ana", "avatarUrl": "https://cdn/ana.png"},
         "stats": [stat("Partidos", 1, 2, 0), stat("Entrenamientos", 1, 1, 1)]},
        {"user": {"id": "u2", "name": "Beto", "avatarUrl": None},
         "stats": [stat("Partidos", 1, 2, 1), stat("Entrenamientos", 0, 1, 0)]}]


def test_top_goals_and_assists_count_every_record_with_the_live_avatar():
    assert user_svc(USER_EVENTS, USER_ROWS).get_top_goals_and_assists(ACC, "ws") == [
        {"id": "u1", "name": "Name u1", "avatarUrl": "https://cdn/ana.png", "goals": 2, "assists": 1},
        {"id": "u2", "name": "Name u2", "avatarUrl": None, "goals": 1, "assists": 2}]


def test_the_user_readers_follow_the_rows():
    rows = [r for r in USER_ROWS if r["id"] != "t1#u1"] + [rec("t1", "u1", attended=False, goals=5, assists=1)]
    svc = user_svc(USER_EVENTS, rows)
    assert svc.get_assists_stats("u1", ACC, "ws")[0]["current"] == 0
    assert svc.get_workspace_assists_stats(ACC, "ws")[0]["stats"][0]["current"] == 0
    assert svc.get_top_goals_and_assists(ACC, "ws")[0]["goals"] == 5


def test_a_record_with_an_empty_name_gives_an_empty_string():
    events = [{"id": "t1", "has_details": True, "account_id": ACC, "type": "match"}]
    got = user_svc(events, [rec("t1", "u1", goals=1, name="")]).get_top_goals_and_assists(ACC, "ws")
    assert got[0]["name"] == ""


def test_wins_draws_loses_counts_the_match_events_with_details():
    events = [{"id": "w1", "has_details": True, "type": "match", "title": "Vs A", "scores": {"home": 2, "away": 1}},
              {"id": "w2", "has_details": True, "type": "match", "title": "Vs B", "scores": {"home": 1, "away": 1}},
              {"id": "w3", "has_details": True, "type": "match", "title": "Vs C", "scores": {"home": 0, "away": 3}},
              {"id": "w4", "has_details": True, "type": "training", "title": "E", "scores": {"home": 0, "away": 0}},
              {"id": "cm_m1", "type": "match", "title": "sin detalle"}]
    out = user_svc(events, []).get_wins_draws_loses(ACC, "ws")
    assert (out["wins"], out["draws"], out["loses"]) == (1, 1, 1)
    assert out["wins_list"] == [{"name": "Vs A", "scores": {"home": 2, "away": 1}}]


def test_analytics_never_crash_on_missing_scores_or_stats():
    events = [{"id": "n1", "has_details": True, "type": "match", "title": "sin marcador"},
              {"id": "n2", "has_details": True, "type": "match", "title": "a medias", "scores": {"home": 1}},
              {"id": "n3", "has_details": True, "type": "match", "title": "ok", "scores": {"home": 2, "away": 0}}]
    rows = [{**rec("n3", "u1"), "goals": None, "assists": None}]
    out = user_svc(events, rows).get_wins_draws_loses(ACC, "ws")
    assert (out["wins"], out["draws"], out["loses"]) == (1, 0, 0)
    assert user_svc(events, rows).get_top_goals_and_assists(ACC, "ws") == []


def test_a_friendly_counts_like_a_match_in_every_match_reader():
    events = [{"id": "f1", "has_details": True, "type": "match", "category": "friendly", "title": "Amistoso",
               "scores": {"home": 2, "away": 0}}]
    svc = user_svc(events, [rec("f1", "u1", goals=1)])
    assert svc.get_wins_draws_loses(ACC, "ws")["wins"] == 1
    assert svc.get_assists_stats("u1", ACC, "ws")[0]["total"] == 1


def test_a_reader_fails_without_participation():
    svc = UserService(None, None, None, None, event_repo=FakeEventRepo(USER_EVENTS), membership_svc=None,
                      get_account_svc=None)
    svc.list_users = lambda account_id, group=None, include_disabled=False: []
    with pytest.raises(RuntimeError):
        svc.get_top_goals_and_assists(ACC, "ws")


# ── VotationService ──

def vms(day):
    return datetime(2026, 11, day, 12, tzinfo=timezone.utc).isoformat()


VOTE_EVENTS = [
    {"id": "v1", "has_details": True, "account_id": ACC, "type": "training", "start_at": vms(3)},
    {"id": "v2", "has_details": True, "account_id": ACC, "type": "training", "start_at": vms(10)},
    {"id": "v3", "has_details": True, "account_id": ACC, "type": "match", "start_at": vms(12)},
    {"id": "v4", "has_details": True, "account_id": ACC, "type": "match", "start_at": "2026-08-03T12:00:00+00:00"},
    {"id": "cal_v5", "account_id": ACC, "type": "training", "start_at": vms(4)},  # no details: never counted
]
VOTE_ROWS = [
    rec("v1", "u1", goals=1), rec("v1", "u2", attended=False),
    rec("v2", "u1"), rec("v2", "u2"),
    rec("v3", "u1", goals=2, assists=1, mvp=True), rec("v3", "u2", goals=1),
    rec("v4", "u1", goals=9),
    rec("cal_v5", "u1"), rec("cal_v5", "u3"),
    *others("v1"), *others("v2"), *others("v3"),
]


class FakeVoteEventRepo:
    def __init__(self, events):
        self.events = events

    def list_all_of_workspace(self, workspace_id, account_id, type=None):
        return [dict(e) for e in self.events if e["type"] == type]


def votation(events, rows):
    return VotationService(None, FakeVoteEventRepo(events), None, None, participations=people(rows))


def preview(svc, min_pct=40):
    return svc.preview_candidates("ws", min_pct, ACC, month="2026-11")


def candidate(uid, training_pct, match_pct, goals, assists, mvp):
    return {"id": uid, "name": f"Name {uid}", "avatar_url": None, "training_pct": training_pct,
            "match_pct": match_pct, "goals": goals, "assists": assists, "mvp": mvp, "eligible": True}


def test_votation_preview():
    expected = [candidate("u1", 100, 100, 3, 1, 1), candidate("u2", 50, 100, 1, 0, 0)]
    assert preview(votation(VOTE_EVENTS, VOTE_ROWS)) == expected
    assert preview(votation(VOTE_EVENTS, VOTE_ROWS), 20) == expected
    assert [c["id"] for c in preview(votation(VOTE_EVENTS, VOTE_ROWS), 60)] == ["u1"]


def test_votation_follows_the_rows():
    rows = [r for r in VOTE_ROWS if r["id"] != "v3#u1"] + [rec("v3", "u1", goals=7)]
    assert {c["id"]: c["goals"] for c in preview(votation(VOTE_EVENTS, rows))}["u1"] == 1 + 7 + 0


def test_votation_empty_window_or_no_trainings_returns_empty():
    assert preview(votation([], [])) == []
    only_matches = [t for t in VOTE_EVENTS if t["type"] == "match"]
    svc = votation(only_matches, VOTE_ROWS)
    assert preview(svc) == [] and svc._participations.repo.calls == []  # nothing to count: no read


# ── PublicClubService ──

PUBLIC_EVENTS = [
    {"id": "p1", "has_details": True, "account_id": ACC, "type": "match", "title": "Vs Rojo", "start_at": iso(-3),
     "scores": {"home": 2, "away": 1}},
    {"id": "p2", "has_details": True, "account_id": ACC, "type": "training", "title": "Entreno", "start_at": iso(-1)},
    {"id": "cm_p3", "account_id": ACC, "type": "match", "title": "sin detalle", "start_at": iso(-2)},
]


def secret(event_id, uid, attended=True):
    return {**rec(event_id, f"id-{uid}", attended=attended, goals=3, assists=1, name=f"Secret {uid}"),
            "email": f"{uid}@secret.example"}


PUBLIC_ROWS = [secret("p1", "a"), secret("p1", "b", attended=False), secret("p2", "a"), secret("cm_p3", "c", False),
               *others("p1"), *others("p2")]


def public(events, rows):
    return PublicClubService(
        account_repo=FakeAccountRepo({"vittoriacd": account()}), membership_repo=FakeMembershipRepo([]),
        workspace_repo=FakeWorkspaceRepo(1), event_repo=FakePublicEventRepo(events),
        tournament_repo=FakeTournamentRepo([]), s3=FakeS3(), clock=lambda: NOW, participations=people(rows))


def test_public_overview_counts_present_over_attendance_records_and_leaks_nobody():
    got = public(PUBLIC_EVENTS, PUBLIC_ROWS).get_overview("vittoriacd")
    assert got["stats"] == {"activePlayers": 0, "categories": 1, "matchesPlayed": 1, "wins": 1, "draws": 0,
                            "losses": 0, "goalsFor": 2, "goalsAgainst": 1, "trainingsHeld": 1,
                            "averageAttendancePct": pytest.approx(66.7)}
    text = json.dumps(got)
    for leak in ("Secret", "id-a", "id-b", "secret.example", "Invitado", "Solo inscrito", "u-callup"):
        assert leak not in text


def test_public_overview_follows_the_rows():
    rows = [r for r in PUBLIC_ROWS if r["id"] != "p1#id-b"] + [secret("p1", "b", attended=True)]
    assert public(PUBLIC_EVENTS, rows).get_overview("vittoriacd")["stats"]["averageAttendancePct"] == 100.0


# ── InsightsService (ported from the interim reader tests) ──

def _insights_rows():
    return [insights_row("m1", "u1", goals=3), insights_row("t1", "u1", late=True)]


def _extra_insights_rows():
    return [{"event_id": "m1", "user_id": "guest#r2", "guest": True, "name": "Invitado", "goals": 9,
             "called_up": True},
            {"event_id": "m1", "user_id": "u2", "name": "N-u2", "rsvp": "yes"},
            {"event_id": "t1", "user_id": "u2", "name": "N-u2", "rsvp": "yes"},
            {"event_id": "m1", "user_id": "u4", "roster_entry_id": "r4", "called_up": True, "goals": 4}]


@pytest.mark.parametrize("pillar", ["competitive", "training"])
def test_insights_numbers_are_the_same_with_the_other_rows(pillar):
    events = [insights_event("m1", scores={"home": 3, "away": 1}), insights_event("t1", "training")]
    outs = []
    for rows in (_insights_rows(), _insights_rows() + _extra_insights_rows()):
        svc, _, _, _ = build_insights([membership("coach", "ws1")], events, rows)
        out = svc.get(pillar, user_id="c", account_id="acc1")
        out.pop("generatedAt")
        outs.append(out)
    assert outs[0] == outs[1]


def test_a_players_insights_ignore_his_rows_that_are_not_attendance_records():
    events = [insights_event("m1", scores={"home": 3, "away": 1}), insights_event("m2", scores={"home": 0, "away": 1}),
              insights_event("t1", "training")]
    for pillar in ("competitive", "training"):
        outs = []
        for rows in ([insights_row("m1", "me", goals=1)],
                     [insights_row("m1", "me", goals=1), {"event_id": "t1", "user_id": "me", "rsvp": "yes"},
                      {"event_id": "m2", "user_id": "me", "roster_entry_id": "r1", "called_up": True, "goals": 4}]):
            svc, _, _, _ = build_insights([membership("user")], events, rows, player=True)
            out = svc.get(pillar, user_id="me", account_id="acc1")
            out.pop("generatedAt")
            outs.append(out)
        assert outs[0] == outs[1], pillar
