"""Sporting career ("trayectoria"): a person's whole history in the club, as a player and as a coach (DT).

Pure functions only, no I/O. Inputs are stored items: Events (core/events.py), Participation rows
(core/participation.py), ClubTournament rows (competitions), ClubRosterEntry rows and Workspace rows.

Rules (they read only what the club already records; nothing new is stored):

- A match is an Event of type `match` (a `friendly` is one too) whose start is not in the future.
- PLAYER. A row of the person on a match counts when they were called up (`called_up`) or attended (`attended`
  True). Of those, the match counts as PLAYED when they attended, had minutes, or started (`lineup_status`
  "starter"). A "dio aviso" (`attended` False) without minutes is not played. Stats (goals, assists, cards, MVP,
  late) are summed over the counted rows. Unlike the insights cards (a window, attendance records only), the career
  is the full history and also counts call-ups, because minutes and Titular/Suplente live on the call-up.
- COACH. The person is in the match's `staff` (the "Cuerpo técnico" of the event, user ids).
- RESULT. `scores.home` is the club (as in the insights). A result is read only on events that `has_details`: a
  competition match created off the calendar keeps the default 0-0 and has no result until it gets details.
- Competitions: every competition the person was rostered in (even without matches yet) plus every competition of
  a counted match. Matches without a competition (friendlies, loose matches) are grouped under `competitionId` None.
"""
from datetime import datetime
from decimal import Decimal
from typing import Any, Iterable

from core.events import BOGOTA, has_details, to_utc_iso

RESULTS = ("win", "draw", "loss")


# ── access ──

SCOPE_ALL = None  # every workspace of the account


def viewer_scope(viewer_id: str, target_id: str, viewer_memberships: Iterable[dict[str, Any]],
                 account_id: str) -> frozenset[str] | None | bool:
    """What a viewer may see of a career: SCOPE_ALL (None) for the person and for an active admin of the account; the
    workspaces where the viewer is an ACTIVE coach for a coach (a coach can be coach of one or several categories, and
    it follows the role and status of each membership); False for anyone else."""
    if viewer_id and viewer_id == target_id:
        return SCOPE_ALL
    active = [m for m in viewer_memberships
              if m.get("status", "active") == "active" and m.get("account_id") in (None, account_id)]
    if any(m.get("role") == "admin" for m in active):
        return SCOPE_ALL
    coached = frozenset(m["workspace_id"] for m in active if m.get("role") == "coach" and m.get("workspace_id"))
    return coached or False


def coach_may_view(scope: frozenset[str], target_memberships: Iterable[dict[str, Any]],
                   career: dict[str, Any]) -> bool:
    """A coach reads a person who is (or was) in one of the categories they coach: a membership row there (active or
    not), or any record there (a match, a roster entry, a match they were staff of), so deleting a membership does not
    hide the history the coach shared with them."""
    theirs = {m.get("workspace_id") for m in target_memberships}
    return bool(scope & theirs) or not is_empty(career)


def is_empty(career: dict[str, Any]) -> bool:
    return not career["player"]["competitions"] and not career["coach"]["competitions"]


# ── helpers ──

def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def plain(value: Any) -> Any:
    """JSON-safe copy: DynamoDB Decimals become int (whole) or float."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def _start(event: dict[str, Any]) -> datetime | None:
    instant = to_utc_iso(event.get("start_at"))
    return datetime.fromisoformat(instant) if instant else None


def past_matches(events: Iterable[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Match events (friendlies included) that already started, oldest first."""
    out = []
    for event in events:
        if event.get("type") != "match":
            continue
        start = _start(event)
        if start is None or start > now:
            continue
        out.append(event)
    out.sort(key=lambda e: (_start(e), e.get("id", "")))
    return out


def match_result(event: dict[str, Any]) -> dict[str, Any] | None:
    """{goalsFor, goalsAgainst, result} for a match with details; None when it has no result."""
    if not has_details(event):
        return None
    scores = event.get("scores") or {}
    gf, ga = _int(scores.get("home")), _int(scores.get("away"))
    return {"goalsFor": gf, "goalsAgainst": ga, "result": "win" if gf > ga else "loss" if gf < ga else "draw"}


def _match_base(event: dict[str, Any]) -> dict[str, Any]:
    result = match_result(event)
    start = _start(event)
    return {
        "eventId": event["id"],
        "startAt": start.isoformat() if start else None,
        "category": event.get("category") or "match",
        "opponent": event.get("opponent") or event.get("title") or "",
        "competitionId": event.get("competition_id"),
        "workspaceId": event.get("workspace_id"),
        "goalsFor": result["goalsFor"] if result else None,
        "goalsAgainst": result["goalsAgainst"] if result else None,
        "result": result["result"] if result else None,
    }


def _year(iso: str | None) -> int | None:
    if not iso:
        return None
    return datetime.fromisoformat(iso).astimezone(BOGOTA).year


