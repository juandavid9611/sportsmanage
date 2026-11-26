"""Pillar insights: pure functions that turn club Events and Participation rows into role-shaped cards.

No I/O. Events are stored Event items (core/events.py); rows are stored Participation items. A player who did not attend
(`attended` False) contributes nothing to attendance or stats. Win/draw/loss follows the existing dashboards: `scores.home`
is the club, and a past match left at the default 0-0 is a draw.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Iterable

from core.events import to_utc_iso


class ScopeError(Exception):
    """The caller has no active membership, or asked for a workspace outside their scope."""


@dataclass(frozen=True)
class Scope:
    kind: str                                   # "account" | "workspace" | "self"
    workspace_ids: frozenset[str] | None        # None = every workspace of the account


def event_kind(event: dict[str, Any]) -> str | None:
    kind = event.get("type")
    return kind if kind in ("match", "training") else None


def event_start(event: dict[str, Any]) -> datetime | None:
    """`start_at` (ISO-8601 UTC; any form to_utc_iso reads: epoch s/ms, ISO, naive = America/Bogota)."""
    instant = to_utc_iso(event.get("start_at"))
    return datetime.fromisoformat(instant) if instant else None


def window_events(events: Iterable[dict[str, Any]], *, now: datetime, days: int, kind: str,
                  workspace_ids: frozenset[str] | None) -> list[dict[str, Any]]:
    """Past events of `kind`, inside the last `days` days, in the given workspaces (None = all)."""
    since = now - timedelta(days=days)
    out = []
    for event in events:
        if event_kind(event) != kind:
            continue
        if workspace_ids is not None and event.get("workspace_id") not in workspace_ids:
            continue
        start = event_start(event)
        if start is None or start > now or start < since:
            continue
        out.append(event)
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
    ids = {t["id"] for t in events if t.get("id")}
    return [r for r in rows if r.get("event_id") in ids and r.get("attended")]


def _pct(part: int, total: int) -> int:
    return round(part * 100 / total) if total else 0


def player_competitive(user_id: str, match_events: list[dict[str, Any]], rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    mine = [r for r in _rows_for(match_events, rows) if r.get("user_id") == user_id]
    played = len(mine)
    goals = sum(_ints(r.get("goals")) for r in mine)
    return {
        "matchesTotal": len(match_events), "matchesPlayed": played, "goals": goals,
        "assists": sum(_ints(r.get("assists")) for r in mine), "mvp": sum(1 for r in mine if r.get("mvp")),
        "yellowCards": sum(1 for r in mine if r.get("yellow_card")), "redCards": sum(1 for r in mine if r.get("red_card")),
        "goalsPerMatch": round(goals / played, 2) if played else 0.0,
    }


def player_training(user_id: str, training_events: list[dict[str, Any]], rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    mine = [r for r in _rows_for(training_events, rows) if r.get("user_id") == user_id]
    total = len(training_events)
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


def team_competitive(match_events: list[dict[str, Any]], rows: Iterable[dict[str, Any]], top: int = 5) -> list[dict[str, Any]]:
    wins = draws = losses = gf = ga = 0
    for t in match_events:
        outcome, home, away = _outcome(t.get("scores") or {})
        wins += outcome == "win"
        draws += outcome == "draw"
        losses += outcome == "loss"
        gf, ga = gf + home, ga + away
    people = list(_per_user(_rows_for(match_events, rows)).values())

    def ranking(card_id, sort_key, keep, fields):
        ranked = sorted((p for p in people if keep(p)), key=sort_key)
        return {"id": card_id, "kind": "ranking",
                "rows": [{"userId": p["userId"], "name": p["name"], **{f: p[f] for f in fields}} for p in ranked[:top]]}

    return [
        {"id": "team_record", "kind": "stats", "stats": {"played": len(match_events), "wins": wins, "draws": draws,
                                                          "losses": losses, "goalsFor": gf, "goalsAgainst": ga}},
        ranking("top_scorers", lambda p: (-p["goals"], -p["assists"], p["userId"]), lambda p: p["goals"] > 0,
                ("goals", "assists")),
        ranking("top_assists", lambda p: (-p["assists"], -p["goals"], p["userId"]), lambda p: p["assists"] > 0,
                ("assists", "goals")),
        ranking("discipline", lambda p: (-p["redCards"], -p["yellowCards"], p["userId"]),
                lambda p: p["redCards"] or p["yellowCards"], ("yellowCards", "redCards")),
        ranking("mvp", lambda p: (-p["mvp"], p["userId"]), lambda p: p["mvp"] > 0, ("mvp",)),
    ]


def team_training(training_events: list[dict[str, Any]], rows: Iterable[dict[str, Any]], members: dict[str, str],
                  top: int = 5, member_workspaces: dict[str, frozenset[str]] | None = None) -> list[dict[str, Any]]:
    """Attendance per member. With `member_workspaces`, each member is measured against the sessions of their own
    workspaces only (no entry = 0 sessions), and only attendance at those sessions counts; without it, against
    every session. Members with no sessions to measure are not tracked (left out of the average and rankings)."""
    total = len(training_events)
    group_of = {t["id"]: t.get("workspace_id") for t in training_events if t.get("id")}
    attended: dict[str, int] = {}
    for r in _rows_for(training_events, rows):
        uid = r.get("user_id")
        if member_workspaces is not None and group_of.get(r.get("event_id")) not in (member_workspaces.get(uid) or ()):
            continue
        attended[uid] = attended.get(uid, 0) + 1

    def own_total(uid: str) -> int:
        if member_workspaces is None:
            return total
        mine = member_workspaces.get(uid) or frozenset()
        return sum(1 for t in training_events if t.get("workspace_id") in mine)

    table = [{"userId": uid, "name": name, "attended": attended.get(uid, 0), "total": own_total(uid),
              "pct": _pct(attended.get(uid, 0), own_total(uid))} for uid, name in members.items()]
    table = [r for r in table if r["total"] > 0]
    avg = round(sum(r["pct"] for r in table) / len(table)) if table else 0
    lowest = sorted(table, key=lambda r: (r["pct"], r["userId"]))[:top]
    highest = sorted(table, key=lambda r: (-r["pct"], r["userId"]))[:top]
    return [
        {"id": "attendance_summary", "kind": "stats",
         "stats": {"sessionsTotal": total, "membersTracked": len(table), "averageAttendancePct": avg}},
        {"id": "lowest_attendance", "kind": "ranking", "rows": lowest},
        {"id": "highest_attendance", "kind": "ranking", "rows": highest},
    ]


def _label(registry: dict[str, Any], key: Any) -> str:
    """Display name from a registry whose values are either the name or a dict with `name`."""
    entry = registry.get(key)
    name = entry.get("name") if isinstance(entry, dict) else entry
    return name if isinstance(name, str) else ""


def competition_records(match_events: Iterable[dict[str, Any]], competitions_by_id: dict[str, Any],
                        now: datetime | None = None) -> list[dict[str, Any]]:
    """Played/W/D/L/goals per competition. Same counting as `team_competitive`'s team_record (`_outcome`; the caller
    already passes past, detailed matches). Only events with a `competition_id` and a recorded `scores` object count;
    with `now`, events starting after it are skipped too."""
    acc: dict[str, dict[str, Any]] = {}
    for event in match_events:
        comp_id = event.get("competition_id")
        if not comp_id or not isinstance(event.get("scores"), dict):
            continue
        if now is not None:
            start = event_start(event)
            if start is not None and start > now:
                continue
        outcome, home, away = _outcome(event["scores"])
        row = acc.setdefault(comp_id, {"competitionId": comp_id, "name": _label(competitions_by_id, comp_id),
                                       "played": 0, "wins": 0, "draws": 0, "losses": 0, "goalsFor": 0,
                                       "goalsAgainst": 0})
        row["played"] += 1
        row[{"win": "wins", "draw": "draws", "loss": "losses"}[outcome]] += 1
        row["goalsFor"] += home
        row["goalsAgainst"] += away
    return sorted(acc.values(), key=lambda r: (-r["played"], r["name"], r["competitionId"]))


def training_load(training_events: Iterable[dict[str, Any]], workspaces_by_id: dict[str, Any],
                  days: int) -> list[dict[str, Any]]:
    """Training sessions per workspace over a window of `days` days (events already windowed by the caller).
    Every known workspace is listed, with 0 when it had none; `perWeek` = sessions / (days / 7), 0.0 if days <= 0."""
    counts: dict[str, int] = {ws_id: 0 for ws_id in workspaces_by_id}
    for event in training_events:
        ws_id = event.get("workspace_id")
        if ws_id:
            counts[ws_id] = counts.get(ws_id, 0) + 1
    weeks = days / 7 if days and days > 0 else 0
    rows = [{"workspaceId": ws_id, "name": _label(workspaces_by_id, ws_id), "sessions": n,
             "perWeek": round(n / weeks, 1) if weeks else 0.0} for ws_id, n in counts.items()]
    return sorted(rows, key=lambda r: (-r["sessions"], r["name"], r["workspaceId"]))
