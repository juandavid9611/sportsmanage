"""Sanitized, aggregate-only club overview for the unauthenticated public endpoint.

PRIVACY (hard rule): nothing person-level may leave this module. The response is
assembled from scratch out of counters and a few allowlisted scalar fields. Raw
events, their Participation rows (names, attendance, goals), memberships, users and
account items are only ever read to be counted or summed, never copied.
"""

import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

from core.account_type import is_club
from core.events import has_details, to_utc_iso

CACHE_TTL_SECONDS = 60
CACHE_MAX_ENTRIES = 256
MAX_RECENT_MATCHES = 8
MAX_UPCOMING_MATCHES = 5
MAX_TOURNAMENTS = 20
MAX_CATEGORIES = 30
MAX_EVENTS_SCANNED = 5000
MAX_TITLE_LEN = 80
PLAYER_ROLE = "user"

_MISSING = object()


def _clean_text(value: Any, limit: int = MAX_TITLE_LEN) -> str:
    return str(value or "").strip()[:limit]


def _to_int(value: Any) -> int | None:
    """Scores come back from DynamoDB as Decimal/int/str; anything else is 'no score'."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_start(value: Any) -> datetime | None:
    """An event's start_at (ISO-8601 UTC; any form core.events.to_utc_iso reads)."""
    instant = to_utc_iso(value)
    return datetime.fromisoformat(instant) if instant else None


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _outcome(home: int | None, away: int | None) -> str:
    if home is None or away is None:
        return "pending"
    if home > away:
        return "win"
    if home < away:
        return "loss"
    return "draw"


