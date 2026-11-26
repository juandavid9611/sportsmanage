"""Where the charges of a subject are read from: the `subject_index`. When that read fails (for example while the
index does not exist in an environment), the caller's fallback serves the request and Slack is alerted (at most once
per 900 s per error; an alert that raises is swallowed). The alert is synchronous (up to ~5 s on the request thread).

The superseded `tournament_id_index` read and the CHARGE_SUBJECT_READS switch (off / shadow) were removed in R4 of the
event-model plan (docs/NAMING.md); the index itself is dropped in R5.
"""
import logging
import traceback
from typing import Any, Callable

from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)
_ERROR_SUPPRESS_SEC = 900

Rows = list[dict[str, Any]]


class ChargeSubjectReads:
    def __init__(self, alert=alert_with_stack):
        self._alert = alert

    def read(self, label: str, account_id: str, subject: Callable[[], Rows], fallback: Callable[[], Rows]) -> Rows:
        """`subject()` (the subject_index read); on any error, alert and serve `fallback()`."""
        try:
            return subject()
        except Exception:  # noqa: BLE001 - never break a request
            self._error(label, account_id)
            return fallback()

    def _error(self, label: str, account_id: str) -> None:
        logger.warning("charge subject read failed label=%s account=%s", label, account_id, exc_info=True)
        try:
            self._alert("Charge subject read failed", {"label": label, "account_id": account_id},
                        traceback.format_exc(limit=3), level="warning", suppress_sec=_ERROR_SUPPRESS_SEC)
        except Exception:  # noqa: BLE001 - alerting must not break a request either
            logger.warning("charge subject read alert failed", exc_info=True)
