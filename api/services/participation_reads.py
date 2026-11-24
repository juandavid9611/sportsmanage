"""Where per-person attendance and stats are read from: `Tour.bookers`, `Participation`, or both compared (shadow).

PARTICIPATION_READS = off | shadow | on (unset or anything else means shadow).
  off     read Tour.bookers only (Participation untouched)
  shadow  compute from both, SERVE Tour.bookers, alert Slack when they persistently disagree
  on      serve Participation (falls back to Tour.bookers if that path fails)
The computation is always the reader's own, unchanged; only the source of `bookers` differs.
"""
import json
import logging
import os
import time
import traceback
from decimal import Decimal
from typing import Any, Callable

from core.participation import with_participation_bookers
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")
DEFAULT_MODE = "shadow"
_MISMATCH_SUPPRESS_SEC = 3600
_ERROR_SUPPRESS_SEC = 900


def reads_mode() -> str:
    raw = os.environ.get("PARTICIPATION_READS", "").strip().lower()
    return raw if raw in MODES else DEFAULT_MODE


def canonical(value: Any) -> Any:
    """A form in which equal results compare equal: dict key order, list order and Decimal-vs-int do not matter."""
    if isinstance(value, dict):
        return {str(k): canonical(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        items = [canonical(v) for v in value]
        return sorted(items, key=lambda v: json.dumps(v, sort_keys=True, default=str))
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _size(value: Any) -> int:
    return len(value) if isinstance(value, (list, tuple, dict)) else 1


class ParticipationReads:
    def __init__(self, repo, *, mode: Callable[[], str] = reads_mode, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], float] = time.time, shadow_interval_sec: int = 120) -> None:
        self._repo = repo
        self._mode = mode
        self._alert = alert
        self._clock = clock
        self._interval = shadow_interval_sec
        self._last_check: dict[tuple[str, str], float] = {}
        self._suspect: dict[tuple[str, str], float] = {}

    def read(self, label: str, account_id: str, tours: list[dict[str, Any]],
             compute: Callable[[list[dict[str, Any]]], Any]) -> Any:
        mode = self._mode()
        if mode == "off":
            return compute(tours)
        if mode == "on":
            try:
                return compute(self._participation_tours(account_id, tours))
            except Exception as exc:  # noqa: BLE001 - never break the reader
                self._report_error(label, account_id, exc)
                return compute(tours)
        primary = compute(tours)
        self._shadow(label, account_id, tours, compute, primary)
        return primary

    def _participation_tours(self, account_id: str, tours: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return with_participation_bookers(tours, self._repo.list_by_account(account_id))

    def _shadow(self, label, account_id, tours, compute, primary) -> None:
        key = (label, account_id)
        now = self._clock()
        if now - self._last_check.get(key, float("-inf")) < self._interval:
            return
        self._last_check[key] = now
        try:
            alternative = compute(self._participation_tours(account_id, tours))
        except Exception as exc:  # noqa: BLE001
            self._report_error(label, account_id, exc)
            return
        if canonical(alternative) == canonical(primary):
            self._suspect.pop(key, None)
            return
        if key not in self._suspect:
            # The account index is eventually consistent: one mismatch right after an edit is expected.
            self._suspect[key] = now
            logger.info("participation read differs (first sighting) label=%s account=%s", label, account_id)
            return
        logger.warning("participation read mismatch label=%s account=%s", label, account_id)
        self._safe_alert(
            title="Participation read mismatch",
            detail_fields={
                "label": label, "account_id": account_id,
                "bookers_size": _size(primary), "participation_size": _size(alternative),
            },
            stack="", level="warning", suppress_sec=_MISMATCH_SUPPRESS_SEC,
        )

    def _report_error(self, label: str, account_id: str, exc: Exception) -> None:
        logger.warning("participation read failed label=%s account=%s", label, account_id, exc_info=True)
        self._safe_alert(
            title="Participation read failed",
            detail_fields={"label": label, "account_id": account_id, "error": f"{type(exc).__name__}: {exc}"},
            stack=traceback.format_exc(), level="error", suppress_sec=_ERROR_SUPPRESS_SEC,
        )

    def _safe_alert(self, **kwargs: Any) -> None:
        try:
            self._alert(**kwargs)
        except Exception:  # noqa: BLE001
            logger.warning("participation reads Slack alert failed", exc_info=True)
