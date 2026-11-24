# Pillars v1: role-scoped insights API (competitive and training)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One read-only endpoint per pillar that returns the cards that matter for the caller's role: a player sees their own numbers, a coach sees their team(s), a club admin sees the whole club. The server decides the scope; the client cannot widen it.

**Architecture:** Pure functions in `core/insights.py` turn tours (event type, date, workspace, score) and `Participation` rows (per person attendance and stats) into cards. `InsightsService` resolves the caller's scope from their memberships, loads only what that scope needs, and calls the pure functions. A thin router exposes `GET /insights/{pillar}`. No table, no infra change, no write path.

**Tech Stack:** Python 3.12, FastAPI, pytest with fakes (no AWS) and `TestClient` with dependency overrides. Tests run from `api/` with `/Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python -m pytest tests -q`.

**Spec:** `docs/superpowers/specs/2026-11-23-entity-rearchitecture-design.md`, section 4.5 (pillar read layer) and the role table. Data source: `Participation` (live in prod, verified with no drift) plus `Tour` (event type, date, workspace, score).

## Decisions recorded for this plan (owner delegated; see the decisions log)

- **Scope rules (club product):** an ACTIVE workspace admin sees the whole club (account scope; consistent with finance being club-wide); an active coach sees the workspace(s) where they coach; everyone else sees only themselves. No active membership: 403.
- **Pillars in v1:** `competitive` and `training`. `financial` returns 404 until its own plan (it reads `PaymentRequest`, a different model).
- **Window:** past events only, the last `days` days (default 90, 7 to 365).
- **Win/draw/loss convention:** the same as the existing dashboards: `scores.home` is the club; a past match left at the default 0-0 counts as a draw.
- **The server returns data, not copy:** card ids and numbers only; the web translates titles (es/en).
- **Roster:** training attendance for coaches and admins is measured against the workspace roster (active users of the workspace), so someone who never signs up shows 0%, not absent.

## Global Constraints

- Read-only. No new table, index, env var or Lambda permission.
- The scope is derived ONLY from the caller's memberships read from DynamoDB (never from the JWT role claim, never from a query parameter). A `workspace_id` parameter can only NARROW the scope to a workspace the caller already has.
- Responses contain no data outside the scope. A `self` response contains only the caller's own numbers (no other person's name or stats).
- The endpoint is club-product only (the router is attached with the soft `CLUB_ONLY` guard in `app.py`).
- If `Participation` is not configured (`PARTICIPATION_TABLE_NAME` unset) the endpoint answers 503, never wrong numbers.
- Commit rules: repo-local git identity is the `juandavid9611` noreply address (do not change it); every commit message ends with a blank line and a `Co-Authored-By:` line naming the model that wrote it; PR descriptions end with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`; code and comments in English.

## Review Focus

1. A player can never receive another person's name or numbers (Tasks 1, 2, 3).
2. A coach cannot see a workspace where they are not an active coach; `workspace_id` outside the scope is 403 (Tasks 1, 3).
3. A disabled membership grants nothing; a user with only disabled memberships gets 403 (Task 1).
4. Future events, events outside the window and events with an unparseable date are excluded (Task 1).
5. Division by zero never happens (no sessions, no members) (Task 1).
6. The numbers agree with the existing dashboards for the same data: wins/draws/losses and attendance counts (Tasks 1, 2).
7. Missing/None fields in tours or Participation rows do not crash (Tasks 1, 2).

## File Structure

| File | Responsibility |
|---|---|
| `api/core/insights.py` (create) | pure: event kind and start, window filter, scope resolution, the four card builders |
| `api/services/insights_service.py` (create) | loads memberships, tours, Participation and the roster; applies the scope; calls the pure functions |
| `api/api/insights.py` (create) | `GET /insights/{pillar}` |
| `api/di.py` (modify) | `get_insights_service()` |
| `api/app.py` (modify) | include the router with `CLUB_ONLY`; the classification test needs `/insights` in `CLUB_GUARDED` |
| `api/tests/test_product_routes.py` (modify) | add `/insights` to `CLUB_GUARDED` |
| `ARCHITECTURE.md` (modify) | document the pillars API |
| `api/tests/test_insights_core.py`, `api/tests/test_insights_service.py`, `api/tests/test_insights_api.py` (create) | tests |

---

### Task 1: Pure core (`core/insights.py`)

**Files:** Create `api/core/insights.py`; Test: `api/tests/test_insights_core.py`

**Interfaces (Produces):**
- `class ScopeError(Exception)`; `@dataclass(frozen=True) class Scope: kind: str; workspace_ids: frozenset[str] | None` (`None` = every workspace).
- `tour_kind(tour) -> str | None` (`"match"` | `"training"` | None), `tour_start(tour) -> datetime | None` (aware, UTC).
- `window_tours(tours, *, now, days, kind, workspace_ids) -> list[dict]`.
- `resolve_scope(memberships, account_id, requested_workspace_id) -> Scope`.
- `player_competitive(user_id, match_tours, rows) -> dict`, `player_training(user_id, training_tours, rows) -> dict`, `team_competitive(match_tours, rows, top=5) -> list[dict]` (cards), `team_training(training_tours, rows, members, top=5) -> list[dict]` (cards).
- Tours are the MAPPED shape the API returns (`id`, `eventType`, `available.{startDate,endDate}`, `group`, `scores.{home,away}`); rows are stored Participation items (`event_id`, `user_id`, `name`, `attended`, `late`, `yellow_card`, `red_card`, `mvp`, `goals`, `assists`); `members` is `dict[user_id, name]`.

- [ ] **Step 1: Write the failing tests**

```python
# api/tests/test_insights_core.py
from datetime import datetime, timedelta, timezone