def _competition_head(competition_id: str | None, competitions: dict[str, Any],
                      workspaces: dict[str, Any], fallback_workspace: str | None) -> dict[str, Any]:
    comp = competitions.get(competition_id) if competition_id else None
    workspace_id = (comp or {}).get("workspace_id") or fallback_workspace
    return {
        "competitionId": competition_id,
        "name": (comp or {}).get("name") if competition_id else None,
        "category": (comp or {}).get("category", "") if competition_id else "",
        "workspaceId": workspace_id,
        "workspaceName": (workspaces.get(workspace_id) or {}).get("name") if workspace_id else None,
        "createdAt": (comp or {}).get("created_at"),
    }


def _record(matches: list[dict[str, Any]]) -> dict[str, int]:
    with_result = [m for m in matches if m.get("result")]
    return {
        "matchesWithResult": len(with_result),
        "wins": sum(1 for m in with_result if m["result"] == "win"),
        "draws": sum(1 for m in with_result if m["result"] == "draw"),
        "losses": sum(1 for m in with_result if m["result"] == "loss"),
        "goalsFor": sum(m["goalsFor"] for m in with_result),
        "goalsAgainst": sum(m["goalsAgainst"] for m in with_result),
    }


def _span(matches: list[dict[str, Any]]) -> dict[str, Any]:
    starts = [m["startAt"] for m in matches if m.get("startAt")]
    return {
        "firstMatchAt": min(starts) if starts else None,
        "lastMatchAt": max(starts) if starts else None,
        "seasons": sorted({y for y in (_year(s) for s in starts) if y}),
    }


