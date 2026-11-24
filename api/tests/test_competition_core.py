import pytest

from core.competition import (
    SUBJECT_KINDS, competition_subject, parse_subject_key, subject_key, to_competition,
)


def test_subject_keys_round_trip():
    assert competition_subject("ab12") == "competition#ab12"
    assert parse_subject_key("competition#ab12") == ("competition", "ab12")
    assert parse_subject_key(subject_key("event", "cal_c1")) == ("event", "cal_c1")
    assert SUBJECT_KINDS == ("competition", "event")


def test_an_id_may_itself_contain_the_separator():
    assert parse_subject_key("event#t1#x") == ("event", "t1#x")


@pytest.mark.parametrize("bad", [None, "", "competition", "competition#", "order#1", "#1", 42])
def test_parse_rejects_what_is_not_a_subject(bad):
    assert parse_subject_key(bad) is None


def test_subject_key_rejects_unknown_kinds_and_empty_ids():
    with pytest.raises(ValueError):
        subject_key("tournament", "x")
    with pytest.raises(ValueError):
        subject_key("competition", " ")


def test_competition_view_of_a_club_tournament_row():
    row = {"id": "ab12", "account_id": "acc1", "workspace_id": "ws1", "name": "Liga", "category": "Sub-15",
           "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "x"}
    assert to_competition(row) == {"id": "ab12", "workspaceId": "ws1", "name": "Liga", "category": "Sub-15",
                                   "createdAt": "2026-01-01T00:00:00+00:00", "subject": "competition#ab12"}
