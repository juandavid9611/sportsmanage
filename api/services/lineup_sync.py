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
from core.lineups import LINEUP_SOURCE, lineup_drift, plan_lineup_rows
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
        cache: dict[tuple[str, str], Any] = {}

        def get(kind: str, item_id: str):
            # One consistent read per source item per sync, however many times `resolve` reaches it.
            if (kind, item_id) not in cache:
                cache[(kind, item_id)] = self._sources.get(kind, item_id, account_id)
            return cache[(kind, item_id)]

        # Only lineup rows are ever compared, written over or deleted, whatever the index returns.
        stored = [r for r in self._repo.list_by_match(match_id, account_id) if r.get("source") == LINEUP_SOURCE]
        match = get("match", match_id)
        planned = []
        if match:
            event_id = event_id_for(resolve(get, match_id=match_id))
            tournament_id = match.get("tournament_id")
            roster = self._roster_of(match, tournament_id, account_id)
            planned = plan_lineup_rows(match, roster, event_id, self._clock())
        drift = lineup_drift(planned, stored)
        write = set(drift["missing"]) | {row_id for row_id, _ in drift["different"]}
        for row in planned:
            if row["id"] in write:  # an unchanged row is not rewritten
                self._repo.upsert(row)
        keep = {row["id"] for row in planned}
        for row in stored:
            if row["id"] not in keep:
                self._repo.delete(row["id"], account_id)

    def _roster_of(self, match: dict[str, Any], tournament_id: str | None, account_id: str) -> dict[str, dict]:
        """The roster entries of the match's lineup, by id. Strongly consistent gets, not the (eventually
        consistent) tournament query, so an entry added just before the save is mirrored."""
        if not tournament_id:
            return {}
        roster = {}
        for entry in (match.get("lineup") or {}).get("entries") or []:
            entry_id = entry.get("roster_entry_id") if isinstance(entry, dict) else None
            row = self._roster.get(entry_id, account_id, consistent=True) if entry_id else None
            if row and row.get("tournament_id") == tournament_id:
                roster[entry_id] = row
        return roster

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
