"""Best-effort mirror of a match Event's lineup into Participation rows with `source = "lineup"`.

The canonical successor of LineupSync: the lineup is read from the Event itself and the rows carry the event id as
`event_id` (no re-derivation through the old pairing). Row ids keep `lineup#<club_match_id>#<roster entry>`, so the
rows written before the migration are the same rows. Idempotent; never raises; alerts Slack (rate-limited).
Always on (the old LINEUP_MIRROR switch does not apply)."""
import logging
import traceback
from datetime import datetime, timezone
from typing import Any, Callable

from core.lineups import LINEUP_SOURCE, lineup_drift, plan_lineup_rows
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

_ALERT_SUPPRESS_SEC = 900


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def match_view(event: dict[str, Any], match_id: str | None = None) -> dict[str, Any]:
    """The match-shaped input of core.lineups.plan_lineup_rows for a match Event."""
    return {"id": match_id or event.get("club_match_id"), "account_id": event.get("account_id"),
            "lineup": event.get("lineup"), "tournament_id": event.get("competition_id")}


class EventLineupSync:
    def __init__(self, participation_repo, roster_repo, *, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], str] = _utc_now) -> None:
        self._repo = participation_repo  # ParticipationRepo
        self._roster = roster_repo       # ClubRosterRepo: get(entry_id, account_id, consistent=True)
        self._alert = alert
        self._clock = clock

    def sync(self, before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
        """Make the lineup rows follow one Event write (stored items before and after; None = absent). Covers the
        match id of both versions, so a match that stops being one (or is deleted) loses its rows."""
        event = after or before
        if not event:
            return
        account_id = event.get("account_id")
        match_ids = {e.get("club_match_id") for e in (before, after) if e and e.get("club_match_id")}
        for match_id in sorted(match_ids):
            try:
                self._sync(account_id, match_id, after if after and after.get("club_match_id") == match_id else None)
            except Exception as exc:  # noqa: BLE001 - the mirror must never break the request
                logger.warning("event lineup sync failed for match %s (account %s)", match_id, account_id,
                               exc_info=True)
                self._safe_alert(account_id, match_id, exc)

    def _sync(self, account_id: str, match_id: str, event: dict[str, Any] | None) -> None:
        stored = [r for r in self._repo.list_by_match(match_id, account_id) if r.get("source") == LINEUP_SOURCE]
        planned = []
        if event:
            planned = plan_lineup_rows(match_view(event, match_id), self._roster_of(event, account_id), event["id"],
                                       self._clock())
        drift = lineup_drift(planned, stored)
        write = set(drift["missing"]) | {row_id for row_id, _ in drift["different"]}
        for row in planned:
            if row["id"] in write:
                self._repo.upsert(row)
        keep = {row["id"] for row in planned}
        for row in stored:
            if row["id"] not in keep:
                self._repo.delete(row["id"], account_id)

    def _roster_of(self, event: dict[str, Any], account_id: str) -> dict[str, dict]:
        competition_id = event.get("competition_id")
        if not competition_id:
            return {}
        roster = {}
        for entry in (event.get("lineup") or {}).get("entries") or []:
            entry_id = entry.get("roster_entry_id") if isinstance(entry, dict) else None
            row = self._roster.get(entry_id, account_id, consistent=True) if entry_id else None
            if row and row.get("tournament_id") == competition_id:
                roster[entry_id] = row
        return roster

    def _safe_alert(self, account_id: str, match_id: str, exc: Exception) -> None:
        try:
            self._alert(
                title="Event lineup sync failed",
                detail_fields={"account_id": account_id, "match_id": match_id,
                               "error": f"{type(exc).__name__}: {exc}"},
                stack=traceback.format_exc(),
                level="error",
                suppress_sec=_ALERT_SUPPRESS_SEC,
            )
        except Exception:  # noqa: BLE001
            logger.warning("event lineup sync Slack alert failed", exc_info=True)
