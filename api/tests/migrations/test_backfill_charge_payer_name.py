"""Pure planning of the payer-name backfill: which charges get the user's name instead of their email."""
from unittest import mock

with mock.patch("dotenv.load_dotenv"):  # never load a developer's real env file
    from migrations.backfill_charge_payer_name import needs_name, plan

USERS = {
    "u1": {"id": "u1", "user_name": "Santiago Hincapie", "email": "santi@example.com"},
    "u2": {"id": "u2", "email": "noname@example.com"},
}


def row(pr_id, user_id, name, email):
    return {"id": pr_id, "user_id": user_id, "payment_request_to": {"id": user_id, "name": name, "email": email}}


def test_needs_name_only_when_missing_or_equal_to_the_email():
    assert needs_name({"name": "santi@example.com", "email": "santi@example.com"})
    assert needs_name({"name": "SANTI@example.com ", "email": "santi@example.com"})
    assert needs_name({"name": "", "email": "santi@example.com"})
    assert not needs_name({"name": "Santiago", "email": "santi@example.com"})
    assert not needs_name(None)


def test_plan_repairs_email_named_rows_and_skips_users_without_a_name():
    charges = [
        row("a", "u1", "santi@example.com", "santi@example.com"),
        row("b", "u1", "Santiago Hincapie", "santi@example.com"),  # already fine
        row("c", "u2", "noname@example.com", "noname@example.com"),
        row("d", "gone", "x@example.com", "x@example.com"),
    ]
    to_update, skipped = plan(charges, USERS.get)
    assert to_update == [("a", "santi@example.com", "Santiago Hincapie")]
    assert [pr_id for pr_id, _ in skipped] == ["c", "d"]
