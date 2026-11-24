"""Best-effort mirror of ClubMatch lineups into Participation rows with `source = "lineup"` (step 3).

`ClubMatch.lineup` stays the source of truth. `sync_matches` re-reads each match fresh (strongly consistent), derives
its event id with the same rule as the Event mirror (core/events.resolve), rebuilds the match's lineup rows and
deletes the rows of entries that are gone (or of a match that is gone). Idempotent; never raises; alerts Slack."""
import logging
import os
import traceback
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from core.events import event_id_for, resolve
from core.lineups import plan_lineup_rows
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

_ALERT_SUPPRESS_SEC = 900


def lineup_mirror_on() -> bool:
    """LINEUP_MIRROR=on turns the mirror on; anything else (or unset) leaves it off."""
    return os.environ.get("LINEUP_MIRROR", "").strip().lower() == "on"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LineupSync:
    def __init__(self, participation_repo, sources, roster_repo, *, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], str] = _utc_now) -> None:
        self._repo = participation_repo
        self._sources = sources      # EventSources: get(kind, id, account_id), strongly consistent
        self._roster = roster_repo   # ClubRosterRepo: list_by_tournament(tournament_id, account_id)
        self._alert = alert
        self._clock = clock

    def sync_matches(self, account_id: str, match_ids: Iterable[str | None]) -> None:
        for match_id in sorted({m for m in match_ids if m}):
            try:
                self._sync(account_id, match_id)
            except Exception as exc:  # noqa: BLE001 - the mirror must never break the request
                logger.warning("lineup sync failed for match %s (account %s)", match_id, account_id, exc_info=True)
                self._safe_alert(account_id, match_id, exc)

    def _sync(self, account_id: str, match_id: str) -> None:
        def get(kind: str, item_id: str):
            return self._sources.get(kind, item_id, account_id)

        stored = self._repo.list_by_match(match_id, account_id)
        match = get("match", match_id)
        planned = []
        if match:
            event_id = event_id_for(resolve(get, match_id=match_id))
            tournament_id = match.get("tournament_id")
            roster_rows = self._roster.list_by_tournament(tournament_id, account_id) if tournament_id else []
            roster = {r["id"]: r for r in roster_rows}
            planned = plan_lineup_rows(match, roster, event_id, self._clock())
        for row in planned:
            self._repo.upsert(row)
        keep = {row["id"] for row in planned}
        for row in stored:
            if row["id"] not in keep:
                self._repo.delete(row["id"], account_id)

    def _safe_alert(self, account_id: str, match_id: str, exc: Exception) -> None:
        try:
            self._alert(
                title="Lineup sync failed",
                detail_fields={"account_id": account_id, "match_id": match_id,
                               "error": f"{type(exc).__name__}: {exc}"},
                stack=traceback.format_exc(),
                level="error",
                suppress_sec=_ALERT_SUPPRESS_SEC,
            )
        except Exception:  # noqa: BLE001
            logger.warning("lineup sync Slack alert failed", exc_info=True)
