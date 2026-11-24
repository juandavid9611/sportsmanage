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
    ids = {t["id"] for t in events if t.get("id")}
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
                  top: int = 5, member_workspaces: dict[str, frozenset[str]] | None = None) -> list[dict[str, Any]]:
    """Attendance per member. With `member_workspaces`, each member is measured against the sessions of their own
    workspaces only (no entry = 0 sessions), and only attendance at those sessions counts; without it, against
    every session. Members with no sessions to measure are not tracked (left out of the average and rankings)."""
    total = len(training_tours)
    group_of = {t["id"]: t.get("group") for t in training_tours if t.get("id")}
    attended: dict[str, int] = {}
    for r in _rows_for(training_tours, rows):
        uid = r.get("user_id")
        if member_workspaces is not None and group_of.get(r.get("event_id")) not in (member_workspaces.get(uid) or ()):
            continue
        attended[uid] = attended.get(uid, 0) + 1

    def own_total(uid: str) -> int:
        if member_workspaces is None:
            return total
        mine = member_workspaces.get(uid) or frozenset()
        return sum(1 for t in training_tours if t.get("group") in mine)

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
