"""Where the charges of a subject are read from: the legacy `tournament_id_index`, the `subject_index`, or both
compared (shadow). CHARGE_SUBJECT_READS = off | shadow | on (unset or anything else = shadow).
  off     legacy only
  shadow  read both, SERVE legacy, alert Slack when the id sets disagree twice in a row (GSIs are eventually
          consistent, so one mismatch right after a write is expected); at most one comparison per (label, account,
          subject id) per 120 s per warm container; alerts carry id counts only, never names or amounts
          The Slack alert is synchronous (up to ~5 s on the request thread), bounded by the dedupe windows
          (3600 s per mismatch, 900 s per error); an alert that raises is swallowed.
  on      serve subject_index, fall back to legacy (and alert) if it fails
"""
import logging
import os
import time
import traceback
from typing import Any, Callable

from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)
MODES = ("off", "shadow", "on")
DEFAULT_MODE = "shadow"
_COMPARE_EVERY_SEC = 120
_MISMATCH_SUPPRESS_SEC = 3600
_ERROR_SUPPRESS_SEC = 900

Rows = list[dict[str, Any]]


def reads_mode() -> str:
    raw = os.environ.get("CHARGE_SUBJECT_READS", "").strip().lower()
    return raw if raw in MODES else DEFAULT_MODE


class ChargeSubjectReads:
    def __init__(self, clock: Callable[[], float] = time.monotonic, alert=alert_with_stack):
        self._clock = clock
        self._alert = alert
        self._last_compare: dict[tuple[str, str, str], float] = {}
        self._suspect: set[tuple[str, str, str]] = set()

    def read(self, label: str, account_id: str, subject_id: str, legacy: Callable[[], Rows], subject: Callable[[], Rows]) -> Rows:
        mode = reads_mode()
        if mode == "off":
            return legacy()
        if mode == "on":
            try:
                return subject()
            except Exception:  # noqa: BLE001 - never break a request
                self._error(label, account_id)
                return legacy()
        rows = legacy()
        key = (label, account_id, subject_id)
        now = self._clock()
        last = self._last_compare.get(key)
        if last is not None and now - last < _COMPARE_EVERY_SEC:
            return rows
        self._last_compare[key] = now
        try:
            other = subject()
            legacy_ids, subject_ids = {r.get("id") for r in rows}, {r.get("id") for r in other}
            if legacy_ids == subject_ids:
                self._suspect.discard(key)
                logger.info("charge subject read matches label=%s account=%s rows=%d", label, account_id, len(rows))
            elif key in self._suspect:
                self._alert("Charge subject read mismatch", {
                    "label": label, "account_id": account_id, "legacy_rows": str(len(legacy_ids)),
                    "subject_rows": str(len(subject_ids)), "differing": str(len(legacy_ids ^ subject_ids)),
                }, "", level="warning", suppress_sec=_MISMATCH_SUPPRESS_SEC)
            else:
                self._suspect.add(key)
        except Exception:  # noqa: BLE001 - the comparison must never reach the request
            self._error(label, account_id)
        return rows

    def _error(self, label: str, account_id: str) -> None:
        logger.warning("charge subject read failed label=%s account=%s", label, account_id, exc_info=True)
        try:
            self._alert("Charge subject read failed", {"label": label, "account_id": account_id},
                        traceback.format_exc(limit=3), level="warning", suppress_sec=_ERROR_SUPPRESS_SEC)
        except Exception:  # noqa: BLE001 - alerting must not break a request either
            logger.warning("charge subject read alert failed", exc_info=True)
