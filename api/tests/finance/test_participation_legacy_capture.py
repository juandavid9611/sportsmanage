"""The golden record of the legacy per-person views (tests/fixtures/participation_fold/legacy_views.json) is what
the CURRENT code returns. Lives only while the legacy map-writing code exists; the record is frozen afterwards and
the compat rendering is tested against it."""
from tests.fixtures.participation_fold.capture_legacy_views import capture, load_fixture


def test_the_golden_record_is_what_the_legacy_code_returns(finance_db, monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    assert capture() == load_fixture()