def _sort_groups(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Newest competition first (by last match, else creation); the no-competition group last."""
    newest = sorted(groups, key=lambda g: g["totals"].get("lastMatchAt") or g.get("createdAt") or "", reverse=True)
    return sorted(newest, key=lambda g: g["competitionId"] is None)  # stable: keeps the date order


def _workspaces_of(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[str, str | None] = {}
    for g in groups:
        if g.get("workspaceId") and g["workspaceId"] not in seen:
            seen[g["workspaceId"]] = g.get("workspaceName")
        for m in g["matches"]:
            if m.get("workspaceId") and m["workspaceId"] not in seen:
                seen[m["workspaceId"]] = None
    return [{"id": k, "name": v} for k, v in seen.items()]


# ── player ──

PLAYER_COUNTERS = ("calledUp", "matchesPlayed", "starts", "subs", "minutes", "goals", "assists", "mvp",
                   "yellowCards", "redCards", "late")


def player_match(event: dict[str, Any], row: dict[str, Any]) -> dict[str, Any] | None:
    """The person's line on one match, or None when the row does not count (neither called up nor attended)."""
    called_up = row.get("called_up") is True
    attended = row.get("attended")
    if not called_up and attended is not True:
        return None
    minutes = _int(row.get("minutes"))
    status = row.get("lineup_status") or ""
    played = attended is True or minutes > 0 or status == "starter"
    return {
        **_match_base(event),
        "calledUp": called_up,
        "attended": attended,
        "played": played,
        "lineupStatus": status,
        "minutes": minutes,
        "goals": _int(row.get("goals")),
        "assists": _int(row.get("assists")),
        "mvp": bool(row.get("mvp")),
        "yellowCard": bool(row.get("yellow_card")),
        "redCard": bool(row.get("red_card")),
        "late": bool(row.get("late")),
    }


def _player_totals(matches: list[dict[str, Any]]) -> dict[str, Any]:
    played = [m for m in matches if m["played"]]
    t = {
        "calledUp": sum(1 for m in matches if m["calledUp"]),
        "matchesPlayed": len(played),
        "starts": sum(1 for m in matches if m["lineupStatus"] == "starter"),
        "subs": sum(1 for m in matches if m["lineupStatus"] == "sub"),
        "minutes": sum(m["minutes"] for m in matches),
        "goals": sum(m["goals"] for m in matches),
        "assists": sum(m["assists"] for m in matches),
        "mvp": sum(1 for m in matches if m["mvp"]),
        "yellowCards": sum(1 for m in matches if m["yellowCard"]),
        "redCards": sum(1 for m in matches if m["redCard"]),
        "late": sum(1 for m in matches if m["late"]),
        **_record(played),
        **_span(matches),
    }
    t["goalsPerMatch"] = round(t["goals"] / t["matchesPlayed"], 2) if t["matchesPlayed"] else 0.0
    t["minutesPerMatch"] = round(t["minutes"] / t["matchesPlayed"]) if t["matchesPlayed"] else 0
    return t


def player_career(user_id: str, matches: list[dict[str, Any]], rows: Iterable[dict[str, Any]],
                  roster_entries: Iterable[dict[str, Any]], competitions: dict[str, Any],
                  workspaces: dict[str, Any]) -> dict[str, Any]:
    by_event = {m["id"]: m for m in matches}
    lines: list[dict[str, Any]] = []
    for row in rows:
        if row.get("user_id") != user_id or row.get("guest"):
            continue
        event = by_event.get(row.get("event_id"))
        if not event:
            continue
        line = player_match(event, row)
        if line:
            lines.append(line)
    lines.sort(key=lambda m: m["startAt"] or "")

    rostered = {e["tournament_id"]: e for e in roster_entries
                if e.get("tournament_id") and e.get("user_id") == user_id}
    group_ids: list[str | None] = list(dict.fromkeys(
        [cid for cid in rostered if cid in competitions] + [m["competitionId"] for m in lines]))
    groups = []
    for cid in group_ids:
        own = [m for m in lines if m["competitionId"] == cid]
        fallback_ws = own[0]["workspaceId"] if own else None
        entry = rostered.get(cid) if cid else None
        groups.append({
            **_competition_head(cid, competitions, workspaces, fallback_ws),
            "number": _int(entry.get("number")) if entry and entry.get("number") is not None else None,
            "position": (entry or {}).get("position") or "",
            "totals": _player_totals(own),
            "matches": list(reversed(own)),  # newest first on the screen
        })
    groups = _sort_groups(groups)
    totals = _player_totals(lines)
    totals["competitions"] = sum(1 for g in groups if g["competitionId"])
    totals["competitionsPlayed"] = sum(1 for g in groups if g["competitionId"] and g["totals"]["matchesPlayed"])
    return {"totals": totals, "competitions": groups, "workspaces": _workspaces_of(groups)}


# ── coach ──

def coach_career(user_id: str, matches: list[dict[str, Any]], competitions: dict[str, Any],
                 workspaces: dict[str, Any]) -> dict[str, Any]:
    lines = [_match_base(e) for e in matches if user_id in (e.get("staff") or [])]
    lines.sort(key=lambda m: m["startAt"] or "")
    group_ids = list(dict.fromkeys(m["competitionId"] for m in lines))
    groups = []
    for cid in group_ids:
        own = [m for m in lines if m["competitionId"] == cid]
        groups.append({
            **_competition_head(cid, competitions, workspaces, own[0]["workspaceId"]),
            "totals": _coach_totals(own),
            "matches": list(reversed(own)),
        })
    groups = _sort_groups(groups)
    totals = _coach_totals(lines)
    totals["competitions"] = sum(1 for g in groups if g["competitionId"])
    return {"totals": totals, "competitions": groups, "workspaces": _workspaces_of(groups)}


def _coach_totals(matches: list[dict[str, Any]]) -> dict[str, Any]:
    t = {"matches": len(matches), **_record(matches), **_span(matches)}
    n = t["matchesWithResult"]
    t["winPct"] = round(t["wins"] * 100 / n) if n else 0
    # Points percentage with 3/1/0, the usual way to read a coach's record.
    t["pointsPct"] = round((t["wins"] * 3 + t["draws"]) * 100 / (n * 3)) if n else 0
    return t


# ── the whole career ──

def build_career(user_id: str, *, events: Iterable[dict[str, Any]], rows: Iterable[dict[str, Any]],
                 roster_entries: Iterable[dict[str, Any]], competitions: Iterable[dict[str, Any]],
                 workspaces: Iterable[dict[str, Any]], memberships: Iterable[dict[str, Any]],
                 now: datetime, workspace_ids: frozenset[str] | None = SCOPE_ALL) -> dict[str, Any]:
    """The career; with `workspace_ids` only the matches and roster entries of those workspaces (a coach's view)."""
    comps = {c["id"]: c for c in competitions if c.get("id")}
    wss = {w["id"]: w for w in workspaces if w.get("id")}
    matches = past_matches(events, now)
    roster = list(roster_entries)
    if workspace_ids is not SCOPE_ALL:
        matches = [m for m in matches if m.get("workspace_id") in workspace_ids]
        roster = [e for e in roster
                  if (e.get("workspace_id") or (comps.get(e.get("tournament_id")) or {}).get("workspace_id"))
                  in workspace_ids]
    # In a coach's view only the roles of the categories they can see (no admin/coach of another category).
    seen = [m for m in memberships if workspace_ids is SCOPE_ALL or m.get("workspace_id") in workspace_ids]
    roles = sorted({m.get("role") for m in seen if m.get("role")})
    return plain({
        "userId": user_id,
        "roles": roles,
        "scope": {"kind": "all" if workspace_ids is SCOPE_ALL else "workspaces",
                  "workspaceIds": None if workspace_ids is SCOPE_ALL else sorted(workspace_ids)},
        "generatedAt": now.isoformat(),
        "player": player_career(user_id, matches, rows, roster, comps, wss),
        "coach": coach_career(user_id, matches, comps, wss),
    })
