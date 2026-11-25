"""Shadow comparison of GET /calendar with the Event read model (step 2 web reads).

EVENTS_API_SHADOW = on | off (unset or anything else means on). While on, GET /calendar?workspace_id=... also lists
the workspace's Events (at most once per 120 s per workspace and account per warm container, through EventReads'
gate) and compares the fields the overview's next-events list reads (`core.events.next_events_projection`).
A mismatch confirmed by a second check alerts `Event read mismatch` with label `calendar_list:<workspace>` and the
differing FIELD NAMES only. The served calendar items never change."""
import logging
import os
from typing import Any, Callable

from core.events import calendar_view, next_events_projection

logger = logging.getLogger(__name__)


def shadow_mode() -> str:
    return "off" if os.environ.get("EVENTS_API_SHADOW", "").strip().lower() == "off" else "on"


class CalendarEventsShadow:
    def __init__(self, reads, repo, *, mode: Callable[[], str] = shadow_mode) -> None:
        self._reads = reads
        self._repo = repo
        self._mode = mode

    def check(self, account_id: str, workspace_id: str | None, calendar_items: list[dict[str, Any]]) -> None:
        """Never raises."""
        if not workspace_id or self._mode() == "off":
            return
        try:
            self._reads.compare(
                f"calendar_list:{workspace_id}", account_id, calendar_items,
                lambda: [calendar_view(e) for e in self._repo.list_by_workspace(workspace_id, account_id)
                         if e.get("calendar_event_id")],
                project=next_events_projection,
            )
        except Exception:  # noqa: BLE001
            logger.warning("calendar events shadow failed", exc_info=True)
