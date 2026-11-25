import pytest

from core.charge_subject import (
    SUBJECT_FIELDS, compare_subjects, derive_subject, expected_subject, plan_subject_backfill, same_environment,
    stored_subject, subject_attrs, subject_key, subject_update, subject_writes_enabled,
)


def no_fines(row):
    return None


def test_key_and_attrs():
    assert subject_key("order", "o1") == "order#o1"
    assert subject_key("manual", None) is None
    assert subject_attrs("order", "o1") == {"subject_type": "order", "subject_id": "o1", "subject_key": "order#o1"}
    assert subject_attrs("manual") == {"subject_type": "manual"}
    assert SUBJECT_FIELDS == ("subject_type", "subject_id", "subject_key")


def test_attrs_reject_unknown_types_and_missing_ids():
    with pytest.raises(ValueError):
        subject_attrs("party", "t1")
    with pytest.raises(ValueError):
        subject_attrs("order", "")
    with pytest.raises(ValueError):
        subject_attrs("manual", "x")


def test_derive_precedence_tournament_then_explicit_then_order_then_manual():
    assert derive_subject({"tournament_id": "ftn_1", "order_id": "o1"}) == ("finance_tournament", "ftn_1")
    assert derive_subject({"tournament_id": "ftn_1"}, ("tournament", "t9")) == ("finance_tournament", "ftn_1")
    assert derive_subject({"order_id": "o1"}, ("tournament", "t9")) == ("tournament", "t9")
    assert derive_subject({"order_id": "o1"}) == ("order", "o1")
    assert derive_subject({}) == ("manual", None)


def test_derive_ignores_an_explicit_subject_without_id():
    assert derive_subject({}, ("tournament", "")) == ("manual", None)
    assert derive_subject({}, None) == ("manual", None)


def test_stored_subject():
    assert stored_subject({"subject_type": "order", "subject_id": "o1"}) == ("order", "o1")
    assert stored_subject({}) == (None, None)


def test_update_link_and_relink_and_unlink():
    raw = {"id": "pr1", "subject_type": "manual"}
    assert subject_update(raw, "ftn_1") == (subject_attrs("finance_tournament", "ftn_1"), [])
    linked = {"id": "pr1", "tournament_id": "ftn_1", **subject_attrs("finance_tournament", "ftn_1")}
    assert subject_update(linked, "ftn_2") == (subject_attrs("finance_tournament", "ftn_2"), [])
    assert subject_update(linked, None) == ({"subject_type": "manual"}, ["subject_id", "subject_key"])


def test_unlinking_an_order_charge_falls_back_to_the_order():
    raw = {"id": "pr1", "order_id": "o1", "tournament_id": "ftn_1", **subject_attrs("finance_tournament", "ftn_1")}
    assert subject_update(raw, None) == (subject_attrs("order", "o1"), [])


def test_an_explicit_subject_survives_an_unlink_while_it_is_still_stored():
    # A card fine (subject tournament#t9) that somehow carries a tournament_id: unlinking keeps tournament#t9.
    fine = {"id": "pr1", "category": "tournament_fine", "tournament_id": "ftn_1", **subject_attrs("tournament", "t9")}
    assert subject_update(fine, None) == (subject_attrs("tournament", "t9"), [])


def test_linking_a_fine_to_a_finance_tournament_replaces_its_subject_known_limit():
    # Known limit (documented): one subject per charge, the finance link wins; after link + unlink the fine is
    # manual (its tournament is still derivable from `reference`, and the reconcile reports it as different).
    fine = {"id": "pr1", "category": "tournament_fine", "reference": "ev1", **subject_attrs("tournament", "t9")}
    assert subject_update(fine, "ftn_1") == (subject_attrs("finance_tournament", "ftn_1"), [])
    relinked = {**fine, "tournament_id": "ftn_1", **subject_attrs("finance_tournament", "ftn_1")}
    assert subject_update(relinked, None) == ({"subject_type": "manual"}, ["subject_id", "subject_key"])


def test_update_never_sets_and_removes_the_same_field():
    raw = {"id": "pr1", **subject_attrs("order", "o1"), "order_id": "o1"}
    sets, removes = subject_update(raw, None)
    assert not set(sets) & set(removes)


def test_expected_subject_rules():
    fine = {"id": "f1", "category": "tournament_fine", "reference": "ev1"}
    assert expected_subject({"id": "a", "tournament_id": "ftn_1"}, no_fines) == ("finance_tournament", "ftn_1")
    assert expected_subject(fine, lambda row: "t9") == ("tournament", "t9")
    assert expected_subject({"id": "o", "order_id": "o1"}, no_fines) == ("order", "o1")
    assert expected_subject({"id": "m"}, no_fines) == ("manual", None)
    # a fine whose event cannot be resolved (deleted, or hand-typed without reference) is unverifiable
    assert expected_subject(fine, no_fines) is None
    assert expected_subject({"id": "f2", "category": "tournament_fine"}, no_fines) == ("manual", None)


