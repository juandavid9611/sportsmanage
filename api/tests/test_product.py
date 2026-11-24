# api/tests/test_product.py
from core.product import (
    CLUB,
    PRODUCTS,
    TOURNAMENT,
    account_product,
    product_backfill_plan,
    product_backfill_updates,
)


def test_top_level_product_wins_over_the_legacy_setting():
    assert account_product({"product": TOURNAMENT, "settings": {"account_type": CLUB}}) == TOURNAMENT


def test_legacy_account_falls_back_to_settings_account_type():
    assert account_product({"settings": {"account_type": TOURNAMENT}}) == TOURNAMENT


def test_missing_everything_counts_as_club():
    for account in (None, {}, {"settings": None}, {"settings": {}}):
        assert account_product(account) == CLUB


def test_empty_product_string_falls_back():
    assert account_product({"product": "", "settings": {"account_type": TOURNAMENT}}) == TOURNAMENT


def test_unknown_value_is_returned_as_is_so_callers_can_reject_it():
    assert account_product({"settings": {"account_type": "federation"}}) == "federation"


def test_products_are_club_and_tournament():
    assert PRODUCTS == (CLUB, TOURNAMENT)


def test_backfill_sets_product_only_where_missing():
    accounts = [
        {"id": "a1", "settings": {"account_type": "tournament"}},
        {"id": "a2", "settings": {}},
        {"id": "a3", "product": "club", "settings": {"account_type": "club"}},
        {"id": "a4", "settings": {"account_type": "federation"}},
    ]
    updates, skipped = product_backfill_updates(accounts)
    assert updates == [("a1", "tournament"), ("a2", "club")]
    assert skipped == [("a4", "federation")]


def test_backfill_plan_separates_explicit_defaulted_skipped_and_already_set():
    accounts = [
        {"id": "a1", "settings": {"account_type": "tournament"}},
        {"id": "a2", "settings": {}},
        {"id": "a3", "product": "club", "settings": {"account_type": "club"}},
        {"id": "a4", "settings": {"account_type": "federation"}},
        {"id": "a5", "settings": {"account_type": "club"}},
        {"id": "a6"},
    ]
    explicit, defaulted, skipped = product_backfill_plan(accounts)
    assert explicit == [("a1", "tournament"), ("a5", "club")]
    assert defaulted == [("a2", "club"), ("a6", "club")]
    assert skipped == [("a4", "federation")]


def test_backfill_plan_treats_none_and_empty_account_type_as_defaulted():
    accounts = [
        {"id": "n1", "settings": None},
        {"id": "n2", "settings": {"account_type": ""}},
        {"id": "n3", "settings": {"account_type": None}},
    ]
    explicit, defaulted, skipped = product_backfill_plan(accounts)
    assert explicit == []
    assert defaulted == [("n1", "club"), ("n2", "club"), ("n3", "club")]
    assert skipped == []


def test_backfill_plan_preserves_input_order_within_each_list():
    accounts = [
        {"id": "z", "settings": {"account_type": "club"}},
        {"id": "b", "settings": {"account_type": "tournament"}},
        {"id": "m", "settings": {"account_type": "club"}},
    ]
    explicit, _, _ = product_backfill_plan(accounts)
    assert explicit == [("z", "club"), ("b", "tournament"), ("m", "club")]


def test_backfill_updates_is_unchanged_and_still_includes_defaulted():
    accounts = [
        {"id": "a1", "settings": {"account_type": "tournament"}},
        {"id": "a2"},
        {"id": "a3", "settings": {"account_type": "federation"}},
    ]
    assert product_backfill_updates(accounts) == (
        [("a1", "tournament"), ("a2", "club")],
        [("a3", "federation")],
    )