import pytest

from core.insights import (
    Scope, ScopeError, player_competitive, player_training, resolve_scope, team_competitive, team_training,
    tour_kind, tour_start, window_tours,
)

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


def ms(days_ago):
    return int((NOW - timedelta(days=days_ago)).timestamp() * 1000)


def tour(tid, kind="match", days_ago=3, group="ws1", scores=None):
    t = {"id": tid, "eventType": kind, "available": {"startDate": ms(days_ago)}, "group": group}
    if scores is not None:
        t["scores"] = scores
    return t


def row(event, user, **kw):
    base = {"event_id": event, "user_id": user, "name": f"N-{user}", "attended": True, "late": False,
            "yellow_card": False, "red_card": False, "mvp": False, "goals": 0, "assists": 0}
    base.update(kw)
    return base


def membership(role="user", ws="ws1", status="active", account="acc1"):
    return {"role": role, "workspace_id": ws, "status": status, "account_id": account}


# ── event helpers ──
def test_tour_kind_accepts_both_spellings_and_ignores_others():
    assert tour_kind({"eventType": "match"}) == "match"
    assert tour_kind({"event_type": "training"}) == "training"
    assert tour_kind({"eventType": "money"}) is None and tour_kind({}) is None


def test_tour_start_understands_epoch_seconds_ms_and_iso():
    s = datetime(2026, 11, 1, 15, 0, tzinfo=timezone.utc)
    assert tour_start({"available": {"startDate": int(s.timestamp())}}) == s
    assert tour_start({"available": {"startDate": int(s.timestamp() * 1000)}}) == s
    assert tour_start({"available": {"startDate": "2026-11-01T10:00:00-05:00"}}) == s
    assert tour_start({"available": {"startDate": "garbage"}}) is None
    assert tour_start({"available": {}}) is None and tour_start({}) is None


def test_window_keeps_past_events_inside_the_window_of_the_right_kind_and_workspace():
    tours = [
        tour("a", days_ago=3), tour("old", days_ago=200), tour("future", days_ago=-2),
        tour("t", "training", 3), tour("other", group="ws2"),
        {"id": "nodate", "eventType": "match", "group": "ws1"},
    ]
    got = window_tours(tours, now=NOW, days=90, kind="match", workspace_ids=frozenset({"ws1"}))
    assert [t["id"] for t in got] == ["a"]
    all_ws = window_tours(tours, now=NOW, days=90, kind="match", workspace_ids=None)
    assert sorted(t["id"] for t in all_ws) == ["a", "other"]


# ── scope ──
def test_admin_sees_the_club_and_can_narrow_to_a_workspace():
    ms_ = [membership("admin", "ws1"), membership("user", "ws2")]
    assert resolve_scope(ms_, "acc1", None) == Scope("account", None)
    assert resolve_scope(ms_, "acc1", "ws2") == Scope("account", frozenset({"ws2"}))


