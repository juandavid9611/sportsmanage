"""EventWrites: EVENT_WRITES=frozen refuses every event write (the migration freeze); anything else allows them."""
import pytest

from services.event_writes import FROZEN_DETAIL, EventWrites, WritesFrozen, event_writes_mode


@pytest.mark.parametrize("value", [None, "", "on", "ON", " on ", "off", "shadow", "freeze", "garbage"])
def test_writes_are_on_unless_the_env_says_frozen(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("EVENT_WRITES", raising=False)
    else:
        monkeypatch.setenv("EVENT_WRITES", value)
    assert event_writes_mode() == "on"
    EventWrites().check()  # does not raise


@pytest.mark.parametrize("value", ["frozen", "FROZEN", " Frozen "])
def test_frozen_refuses_every_write(monkeypatch, value):
    monkeypatch.setenv("EVENT_WRITES", value)
    assert event_writes_mode() == "frozen"
    with pytest.raises(WritesFrozen) as exc:
        EventWrites().check()
    assert str(exc.value) == FROZEN_DETAIL


def test_the_mode_is_read_on_every_check(monkeypatch):
    writes = EventWrites()
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    with pytest.raises(WritesFrozen):
        writes.check()
    monkeypatch.setenv("EVENT_WRITES", "on")
    writes.check()


def test_the_detail_is_the_spanish_maintenance_message():
    assert FROZEN_DETAIL == "Mantenimiento: los eventos no se pueden editar por unos minutos."
