"""Best-effort mirror of Calendar, Tour and ClubMatch into Event (step 2 of the entity re-architecture).

The three source tables stay the source of truth. After a write, the service that made it calls `refresh` with the
ids of every source it touched (before and after the write). The refresh re-reads those sources FRESH (strongly
consistent), rebuilds each affected event from scratch and deletes the event ids that no longer exist, so it is
idempotent and never depends on what the caller saw. A failure never reaches the request: it logs, alerts Slack
(rate-limited) and `reconcile_events.py --repair` fixes the drift."""
import logging
import traceback
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

from core.events import build_event, candidate_ids, event_id_for, resolve
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

_ALERT_SUPPRESS_SEC = 900


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventSync:
    def __init__(self, repo, sources, *, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], str] = _utc_now) -> None:
        self._repo = repo
        self._sources = sources
        self._alert = alert
        self._clock = clock

    def refresh(self, account_id: str, *, calendar_ids: Iterable[str | None] = (),
                tour_ids: Iterable[str | None] = (), match_ids: Iterable[str | None] = ()) -> None:
        """Rebuild the events of the touched sources. Never raises."""
        calendar_ids, tour_ids, match_ids = (sorted({i for i in ids if i}) for ids in (calendar_ids, tour_ids, match_ids))
        if not account_id or not (calendar_ids or tour_ids or match_ids):
            return
        try:
            self._apply(account_id, calendar_ids, tour_ids, match_ids)
        except Exception as exc:  # noqa: BLE001 - the mirror must never break the request
            logger.warning("event sync failed for account %s (calendar %s, tour %s, match %s)",
                           account_id, calendar_ids, tour_ids, match_ids, exc_info=True)
            self._safe_alert(account_id, calendar_ids, tour_ids, match_ids, exc)

    def _apply(self, account_id: str, calendar_ids: list[str], tour_ids: list[str], match_ids: list[str]) -> None:
        def get(kind: str, item_id: str):
            return self._sources.get(kind, item_id, account_id)

        groups = {}
        for key, ids in (("calendar_id", calendar_ids), ("tour_id", tour_ids), ("match_id", match_ids)):
            for item_id in ids:
                sources = resolve(get, **{key: item_id})
                event_id = event_id_for(sources)
                if event_id:
                    groups[event_id] = sources
        now = self._clock()
        for sources in groups.values():
            self._repo.upsert(build_event(sources, now))
        stale = candidate_ids(calendar_ids=calendar_ids, tour_ids=tour_ids, match_ids=match_ids) - groups.keys()
        for event_id in sorted(stale):
            self._repo.delete(event_id, account_id)

    def _safe_alert(self, account_id, calendar_ids, tour_ids, match_ids, exc: Exception) -> None:
        try:
            self._alert(
                title="Event sync failed",
                detail_fields={
                    "account_id": account_id,
                    "calendar_ids": ",".join(calendar_ids),
                    "tour_ids": ",".join(tour_ids),
                    "match_ids": ",".join(match_ids),
                    "error": f"{type(exc).__name__}: {exc}",
                },
                stack=traceback.format_exc(),
                level="error",
                suppress_sec=_ALERT_SUPPRESS_SEC,
            )
        except Exception:  # noqa: BLE001
            logger.warning("event sync Slack alert failed", exc_info=True)
