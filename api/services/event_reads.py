"""Where the pillar insights read their list of events from: Tour (today), the Event mirror, or both compared (shadow).

EVENT_READS = off | shadow | on (unset or anything else means on).
  off     list tours only (the Event table is not touched)
  shadow  compute from both, SERVE the tours, alert Slack when the two persistently disagree
  on      serve the events (falls back to the tours if that path fails)
Only the source of the event list changes; the reader's computation is the same. Events are turned into the
tour shape the reader uses (`tour_view`), and only tour-backed events are served, so `on` keeps today's event set.
"""
import logging
import os
import time
from typing import Any, Callable

from core.events import to_utc_iso
from core.insights import tour_kind
from services.participation_reads import canonical, describe_difference
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")
DEFAULT_MODE = "on"
_MISMATCH_SUPPRESS_SEC = 3600
_ERROR_SUPPRESS_SEC = 900
_SUSPECT_TTL_FACTOR = 10
_MAX_TRACKED = 1000


def event_reads_mode() -> str:
    raw = os.environ.get("EVENT_READS", "").strip().lower()
    return raw if raw in MODES else DEFAULT_MODE


def tour_view(event: dict[str, Any]) -> dict[str, Any]:
    """The fields of a mapped tour that the insights read (id, eventType, group, available, scores, name)."""
    return {
        "id": event.get("tour_id") or event.get("id"),
        "eventType": event.get("type"),
        "group": event.get("workspace_id"),
        "available": {"startDate": event.get("start_at"), "endDate": event.get("end_at")},
        "scores": event.get("scores") or {},
        "name": event.get("title"),
    }


def tour_views(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tour-backed events only: the same event set the tour list has today."""
    return [tour_view(e) for e in events if e.get("tour_id")]


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def projection(tours: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the comparison looks at: the fields the insights use, normalized (start as UTC ISO, scores as ints)."""
    out = []
    for tour in tours:
        scores = tour.get("scores") if isinstance(tour.get("scores"), dict) else {}
        out.append({
            "id": tour.get("id"),
            "kind": tour_kind(tour),
            "group": tour.get("group"),
            "start": to_utc_iso((tour.get("available") or {}).get("startDate")),
            "home": _int(scores.get("home")),
            "away": _int(scores.get("away")),
        })
    return out


class EventReads:
    def __init__(self, *, mode: Callable[[], str] = event_reads_mode, alert: Callable[..., Any] = alert_with_stack,
                 clock: Callable[[], float] = time.time, shadow_interval_sec: int = 120) -> None:
        self._mode = mode
        self._alert = alert
        self._clock = clock
        self._interval = shadow_interval_sec
        self._last_check: dict[tuple[str, str], float] = {}
        self._suspect: dict[tuple[str, str], float] = {}
        self._last_alert: dict[tuple[str, str, str], float] = {}

    def read(self, label: str, account_id: str, *, load_tours: Callable[[], list[dict[str, Any]]],
             load_events: Callable[[], list[dict[str, Any]]],
             compute: Callable[[list[dict[str, Any]]], list[dict[str, Any]]]) -> list[dict[str, Any]]:
        mode = self._mode()
        if mode == "off":
            return compute(load_tours())
        if mode == "on":
            try:
                return compute(tour_views(load_events()))
            except Exception as exc:  # noqa: BLE001 - never break the reader
                self._report_error(label, account_id, exc)
                return compute(load_tours())
        primary = compute(load_tours())
        self._shadow(label, account_id, primary, lambda: compute(tour_views(load_events())))
        return primary

    def compare(self, label: str, account_id: str, primary: list[dict[str, Any]],
                alternative_fn: Callable[[], list[dict[str, Any]]], *,
                project: Callable[[list[dict[str, Any]]], list[dict[str, Any]]]) -> None:
        """Shadow-compare an already served result with an alternative, through the same gate, confirmation and
        alerts as the insights shadow. Never raises."""
        try:
            if len(self._last_check) > _MAX_TRACKED:
                # Labels can embed a client-chosen workspace id: forget the gates rather than grow without bound.
                self._last_check.clear()
                self._suspect.clear()
                self._last_alert.clear()
            self._shadow(label, account_id, primary, alternative_fn, project)
        except Exception:  # noqa: BLE001 - the shadow path must never break the request
            logger.warning("event shadow failed label=%s account=%s", label, account_id, exc_info=True)

    def _shadow(self, label, account_id, primary, alternative_fn, project=projection) -> None:
        key = (label, account_id)
        now = self._clock()
        if now - self._last_check.get(key, float("-inf")) < self._interval:
            return
        self._last_check[key] = now
        try:
            left, right = project(primary), project(alternative_fn())
            same = canonical(left) == canonical(right)
        except Exception as exc:  # noqa: BLE001 - the shadow path must never break the request
            self._suspect.pop(key, None)
            self._report_error(label, account_id, exc)
            return
        if same:
            self._suspect.pop(key, None)
            logger.info("event read matches label=%s account=%s", label, account_id)
            return
        first_seen = self._suspect.get(key)
        if first_seen is None or now - first_seen > _SUSPECT_TTL_FACTOR * self._interval:
            # The account index is eventually consistent: one mismatch right after an edit is expected.
            self._suspect[key] = now
            logger.info("event read differs (first sighting) label=%s account=%s", label, account_id)
            return
        diff = describe_difference(left, right)
        fields = ",".join(diff["differing_fields"])
        logger.warning("event read mismatch label=%s account=%s differing_items=%s differing_fields=%s",
                       label, account_id, diff["differing_items"], fields)
        self._safe_alert(
            "mismatch", label, account_id, _MISMATCH_SUPPRESS_SEC,
            title="Event read mismatch",
            detail_fields={"label": label, "account_id": account_id, "tours_size": len(left),
                           "events_size": len(right), "differing_items": diff["differing_items"],
                           "differing_fields": fields},
            stack="", level="warning",
        )

    def _report_error(self, label: str, account_id: str, exc: Exception) -> None:
        logger.warning("event read failed label=%s account=%s", label, account_id, exc_info=True)
        self._safe_alert(
            "error", label, account_id, _ERROR_SUPPRESS_SEC,
            title="Event read failed",
            detail_fields={"label": label, "account_id": account_id, "error_type": type(exc).__name__},
            stack="", level="error",
        )

    def _safe_alert(self, kind: str, label: str, account_id: str, window: int, **kwargs: Any) -> None:
        """At most one alert of `kind` per (label, account) per `window` seconds; never raises."""
        try:
            now = self._clock()
            gate = (kind, label, account_id)
            if now - self._last_alert.get(gate, float("-inf")) < window:
                return
            self._last_alert[gate] = now
            self._alert(suppress_sec=window, **kwargs)
        except Exception:  # noqa: BLE001
            logger.warning("event reads Slack alert failed", exc_info=True)
