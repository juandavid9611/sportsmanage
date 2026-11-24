"""Best-effort mirror of `Tour.bookers` into Participation (step 1 of the entity re-architecture).

`Tour.bookers` is still the source of truth. This runs after each bookers write; if it fails the user's request
must not: it logs, alerts Slack (rate-limited) and the reconcile script repairs the drift later."""
import logging
import traceback
from datetime import datetime, timezone
from typing import Any, Callable

from core.participation import booker_changes, from_booker, participation_id
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

_ALERT_SUPPRESS_SEC = 900


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ParticipationSync:
    def __init__(self, repo, *, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], str] = _utc_now) -> None:
        self._repo = repo
        self._alert = alert
        self._clock = clock

    def sync(self, before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
        """Make the Participations of a tour follow a bookers change. `before`/`after` are the stored tour
        before and after the write (None = it did not exist / was deleted). Never raises."""
        tour = after or before
        if not tour or "id" not in tour:
            return
        try:
            self._apply(before, after)
        except Exception as exc:  # noqa: BLE001 - the mirror must never break the request
            logger.warning("participation sync failed for tour %s", tour.get("id"), exc_info=True)
            self._safe_alert(tour, exc)

    def _apply(self, before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
        if after is None:
            # The tour is gone: remove every row of the event, including any the diff would not know about.
            self._repo.delete_by_event(before["id"], before["account_id"])
            return
        upserts, deletes = booker_changes(before, after)
        bookers = after.get("bookers")
        for user_id, booker in (bookers.items() if isinstance(bookers, dict) else ()):
            if not isinstance(booker, dict):
                logger.warning("participation sync skipped a malformed booker: tour %s user %s", after["id"], user_id)
        now = self._clock()
        for user_id in upserts:
            self._repo.upsert(from_booker(after, user_id, after["bookers"][user_id], now))
        for user_id in deletes:
            self._repo.delete(participation_id(after["id"], user_id), after["account_id"])

    def _safe_alert(self, tour: dict[str, Any], exc: Exception) -> None:
        try:
            self._alert(
                title="Participation sync failed",
                detail_fields={
                    "tour_id": tour.get("id"),
                    "account_id": tour.get("account_id"),
                    "error": f"{type(exc).__name__}: {exc}",
                },
                stack=traceback.format_exc(),
                level="error",
                suppress_sec=_ALERT_SUPPRESS_SEC,
            )
        except Exception:  # noqa: BLE001
            logger.warning("participation sync Slack alert failed", exc_info=True)