def test_coach_sees_only_the_workspaces_where_they_coach():
    ms_ = [membership("coach", "ws1"), membership("user", "ws2")]
    assert resolve_scope(ms_, "acc1", None) == Scope("workspace", frozenset({"ws1"}))
    assert resolve_scope(ms_, "acc1", "ws1") == Scope("workspace", frozenset({"ws1"}))
    with pytest.raises(ScopeError):
        resolve_scope(ms_, "acc1", "ws2")


def test_a_player_sees_only_themselves():
    scope = resolve_scope([membership("user", "ws1"), membership("user", "ws2")], "acc1", None)
    assert scope == Scope("self", frozenset({"ws1", "ws2"}))
    assert resolve_scope([membership("user", "ws1")], "acc1", "ws1") == Scope("self", frozenset({"ws1"}))
    with pytest.raises(ScopeError):
        resolve_scope([membership("user", "ws1")], "acc1", "ws9")


def test_disabled_missing_and_foreign_memberships_grant_nothing():
    with pytest.raises(ScopeError):
        resolve_scope([membership("admin", status="disabled")], "acc1", None)
    with pytest.raises(ScopeError):
        resolve_scope([membership("admin", account="other")], "acc1", None)
    with pytest.raises(ScopeError):
        resolve_scope([membership("admin", ws=None)], "acc1", None)
    with pytest.raises(ScopeError):
        resolve_scope([], "acc1", None)


def test_a_membership_without_status_counts_as_active():
    m = {"role": "coach", "workspace_id": "ws1"}
    assert resolve_scope([m], "acc1", None).kind == "workspace"


def test_admin_requested_workspace_is_not_checked_against_memberships():
    assert resolve_scope([membership("admin", "ws1")], "acc1", "wsX") == Scope("account", frozenset({"wsX"}))


# ── player cards ──
def test_player_competitive_counts_only_their_rows_and_matches_in_scope():
    matches = [tour("m1"), tour("m2"), tour("m3")]
    rows = [
        row("m1", "u1", goals=2, assists=1, mvp=True, yellow_card=True),
        row("m2", "u1", attended=False, goals=5),          # did not attend: contributes nothing
        row("m3", "u2", goals=9),                           # someone else
        row("zzz", "u1", goals=7),                          # event outside the matches given
    ]
    card = player_competitive("u1", matches, rows)
    assert card == {"matchesTotal": 3, "matchesPlayed": 1, "goals": 2, "assists": 1, "mvp": 1,
                    "yellowCards": 1, "redCards": 0, "goalsPerMatch": 2.0}


def test_player_competitive_with_nothing_is_zeros_not_a_crash():
    assert player_competitive("u1", [], []) == {"matchesTotal": 0, "matchesPlayed": 0, "goals": 0, "assists": 0,
                                                "mvp": 0, "yellowCards": 0, "redCards": 0, "goalsPerMatch": 0.0}


def test_player_training_attendance_and_lateness():
    sessions = [tour("t1", "training"), tour("t2", "training"), tour("t3", "training"), tour("t4", "training")]
    rows = [row("t1", "u1"), row("t2", "u1", late=True), row("t3", "u1", attended=False)]
    assert player_training("u1", sessions, rows) == {"sessionsTotal": 4, "sessionsAttended": 2,
                                                     "attendancePct": 50, "late": 1}
    assert player_training("u1", [], []) == {"sessionsTotal": 0, "sessionsAttended": 0, "attendancePct": 0, "late": 0}


# ── team cards ──
def test_team_competitive_record_and_rankings():
    matches = [tour("m1", scores={"home": 3, "away": 1}), tour("m2", scores={"home": 1, "away": 1}),
               tour("m3", scores={"home": 0, "away": 2}), tour("m4")]
    rows = [
        row("m1", "u1", goals=2, assists=1, mvp=True), row("m2", "u1", goals=1),
        row("m1", "u2", goals=1, assists=3, yellow_card=True), row("m3", "u3", red_card=True, yellow_card=True),
        row("m1", "u4", attended=False, goals=9),
    ]
    cards = {c["id"]: c for c in team_competitive(matches, rows, top=2)}
    assert cards["team_record"]["stats"] == {"played": 4, "wins": 1, "draws": 2, "losses": 1,
                                             "goalsFor": 4, "goalsAgainst": 4}
    assert [r["userId"] for r in cards["top_scorers"]["rows"]] == ["u1", "u2"]
    assert cards["top_scorers"]["rows"][0] == {"userId": "u1", "name": "N-u1", "goals": 3, "assists": 1}
    assert [r["userId"] for r in cards["top_assists"]["rows"]] == ["u2", "u1"]
    assert cards["discipline"]["rows"][0] == {"userId": "u3", "name": "N-u3", "yellowCards": 1, "redCards": 1}
    assert cards["mvp"]["rows"] == [{"userId": "u1", "name": "N-u1", "mvp": 1}]


