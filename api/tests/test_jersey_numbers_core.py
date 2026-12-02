"""Pure rules of the shop jersey numbers (core/jersey_numbers.py)."""
import pytest

from core.jersey_numbers import (
    CLAIM_FOR, NUMBERS, RELEASE_BACK_TO_RESERVED, RELEASE_DELETE, RELEASE_REMOVE_ORDER, RELEASE_SKIP,
    JerseyNumberError, board, can_claim, claim_id, conflict_message, parse_number, release_action, status_for,
    workspace_claim_ids,
)


@pytest.mark.parametrize("value", [0, 1, 50, 99])
def test_integers_0_to_99_are_numbers(value):
    assert parse_number(value) == value


@pytest.mark.parametrize("value", [-1, 100, 3.5, 7.0, "7", "", None, True, False, [7], {"n": 7}])
def test_anything_else_is_refused(value):
    with pytest.raises(JerseyNumberError):
        parse_number(value)


def test_claim_ids_are_deterministic_and_reject_ambiguous_parts():
    assert claim_id("vittoriacd", "male", 7) == "jersey#vittoriacd#male#7"
    ids = workspace_claim_ids("acc", "ws")
    assert len(ids) == 100 and ids[0] == "jersey#acc#ws#0" and ids[-1] == "jersey#acc#ws#99"
    for account, workspace in (("a#b", "ws"), ("acc", "w#s"), ("", "ws"), ("acc", None)):
        with pytest.raises(JerseyNumberError):
            claim_id(account, workspace, 1)
    with pytest.raises(JerseyNumberError):
        claim_id("acc", "ws", 100)


FREE = None
TAKEN_BY_A = {"state": "taken", "owner_user_id": "a", "owner_user_ids": ["a"], "order_ids": {"o1"}}
RESERVED_FOR_C = {"state": "reserved", "reserved": True, "owner_user_id": "c", "owner_user_ids": ["c", "c2"]}


def test_who_can_claim():
    assert can_claim(FREE, "anyone")
    assert can_claim(TAKEN_BY_A, "a")  # the same player buying a second combo keeps the number
    assert not can_claim(TAKEN_BY_A, "b")
    assert can_claim(RESERVED_FOR_C, "c") and can_claim(RESERVED_FOR_C, "c2")  # the second account of the person
    assert not can_claim(RESERVED_FOR_C, "a")


def test_statuses_never_say_whose():
    assert status_for(FREE, "a") == "free"
    assert status_for(TAKEN_BY_A, "a") == "mine"
    assert status_for(TAKEN_BY_A, "b") == "taken"
    assert status_for(RESERVED_FOR_C, "c2") == "mine"
    assert status_for(RESERVED_FOR_C, "a") == "reserved"
    taken_reserved = {**RESERVED_FOR_C, "state": "taken", "order_ids": {"o2"}}
    assert status_for(taken_reserved, "a") == "taken"


def test_board_has_100_numbers_and_ignores_other_tenants():
    claims = [
        {**TAKEN_BY_A, "claim_for": CLAIM_FOR, "account": "acc", "workspace": "ws", "number": 7},
        {**RESERVED_FOR_C, "claim_for": CLAIM_FOR, "account": "acc", "workspace": "ws", "number": 9},
        {**TAKEN_BY_A, "claim_for": CLAIM_FOR, "account": "other", "workspace": "ws", "number": 8},
        {**TAKEN_BY_A, "claim_for": CLAIM_FOR, "account": "acc", "workspace": "other", "number": 10},
        {**TAKEN_BY_A, "claim_for": "something-else", "account": "acc", "workspace": "ws", "number": 11},
    ]
    out = board(claims, "acc", "ws", "b")
    assert [row["number"] for row in out] == list(NUMBERS)
    statuses = {row["number"]: row["status"] for row in out}
    assert (statuses[7], statuses[9], statuses[8], statuses[10], statuses[11]) == (
        "taken", "reserved", "free", "free", "free")
    assert set(out[0]) == {"number", "status"}  # never the owner
    assert {r["number"]: r["status"] for r in board(claims, "acc", "ws", "a")}[7] == "mine"


def test_release_actions():
    assert release_action(None, "o1") == RELEASE_SKIP
    assert release_action(TAKEN_BY_A, "o9") == RELEASE_SKIP  # the order does not hold it
    assert release_action(TAKEN_BY_A, "o1") == RELEASE_DELETE
    assert release_action({**TAKEN_BY_A, "order_ids": {"o1", "o2"}}, "o1") == RELEASE_REMOVE_ORDER
    assert release_action({**RESERVED_FOR_C, "state": "taken", "order_ids": {"o3"}}, "o3") == RELEASE_BACK_TO_RESERVED
    assert release_action(RESERVED_FOR_C, "o3") == RELEASE_SKIP  # reserved, no order


def test_conflict_message_is_spanish_and_names_the_numbers():
    assert "camiseta 7" in conflict_message([7])
    assert "7, 9" in conflict_message([9, 7, 7])
