"""Where per-person attendance and stats are read from: `Tour.bookers`, `Participation`, or both compared (shadow).

PARTICIPATION_READS = off | shadow | on (unset or anything else means shadow).
  off     read Tour.bookers only (Participation untouched)
  shadow  compute from both, SERVE Tour.bookers, alert Slack when they persistently disagree
  on      serve Participation (falls back to Tour.bookers if that path fails)
The computation is always the reader's own, unchanged; only the source of `bookers` differs.
"""
import json
import logging
import math
import os
import time
from decimal import Decimal
from typing import Any, Callable

from core.participation import with_participation_bookers
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")
DEFAULT_MODE = "shadow"
_MISMATCH_SUPPRESS_SEC = 3600
_ERROR_SUPPRESS_SEC = 900
_SUSPECT_TTL_FACTOR = 10
_MAX_ERROR_CHARS = 200


def reads_mode() -> str:
    raw = os.environ.get("PARTICIPATION_READS", "").strip().lower()
    return raw if raw in MODES else DEFAULT_MODE


def canonical(value: Any) -> Any:
    """A form in which equal results compare equal: dict key order, list order and Decimal-vs-int do not matter.

    Total: never raises (non-finite numbers become fixed strings, unknown types fall back to repr).
    bool stays distinct from int and tuple from list.
    """
    try:
        return _canonical(value)
    except Exception:  # noqa: BLE001
        return repr(value)


def _canonical_key(key: Any) -> str:
    return key if isinstance(key, str) else f"{type(key).__name__}:{key}"


def _canonical_list(items) -> list:
    canon = [_canonical(v) for v in items]
    return sorted(canon, key=lambda v: json.dumps(v, sort_keys=True, default=str))


def _canonical(value: Any) -> Any:
    if isinstance(value, bool):
        return f"bool:{value}"
    if isinstance(value, dict):
        return {k: v for k, v in sorted(((_canonical_key(k), _canonical(v)) for k, v in value.items()),
                                        key=lambda kv: kv[0])}
    if isinstance(value, list):
        return _canonical_list(value)
    if isinstance(value, tuple):
        return {"__tuple__": _canonical_list(value)}
    if isinstance(value, Decimal):
        if value.is_nan():
            return "nan"
        if value.is_infinite():
            return "inf" if value > 0 else "-inf"
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "nan"
        if math.isinf(value):
            return "inf" if value > 0 else "-inf"
        return int(value) if value.is_integer() else value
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
        self._last_alert: dict[tuple[str, str, str], float] = {}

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
            same = canonical(alternative) == canonical(primary)
            sizes = (_size(primary), _size(alternative))
        except Exception as exc:  # noqa: BLE001 - the shadow path must never break the request
            self._suspect.pop(key, None)
            self._report_error(label, account_id, exc)
            return
        if same:
            self._suspect.pop(key, None)
            return
        first_seen = self._suspect.get(key)
        if first_seen is None or now - first_seen > _SUSPECT_TTL_FACTOR * self._interval:
            # The account index is eventually consistent: one mismatch right after an edit is expected.
            self._suspect[key] = now
            logger.info("participation read differs (first sighting) label=%s account=%s", label, account_id)
            return
        logger.warning("participation read mismatch label=%s account=%s", label, account_id)
        self._safe_alert(
            "mismatch", label, account_id, _MISMATCH_SUPPRESS_SEC,
            title="Participation read mismatch",
            detail_fields={
                "label": label, "account_id": account_id,
                "bookers_size": sizes[0], "participation_size": sizes[1],
            },
            stack="", level="warning",
        )

    def _report_error(self, label: str, account_id: str, exc: Exception) -> None:
        logger.warning("participation read failed label=%s account=%s", label, account_id, exc_info=True)
        self._safe_alert(
            "error", label, account_id, _ERROR_SUPPRESS_SEC,
            title="Participation read failed",
            detail_fields={
                "label": label, "account_id": account_id,
                "error_type": type(exc).__name__, "error": str(exc)[:_MAX_ERROR_CHARS],
            },
            stack="", level="error",
        )

    def _safe_alert(self, kind: str, label: str, account_id: str, window: int, **kwargs: Any) -> None:
        """Send at most one alert of `kind` per (label, account) per `window` seconds, and never raise."""
        try:
            now = self._clock()
            gate = (kind, label, account_id)
            if now - self._last_alert.get(gate, float("-inf")) < window:
                return
            self._last_alert[gate] = now
            self._alert(suppress_sec=window, **kwargs)
        except Exception:  # noqa: BLE001
            logger.warning("participation reads Slack alert failed", exc_info=True)
