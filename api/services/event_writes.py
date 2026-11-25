"""The event write switch for the migration freeze (D5 and the migration runbook steps 5-10, docs/NAMING.md).

EVENT_WRITES=frozen refuses every event write with WritesFrozen (the router answers 503 with FROZEN_DETAIL); `on`,
unset or any other value allows them, so a typo can never freeze the club by accident. Read on every check: an env
change on the Lambda applies to the next request."""
import os

FROZEN_DETAIL = "Mantenimiento: los eventos no se pueden editar por unos minutos."


class WritesFrozen(Exception):
    """Event writes are frozen (HTTP 503)."""

    def __init__(self, detail: str = FROZEN_DETAIL) -> None:
        super().__init__(detail)
        self.detail = detail


def event_writes_mode() -> str:
    return "frozen" if os.environ.get("EVENT_WRITES", "").strip().lower() == "frozen" else "on"


class EventWrites:
    def check(self) -> None:
        """Raise WritesFrozen when event writes are frozen; call it before every event write."""
        if event_writes_mode() == "frozen":
            raise WritesFrozen()
