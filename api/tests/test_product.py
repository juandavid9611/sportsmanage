# api/tests/test_product.py
from core.product import CLUB, PRODUCTS, TOURNAMENT, account_product, product_backfill_updates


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