def test_team_competitive_with_no_data_is_empty_not_a_crash():
    cards = {c["id"]: c for c in team_competitive([], [])}
    assert cards["team_record"]["stats"]["played"] == 0
    assert cards["top_scorers"]["rows"] == [] and cards["discipline"]["rows"] == []


def test_team_training_measures_against_the_roster():
    sessions = [tour("t1", "training"), tour("t2", "training")]
    rows = [row("t1", "u1"), row("t2", "u1"), row("t1", "u2")]
    members = {"u1": "Ana", "u2": "Beto", "u3": "Cris"}      # u3 never signed up
    cards = {c["id"]: c for c in team_training(sessions, rows, members, top=2)}
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 2, "membersTracked": 3,
                                                    "averageAttendancePct": 50}
    assert cards["lowest_attendance"]["rows"][0] == {"userId": "u3", "name": "Cris", "attended": 0, "total": 2, "pct": 0}
    assert [r["userId"] for r in cards["highest_attendance"]["rows"]] == ["u1", "u2"]


def test_team_training_without_sessions_or_members_does_not_divide_by_zero():
    cards = {c["id"]: c for c in team_training([], [], {})}
    assert cards["attendance_summary"]["stats"] == {"sessionsTotal": 0, "membersTracked": 0, "averageAttendancePct": 0}
    cards = {c["id"]: c for c in team_training([], [], {"u1": "Ana"})}
    assert cards["lowest_attendance"]["rows"] == [{"userId": "u1", "name": "Ana", "attended": 0, "total": 0, "pct": 0}]