def test_plan_backfill_skips_rows_that_already_have_a_subject():
    rows = [
        {"id": "a", "account_id": "acc1", "tournament_id": "ftn_1"},
        {"id": "b", "account_id": "acc1", "order_id": "o1", "subject_type": "order", "subject_id": "o1"},
        {"id": "c", "account_id": "acc1"},
        {"id": "f", "account_id": "acc1", "category": "tournament_fine", "reference": "ev_gone"},
    ]
    plan = plan_subject_backfill(rows, no_fines)
    assert plan["updates"] == [("a", subject_attrs("finance_tournament", "ftn_1")),
                               ("c", subject_attrs("manual")),
                               ("f", subject_attrs("manual"))]
    assert plan["already"] == 1
    assert plan["unresolved_fines"] == ["f"]
    assert plan["counts"] == {"finance_tournament": 1, "manual": 2}


def test_compare_reports_missing_different_and_unverifiable():
    rows = [
        {"id": "a", "tournament_id": "ftn_1", **subject_attrs("finance_tournament", "ftn_1")},  # ok
        {"id": "b", "tournament_id": "ftn_2", **subject_attrs("finance_tournament", "ftn_1")},  # different
        {"id": "c"},  # missing
        {"id": "f", "category": "tournament_fine", "reference": "ev_gone", **subject_attrs("tournament", "t9")},
    ]
    drift = compare_subjects(rows, no_fines)
    assert drift["missing"] == ["c"]
    assert drift["different"] == [("b", ("finance_tournament", "ftn_2"), ("finance_tournament", "ftn_1"))]
    assert drift["unverifiable"] == ["f"]


def test_compare_flags_a_stale_key():
    row = {"id": "a", "order_id": "o1", "subject_type": "order", "subject_id": "o1", "subject_key": "order#old"}
    assert compare_subjects([row], no_fines)["different"] == [("a", ("order", "o1"), ("order", "o1"))]


def test_same_environment():
    assert same_environment("jmanage-dev-PaymentRequest", "jmanage-dev-Tournament")
    assert same_environment("jmanage-prod-A", "jmanage-prod-B")
    assert not same_environment("jmanage-dev-A", "jmanage-prod-B")


def test_writes_switch(monkeypatch):
    monkeypatch.delenv("CHARGE_SUBJECT_WRITES", raising=False)
    assert subject_writes_enabled()
    monkeypatch.setenv("CHARGE_SUBJECT_WRITES", " OFF ")
    assert not subject_writes_enabled()
    monkeypatch.setenv("CHARGE_SUBJECT_WRITES", "anything")
    assert subject_writes_enabled()


from core.charge_subject import make_fine_resolver  # noqa: E402


def test_fine_resolver_follows_event_match_tournament_and_checks_the_account():
    events = {"ev1": {"id": "ev1", "match_id": "m1"}, "ev2": {"id": "ev2", "match_id": "m_gone"}}
    matches = {"m1": {"id": "m1", "tournament_id": "t9"}}
    tournaments = {"t9": {"id": "t9", "account_id": "acc1"}}
    calls = []
    resolve = make_fine_resolver(lambda i: calls.append(i) or events.get(i), matches.get, tournaments.get)
    assert resolve({"account_id": "acc1", "reference": "ev1"}) == "t9"
    assert resolve({"account_id": "acc2", "reference": "ev1"}) is None  # another club's tournament
    assert resolve({"account_id": "acc1", "reference": "ev2"}) is None
    assert resolve({"account_id": "acc1", "reference": "nope"}) is None
    assert resolve({"account_id": "acc1"}) is None
    resolve({"account_id": "acc1", "reference": "ev1"})
    assert calls.count("ev1") == 1  # cached


def test_fine_resolver_needs_an_account_on_both_sides():
    events = {"ev1": {"id": "ev1", "match_id": "m1"}}
    matches = {"m1": {"id": "m1", "tournament_id": "t9"}}
    resolve = make_fine_resolver(events.get, matches.get, {"t9": {"id": "t9"}}.get)  # tournament without account
    assert resolve({"reference": "ev1"}) is None  # neither side has an account
    resolve = make_fine_resolver(events.get, matches.get, {"t9": {"id": "t9", "account_id": "acc1"}}.get)
    assert resolve({"reference": "ev1"}) is None  # the charge has no account