class PublicClubService:
    def __init__(
        self,
        account_repo,
        membership_repo,
        workspace_repo,
        event_repo,
        tournament_repo,
        tournament_service=None,
        s3=None,
        clock: Callable[[], float] = time.time,
        participations=None,
    ):
        self.account_repo = account_repo
        self.membership_repo = membership_repo
        self.workspace_repo = workspace_repo
        self.event_repo = event_repo
        self.tournament_repo = tournament_repo
        self.tournament_service = tournament_service
        self.s3 = s3
        self._clock = clock
        self._participations = participations  # ParticipationService: the attendance records, counted only
        self._cache: dict[str, tuple[float, dict[str, Any] | None]] = {}
        self._lock = threading.Lock()

    # ── Public entry point ───────────────────────────────────────────

    def get_overview(self, account_id: str) -> dict[str, Any] | None:
        """The overview, or None (=> 404) for any account that is not an opted-in club."""
        now = self._clock()
        with self._lock:
            hit = self._cache.get(account_id, _MISSING)
        if hit is not _MISSING and now - hit[0] < CACHE_TTL_SECONDS:
            return hit[1]

        result = self._build(account_id, now)

        with self._lock:
            if len(self._cache) >= CACHE_MAX_ENTRIES:
                self._cache.clear()  # bounded: unknown ids from the open internet cannot grow it
            self._cache[account_id] = (now, result)
        return result

    # ── Build ────────────────────────────────────────────────────────

    def _build(self, account_id: str, now_ts: float) -> dict[str, Any] | None:
        account = self.account_repo.get(account_id)
        if not self._is_public_club(account):
            return None

        now = datetime.fromtimestamp(now_ts, tz=timezone.utc)
        # Events with details only (migrated calendar-only and match-only events had no details: never counted).
        events = [e for e in self.event_repo.list_for_public_overview(account_id, MAX_EVENTS_SCANNED)
                 if has_details(e)]
        if self._participations is None:
            raise RuntimeError("Participation is not configured")
        # Counters only: the Participation rows stay in memory, nothing person-level leaves this module.
        match_stats = self._event_stats(events, self._participations.attendance_by_event(events, account_id), now)
        active_players, categories = self._players_and_categories(account_id)

        return {
            "club": {
                "name": _clean_text(account.get("name"), 120),
                "logoUrl": self._logo_url(account),
            },
            "stats": {
                "activePlayers": active_players,
                "categories": len(categories),
                **match_stats["stats"],
            },
            "categories": categories,
            "recentMatches": match_stats["recent"],
            "upcomingMatches": match_stats["upcoming"],
            "tournaments": self._public_tournaments(account_id),
        }

    @staticmethod
    def _is_public_club(account: dict[str, Any] | None) -> bool:
        if not account:
            return False
        settings = account.get("settings") or {}
        return settings.get("public_world_enabled") is True and is_club(account)

    def _logo_url(self, account: dict[str, Any]) -> str | None:
        key = ((account.get("branding") or {}).get("logo_url") or "").strip()
        if not key:
            return None
        if key.startswith("http"):
            return key
        if not self.s3:
            return None
        try:
            return self.s3.get_s3_public_url(key)
        except Exception:
            return None

    def _players_and_categories(self, account_id: str) -> tuple[int, list[dict[str, Any]]]:
        """One membership read -> club-wide distinct players and per-category counts.

        Distinct people are counted only; ids are never emitted. Categories are an
        allowlist of {id, name, activePlayers}, sorted by name, capped.
        """
        everyone: set[Any] = set()
        per_workspace: dict[Any, set[Any]] = {}
        for m in self.membership_repo.list_by_account(account_id):
            if m.get("status", "active") != "active" or m.get("role") != PLAYER_ROLE or not m.get("user_id"):
                continue
            everyone.add(m["user_id"])
            per_workspace.setdefault(m.get("workspace_id"), set()).add(m["user_id"])

        workspaces = [w for w in self.workspace_repo.list_all(account_id) if w.get("id")]
        workspaces.sort(key=lambda w: (_clean_text(w.get("name"), 120).casefold(), str(w["id"])))
        categories = [
            {
                "id": w["id"],
                "name": _clean_text(w.get("name"), 120),
                "activePlayers": len(per_workspace.get(w["id"], ())),
            }
            for w in workspaces[:MAX_CATEGORIES]
        ]
        return len(everyone), categories

    # ── Events -> aggregates ──────────────────────────────────────────

    def _event_stats(self, events: list[dict[str, Any]], records: dict[str, dict[str, dict[str, Any]]],
                     now: datetime) -> dict[str, Any]:
        """Aggregates of the events; attendance % = present (`attended` true) / attendance records of past events."""
        wins = draws = losses = goals_for = goals_against = trainings = 0
        present_total = records_total = 0
        past_matches: list[tuple[datetime, dict[str, Any]]] = []
        upcoming: list[tuple[datetime, dict[str, Any]]] = []

        for event in events:
            kind = event.get("type")
            if kind not in ("match", "training"):
                continue
            start = _parse_start(event.get("start_at"))
            if start is None:
                continue

            if start > now:
                if kind == "match":
                    upcoming.append((start, {"date": _iso(start), "title": _clean_text(event.get("title"))}))
                continue

            # Past event: aggregate attendance as bare counts (no person is read by name).
            event_records = records.get(event.get("id"), {})
            records_total += len(event_records)
            present_total += sum(1 for r in event_records.values() if r.get("attended") is True)

            if kind == "training":
                trainings += 1
                continue

            scores = event.get("scores") or {}
            home, away = _to_int(scores.get("home")), _to_int(scores.get("away"))
            outcome = _outcome(home, away)
            if outcome == "win":
                wins += 1
            elif outcome == "draw":
                draws += 1
            elif outcome == "loss":
                losses += 1
            if outcome != "pending":
                goals_for += home
                goals_against += away
            past_matches.append((start, {
                "date": _iso(start),
                "title": _clean_text(event.get("title")),
                "homeScore": home if outcome != "pending" else None,
                "awayScore": away if outcome != "pending" else None,
                "outcome": outcome,
            }))

        past_matches.sort(key=lambda p: p[0], reverse=True)
        upcoming.sort(key=lambda p: p[0])
        attendance = round(present_total * 100 / records_total, 1) if records_total else None

        return {
            "stats": {
                "matchesPlayed": wins + draws + losses,
                "wins": wins,
                "draws": draws,
                "losses": losses,
                "goalsFor": goals_for,
                "goalsAgainst": goals_against,
                "trainingsHeld": trainings,
                "averageAttendancePct": attendance,
            },
            "recent": [m for _, m in past_matches[:MAX_RECENT_MATCHES]],
            "upcoming": [m for _, m in upcoming[:MAX_UPCOMING_MATCHES]],
        }

    # ── Tournaments ──────────────────────────────────────────────────

    def _public_tournaments(self, account_id: str) -> list[dict[str, Any]]:
        items = [t for t in self.tournament_repo.list_by_account(account_id) if t.get("is_public") is True]
        items.sort(key=lambda t: str(t.get("created_at") or ""), reverse=True)
        out = []
        for item in items[:MAX_TOURNAMENTS]:
            champion = self.tournament_service.public_champion(item) if self.tournament_service else None
            out.append({
                "id": item.get("id"),
                "name": _clean_text(item.get("name"), 120),
                "status": item.get("status"),
                "season": None if item.get("season") is None else str(item.get("season")),
                "champion": (
                    {
                        "name": champion.get("name") or "",
                        "shortName": champion.get("short_name") or "",
                        "logoUrl": champion.get("logo_url") or None,
                    }
                    if champion else None
                ),
            })
        return out