```

NOTE on the test `test_player_competitive_counts_only_their_rows_and_matches_in_scope`: a Participation with `attended=False` means the player did not attend; their goals/cards in that row are NOT counted (a player who did not attend cannot have scored). `matchesPlayed` counts rows with `attended=True` for events in the given matches. The expected values above encode this: only row `m1` counts (goals 2, assists 1, mvp 1, yellow 1). Rows for events not in `match_tours` are ignored.

- [ ] **Step 2: Run to verify it fails** (`ModuleNotFoundError: No module named 'core.insights'`).
- [ ] **Step 3: Implement**

```python
# api/core/insights.py
"""Pillar insights: pure functions that turn tours and Participation rows into role-shaped cards.

No I/O. Tours are the mapped shape the API returns; rows are stored Participation items. A player who did not attend
(`attended` False) contributes nothing to attendance or stats. Win/draw/loss follows the existing dashboards: `scores.home`
is the club, and a past match left at the default 0-0 is a draw.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

BOGOTA = ZoneInfo("America/Bogota")  # naive ISO dates are club-local, as in the votation reader


class ScopeError(Exception):
    """The caller has no active membership, or asked for a workspace outside their scope."""


@dataclass(frozen=True)
class Scope:
    kind: str                                   # "account" | "workspace" | "self"
    workspace_ids: frozenset[str] | None        # None = every workspace of the account


def tour_kind(tour: dict[str, Any]) -> str | None:
    kind = tour.get("eventType") or tour.get("event_type")
    return kind if kind in ("match", "training") else None


def tour_start(tour: dict[str, Any]) -> datetime | None:
    raw = (tour.get("available") or {}).get("startDate")
    if raw is None or isinstance(raw, bool):
        return None
    try:
        number = float(raw)
        if number > 1e10:
            number /= 1000.0
        return datetime.fromtimestamp(number, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    try:
        parsed = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    parsed = parsed if parsed.tzinfo else parsed.replace(tzinfo=BOGOTA)
    return parsed.astimezone(timezone.utc)


def window_tours(tours: Iterable[dict[str, Any]], *, now: datetime, days: int, kind: str,
                 workspace_ids: frozenset[str] | None) -> list[dict[str, Any]]:
    """Past events of `kind`, inside the last `days` days, in the given workspaces (None = all)."""
    since = now - timedelta(days=days)
    out = []
    for tour in tours:
        if tour_kind(tour) != kind:
            continue
        if workspace_ids is not None and tour.get("group") not in workspace_ids:
            continue
        start = tour_start(tour)
        if start is None or start > now or start < since:
            continue
        out.append(tour)
    return out


def _active(memberships: Iterable[dict[str, Any]], account_id: str) -> list[dict[str, Any]]:
    return [
        m for m in memberships
        if m.get("status", "active") == "active" and m.get("workspace_id")
        and m.get("account_id") in (None, account_id)
    ]


def resolve_scope(memberships: Iterable[dict[str, Any]], account_id: str, requested_workspace_id: str | None) -> Scope:
    """What the caller may see, from their ACTIVE memberships only. `requested_workspace_id` can only narrow it."""
    active = _active(memberships, account_id)
    if not active:
        raise ScopeError("no active membership in this account")
    if any(m.get("role") == "admin" for m in active):
        return Scope("account", frozenset({requested_workspace_id}) if requested_workspace_id else None)
    coached = frozenset(m["workspace_id"] for m in active if m.get("role") == "coach")
    if coached:
        if requested_workspace_id and requested_workspace_id not in coached:
            raise ScopeError("workspace outside your scope")
        return Scope("workspace", frozenset({requested_workspace_id}) if requested_workspace_id else coached)
    mine = frozenset(m["workspace_id"] for m in active)
    if requested_workspace_id and requested_workspace_id not in mine:
        raise ScopeError("workspace outside your scope")
    return Scope("self", frozenset({requested_workspace_id}) if requested_workspace_id else mine)


def _ints(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _rows_for(events: Iterable[dict[str, Any]], rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = {t.get("id") for t in events}
    return [r for r in rows if r.get("event_id") in ids and r.get("attended")]


def _pct(part: int, total: int) -> int:
    return round(part * 100 / total) if total else 0


def player_competitive(user_id: str, match_tours: list[dict[str, Any]], rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    mine = [r for r in _rows_for(match_tours, rows) if r.get("user_id") == user_id]
    played = len(mine)
    goals = sum(_ints(r.get("goals")) for r in mine)
    return {
        "matchesTotal": len(match_tours), "matchesPlayed": played, "goals": goals,
        "assists": sum(_ints(r.get("assists")) for r in mine), "mvp": sum(1 for r in mine if r.get("mvp")),
        "yellowCards": sum(1 for r in mine if r.get("yellow_card")), "redCards": sum(1 for r in mine if r.get("red_card")),
        "goalsPerMatch": round(goals / played, 2) if played else 0.0,
    }


def player_training(user_id: str, training_tours: list[dict[str, Any]], rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    mine = [r for r in _rows_for(training_tours, rows) if r.get("user_id") == user_id]
    total = len(training_tours)
    return {"sessionsTotal": total, "sessionsAttended": len(mine), "attendancePct": _pct(len(mine), total),
            "late": sum(1 for r in mine if r.get("late"))}


def _per_user(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        uid = r.get("user_id")
        if not uid:
            continue
        agg = out.setdefault(uid, {"userId": uid, "name": r.get("name") or "", "goals": 0, "assists": 0, "mvp": 0,
                                   "yellowCards": 0, "redCards": 0})
        agg["goals"] += _ints(r.get("goals"))
        agg["assists"] += _ints(r.get("assists"))
        agg["mvp"] += 1 if r.get("mvp") else 0
        agg["yellowCards"] += 1 if r.get("yellow_card") else 0
        agg["redCards"] += 1 if r.get("red_card") else 0
    return out


def _outcome(scores: dict[str, Any]) -> tuple[str, int, int]:
    home, away = _ints(scores.get("home")), _ints(scores.get("away"))
    return ("win" if home > away else "loss" if home < away else "draw"), home, away


def team_competitive(match_tours: list[dict[str, Any]], rows: Iterable[dict[str, Any]], top: int = 5) -> list[dict[str, Any]]:
    wins = draws = losses = gf = ga = 0
    for t in match_tours:
        outcome, home, away = _outcome(t.get("scores") or {})
        wins += outcome == "win"
        draws += outcome == "draw"
        losses += outcome == "loss"
        gf, ga = gf + home, ga + away
    people = list(_per_user(_rows_for(match_tours, rows)).values())

    def ranking(card_id, sort_key, keep, fields):
        ranked = sorted((p for p in people if keep(p)), key=sort_key)
        return {"id": card_id, "kind": "ranking",
                "rows": [{"userId": p["userId"], "name": p["name"], **{f: p[f] for f in fields}} for p in ranked[:top]]}

    return [
        {"id": "team_record", "kind": "stats", "stats": {"played": len(match_tours), "wins": wins, "draws": draws,
                                                          "losses": losses, "goalsFor": gf, "goalsAgainst": ga}},
        ranking("top_scorers", lambda p: (-p["goals"], -p["assists"], p["userId"]), lambda p: p["goals"] > 0,
                ("goals", "assists")),
        ranking("top_assists", lambda p: (-p["assists"], -p["goals"], p["userId"]), lambda p: p["assists"] > 0,
                ("assists", "goals")),
        ranking("discipline", lambda p: (-p["redCards"], -p["yellowCards"], p["userId"]),
                lambda p: p["redCards"] or p["yellowCards"], ("yellowCards", "redCards")),
        ranking("mvp", lambda p: (-p["mvp"], p["userId"]), lambda p: p["mvp"] > 0, ("mvp",)),
    ]


def team_training(training_tours: list[dict[str, Any]], rows: Iterable[dict[str, Any]], members: dict[str, str],
                  top: int = 5) -> list[dict[str, Any]]:
    total = len(training_tours)
    attended: dict[str, int] = {}
    for r in _rows_for(training_tours, rows):
        attended[r.get("user_id")] = attended.get(r.get("user_id"), 0) + 1
    table = [{"userId": uid, "name": name, "attended": attended.get(uid, 0), "total": total,
              "pct": _pct(attended.get(uid, 0), total)} for uid, name in members.items()]
    avg = round(sum(r["pct"] for r in table) / len(table)) if table else 0
    lowest = sorted(table, key=lambda r: (r["pct"], r["userId"]))[:top]
    highest = sorted(table, key=lambda r: (-r["pct"], r["userId"]))[:top]
    return [
        {"id": "attendance_summary", "kind": "stats",
         "stats": {"sessionsTotal": total, "membersTracked": len(table), "averageAttendancePct": avg}},
        {"id": "lowest_attendance", "kind": "ranking", "rows": lowest},
        {"id": "highest_attendance", "kind": "ranking", "rows": highest},
    ]
```

- [ ] **Step 4: Run to verify it passes** (`tests/test_insights_core.py`).
- [ ] **Step 5: Commit** `git add api/core/insights.py api/tests/test_insights_core.py && git commit -m "feat(api): pure pillar insights core (scope, window, player and team cards)"`.

---

### Task 2: `InsightsService`

**Files:** Create `api/services/insights_service.py`; Test: `api/tests/test_insights_service.py`

**Interfaces:**
- Consumes: Task 1; `membership_svc.get_user_account_memberships(user_id, account_id) -> list[dict]`; `tour_svc.list_tours(account_id) -> list[dict]` (mapped tours); `participation_repo.list_by_user(user_id, account_id)` and `list_by_account(account_id)`; `user_svc.list_users(account_id, group=None, include_disabled=False) -> list[dict]` (each with `id`, `name`).
- Produces: `class UnknownPillar(Exception)`; `InsightsService(tour_svc, participation_repo, user_svc, membership_svc, clock=lambda: datetime.now(timezone.utc))` with `get(pillar, *, user_id, account_id, workspace_id=None, days=90) -> dict` returning `{"pillar", "scope": {"kind", "workspaceIds"}, "windowDays", "generatedAt", "cards": [...]}`; raises `ScopeError` (from core) for scope problems and `UnknownPillar` for anything but `competitive` / `training`.

- [ ] **Step 1: Write the failing tests** (fakes only; build tours with the same helpers as Task 1). Cover, with literal expectations: (a) a player asking `competitive` gets ONE card `player` with only their own numbers and the response contains no other user id or name anywhere (`json.dumps` the response and assert the other user's id/name are absent); the repo method used for a player is `list_by_user`, and `list_by_account` is NOT called (use a fake that raises on it); (b) a coach gets the team cards for their workspace and training cards measured against the roster from `list_users(group=...)`; (c) an admin with no `workspace_id` gets account scope and `list_users` is called with `group=None`; with `workspace_id` it is narrowed; (d) a coach asking for another workspace raises `ScopeError`; (e) `training` for a player gives card `attendance`; (f) `UnknownPillar` for `financial` and for garbage; (g) future events, old events and other-workspace events do not affect the numbers; (h) `days` is passed through to the window; (i) the response is JSON-serializable (no Decimal left: coerce).
- [ ] **Step 2: Run to verify it fails** (`ModuleNotFoundError: services.insights_service`).
- [ ] **Step 3: Implement**

```python
# api/services/insights_service.py
"""Role-scoped pillar insights. Scope comes ONLY from the caller's memberships (read from DynamoDB)."""
from datetime import datetime, timezone
from typing import Any, Callable

from core.insights import (
    ScopeError, Scope, player_competitive, player_training, resolve_scope, team_competitive, team_training, window_tours,
)

PILLARS = ("competitive", "training")
KIND = {"competitive": "match", "training": "training"}


class UnknownPillar(Exception):
    pass


class InsightsService:
    def __init__(self, tour_svc, participation_repo, user_svc, membership_svc,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._tours = tour_svc
        self._participations = participation_repo
        self._users = user_svc
        self._memberships = membership_svc
        self._clock = clock

    def get(self, pillar: str, *, user_id: str, account_id: str, workspace_id: str | None = None,
            days: int = 90) -> dict[str, Any]:
        if pillar not in PILLARS:
            raise UnknownPillar(pillar)
        scope = resolve_scope(self._memberships.get_user_account_memberships(user_id, account_id), account_id, workspace_id)
        now = self._clock()
        tours = window_tours(self._tours.list_tours(account_id), now=now, days=days, kind=KIND[pillar],
                             workspace_ids=scope.workspace_ids)
        if scope.kind == "self":
            rows = self._participations.list_by_user(user_id, account_id)
            cards = self._self_cards(pillar, user_id, tours, rows)
        else:
            rows = self._participations.list_by_account(account_id)
            cards = self._team_cards(pillar, tours, rows, account_id, scope)
        return {
            "pillar": pillar,
            "scope": {"kind": scope.kind, "workspaceIds": sorted(scope.workspace_ids) if scope.workspace_ids else None},
            "windowDays": days,
            "generatedAt": now.isoformat(),
            "cards": cards,
        }

    @staticmethod
    def _self_cards(pillar, user_id, tours, rows):
        if pillar == "competitive":
            return [{"id": "player", "kind": "stats", "stats": player_competitive(user_id, tours, rows)}]
        return [{"id": "attendance", "kind": "stats", "stats": player_training(user_id, tours, rows)}]

    def _team_cards(self, pillar, tours, rows, account_id, scope: Scope):
        if pillar == "competitive":
            return team_competitive(tours, rows)
        return team_training(tours, rows, self._roster(account_id, scope))

    def _roster(self, account_id: str, scope: Scope) -> dict[str, str]:
        groups = [None] if scope.workspace_ids is None else sorted(scope.workspace_ids)
        roster: dict[str, str] = {}
        for group in groups:
            for user in self._users.list_users(account_id, group=group, include_disabled=False):
                roster[user["id"]] = user.get("name") or ""
        return roster
```
  Adjust only what the tests require; keep the scope rule exactly as `resolve_scope` returns it.
- [ ] **Step 4: Run to verify it passes** (the new file, then the whole suite).
- [ ] **Step 5: Commit** `git add api/services/insights_service.py api/tests/test_insights_service.py && git commit -m "feat(api): InsightsService (scope from memberships, cards from tours and Participation)"`.

---

### Task 3: Router, DI, app wiring

**Files:** Create `api/api/insights.py`; Modify `api/di.py`, `api/app.py`, `api/tests/test_product_routes.py`; Test: `api/tests/test_insights_api.py`

**Interfaces:** `GET /insights/{pillar}?workspace_id=&days=` -> the dict of Task 2. Status codes: 200; 403 `ScopeError` (detail "You do not have access to that scope."); 404 `UnknownPillar`; 503 when Participation is not configured. `di.get_insights_service() -> InsightsService | None` (None when `PARTICIPATION_TABLE_NAME` is unset; build `ParticipationRepo()` lazily inside a try like `get_participation_sync`).

- [ ] **Step 1: Write the failing tests** with `TestClient(app)` and `app.dependency_overrides` (copy the override pattern of `tests/finance/test_review_account.py`: override `auth.get_current_user` -> `{"sub": "u1"}`, `auth.get_account_id`, `auth.get_account_role` -> "user", and `di.get_insights_service` with a fake service). Cases: 200 passes `user_id`, `account_id`, `workspace_id`, `days` through and returns the fake's dict; `days=3` and `days=400` are 422; `ScopeError` -> 403; `UnknownPillar` -> 404; service `None` -> 503; the route is attached under the club product guard (a tournament account in enforce mode gets 403: monkeypatch `PRODUCT_ENFORCEMENT=enforce` and override `get_account_service`, see `tests/test_require_product.py`).
- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement**

```python
# api/api/insights.py
"""Pillar insights: role-scoped cards (competitive, training). Read-only."""
from fastapi import APIRouter, Depends, HTTPException, Query

from auth import PermissionChecker, get_account_id, get_current_user
from core.insights import ScopeError
from di import get_insights_service
from services.insights_service import InsightsService, UnknownPillar

router = APIRouter(prefix="/insights", tags=["insights"])
ALL_ROLES = PermissionChecker(required_permissions=["admin", "coach", "user"])


@router.get("/{pillar}", dependencies=[Depends(ALL_ROLES)])
async def get_insights(
    pillar: str,
    workspace_id: str | None = Query(None),
    days: int = Query(90, ge=7, le=365),
    user: dict = Depends(get_current_user),
    account_id: str = Depends(get_account_id),
    svc: InsightsService | None = Depends(get_insights_service),
):
    if svc is None:
        raise HTTPException(status_code=503, detail="Insights are not available: Participation is not configured.")
    try:
        return svc.get(pillar, user_id=user["sub"], account_id=account_id, workspace_id=workspace_id, days=days)
    except UnknownPillar:
        raise HTTPException(status_code=404, detail="Unknown pillar.")
    except ScopeError:
        raise HTTPException(status_code=403, detail="You do not have access to that scope.")
```

  In `api/di.py` add `get_insights_service()` next to `get_participation_reads()`: env check, then lazily import `InsightsService` and `ParticipationRepo`, build `InsightsService(get_tour_service(), ParticipationRepo(), get_user_service(), get_membership_service())`, log a warning and return None if anything raises. In `api/app.py` import the router and `app.include_router(insights_router, dependencies=CLUB_ONLY)`; add `"/insights"` to `CLUB_GUARDED` in `api/tests/test_product_routes.py`.
- [ ] **Step 4: Run to verify it passes** (new file, `tests/test_product_routes.py`, whole suite).
- [ ] **Step 5: Commit** `git add api/api/insights.py api/di.py api/app.py api/tests/test_product_routes.py api/tests/test_insights_api.py && git commit -m "feat(api): GET /insights/{pillar} (competitive, training), club-only, scoped by membership"`.

---

### Task 4: Docs

**Files:** Modify `ARCHITECTURE.md`

- [ ] **Step 1:** Add a "Pillar insights (v1)" subsection: the endpoint and parameters, the scope rules (admin = club, coach = their workspaces, player = self; `workspace_id` can only narrow), the cards per pillar and role (list the card ids from Task 1), the data sources (Participation + Tour; 503 without Participation), the window rule (past events, last `days`), the win/draw/loss convention, that `financial` is not available yet (404), and that numbers come from the Participation mirror so a drift (see the reconcile) shows up as a difference against the tour screens. Verify every name against the code.
- [ ] **Step 2: Commit** `git add ARCHITECTURE.md && git commit -m "docs: document the pillar insights API"`.

---

## Rollout (controller)

Push, PR to `develop`, CI, merge, release to `main` (API-only: the Deploy API gate runs the API deploy). Verify: Lambda `Successful`; invoke the prod Lambda directly with a synthetic API Gateway event for `GET /insights/competitive` WITHOUT a token and confirm 401/403 (the route is protected), and run a read-only in-process check of `InsightsService` against prod data with a fake membership resolver (both tables exported, nothing written) to confirm the numbers look sane against the existing dashboards for the same workspace.

## Self-Review

- **Spec coverage:** pillar read layer (4.5): server-scoped, role-shaped, one endpoint per pillar; role table: player self, coach workspace, admin club (the spec's workspace-admin row was merged into club-admin by the owner's finance decision). Financial pillar deliberately a later plan.
- **Placeholders:** none.
- **Type consistency:** `Scope(kind, workspace_ids)`, `resolve_scope(memberships, account_id, requested)`, card ids and fields match between the tests, the pure functions and the service.
- **Known limits:** the roster for training attendance comes from `list_users` (a Cognito call per workspace, as the existing analytics do); a coach who is also a player sees team cards, not personal ones (they can be added as a `player` card later); numbers depend on the Participation mirror staying in sync (reconcile).
