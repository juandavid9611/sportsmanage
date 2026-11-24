# api/tests/services/test_invitation_service.py
from datetime import datetime, timezone

import pytest

from tests.services.invitation_support import Fx, FakeAccounts, make_service, past
from services.invitation_service import InvitationAuthenticationRequired


def team_invite(svc, email="owner@x.com"):
    return svc.create_for_team(account_id="acc1", tournament_id="t1", tournament_team_id="team1", email=email)


def test_admin_invitation_row_and_idempotency():
    svc, fx = make_service()
    first = svc.create_admin_invitation(account_id="acc1", email="Boss@Club.com")
    again = svc.create_admin_invitation(account_id="acc1", email="boss@club.com")
    assert again["id"] == first["id"]
    assert first["invitation_type"] == "admin"
    assert first["status"] == "pending"
    assert "tournament_id" not in first and "tournament_team_id" not in first
    assert len(fx.notifications.admin_invited_calls) == 1


def test_team_invitation_row_expiry_and_idempotency():
    svc, fx = make_service()
    first = team_invite(svc)
    again = team_invite(svc)
    assert again["id"] == first["id"]
    assert first["invitation_type"] == "team_owner"
    assert first["tournament_id"] == "t1" and first["tournament_team_id"] == "team1"
    assert len(first["token"]) >= 40
    days = (datetime.fromisoformat(first["expires_at"]) - datetime.now(timezone.utc)).days
    assert 13 <= days <= 14
    assert len(fx.notifications.team_owner_invited_calls) == 1


def test_public_summary_for_admin_and_team_owner():
    svc, fx = make_service()
    admin = svc.create_admin_invitation(account_id="acc1", email="boss@club.com")
    team = team_invite(svc)
    s_admin = svc.get_public_summary(token=admin["token"])
    s_team = svc.get_public_summary(token=team["token"])
    assert s_admin["invitation_type"] == "admin" and s_admin["tournament_id"] is None
    assert s_admin["organizer_account_name"] == "Liga Norte" and s_admin["email_has_existing_user"] is False
    assert s_team["invitation_type"] == "team_owner"
    assert s_team["tournament_name"] == "Copa" and s_team["team_name"] == "Los Tigres"


def test_expired_pending_invitation_flips_to_expired_and_never_accepts():
    svc, fx = make_service()
    inv = team_invite(svc)
    fx.invitations.rows[inv["id"]]["expires_at"] = past()
    assert svc.get_public_summary(token=inv["token"]) is None
    assert fx.invitations.rows[inv["id"]]["status"] == "expired"
    with pytest.raises(ValueError, match="is expired"):
        svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)


def test_revoked_invitation_has_no_summary_and_never_accepts():
    svc, fx = make_service()
    inv = team_invite(svc)
    svc.revoke(account_id="acc1", tournament_team_id="team1")
    assert svc.get_public_summary(token=inv["token"]) is None
    with pytest.raises(ValueError, match="is revoked"):
        svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)


def test_unknown_token_is_invalid():
    svc, fx = make_service()
    with pytest.raises(ValueError, match="Invalid invitation token"):
        svc.accept(token="nope", password="x", authenticated_user_id=None, authenticated_email=None)


def test_accepting_a_team_owner_invitation_as_a_new_user():
    svc, fx = make_service()
    inv = team_invite(svc)
    out = svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)
    assert out == {"account_id": "acc1", "invitation_type": "team_owner",
                   "tournament_id": "t1", "tournament_team_id": "team1"}
    assert fx.cognito.created[0]["role"] == "user"
    assert fx.users.created[0]["email"] == "owner@x.com"
    assert fx.memberships.created == [
        {"user_id": "sub-owner@x.com", "account_id": "acc1", "workspace_id": "ws_main", "role": "team_owner"}]
    assert fx.teams.rows["team1"]["owner_user_id"] == "sub-owner@x.com"
    assert fx.invitations.rows[inv["id"]]["status"] == "accepted"
    assert fx.invitations.rows[inv["id"]]["accepted_by_user_id"] == "sub-owner@x.com"


def test_accepting_as_a_new_user_needs_a_password():
    svc, fx = make_service()
    inv = team_invite(svc)
    with pytest.raises(ValueError, match="Password required"):
        svc.accept(token=inv["token"], password=None, authenticated_user_id=None, authenticated_email=None)


def test_existing_email_must_authenticate():
    svc, fx = make_service()
    fx.users.by_email["owner@x.com"] = {"id": "u1"}
    inv = team_invite(svc)
    with pytest.raises(InvitationAuthenticationRequired):
        svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)


def test_authenticated_email_must_match_the_invitation():
    svc, fx = make_service()
    inv = team_invite(svc)
    with pytest.raises(ValueError, match="email does not match"):
        svc.accept(token=inv["token"], password=None, authenticated_user_id="u1", authenticated_email="other@x.com")


def test_admin_invite_promotes_an_existing_user_who_already_has_a_membership():
    svc, fx = make_service()
    fx.memberships.existing = [{"workspace_id": "ws_main", "role": "team_owner"}]
    inv = svc.create_admin_invitation(account_id="acc1", email="owner@x.com")
    out = svc.accept(token=inv["token"], password=None, authenticated_user_id="u1", authenticated_email="owner@x.com")
    assert out["invitation_type"] == "admin"
    assert fx.cognito.field_updates == [("owner@x.com", "custom:role", "admin")]
    assert fx.memberships.role_updates == [
        {"user_id": "u1", "account_id": "acc1", "workspace_id": "ws_main", "role": "admin"}]
    assert fx.memberships.created == []


def test_team_owner_invite_keeps_an_existing_membership_role():
    svc, fx = make_service()
    fx.memberships.existing = [{"workspace_id": "ws_main", "role": "admin"}]
    inv = team_invite(svc)
    svc.accept(token=inv["token"], password=None, authenticated_user_id="u1", authenticated_email="owner@x.com")
    assert fx.memberships.role_updates == [] and fx.memberships.created == []
    assert fx.teams.rows["team1"]["owner_user_id"] == "u1"


def test_accept_needs_a_default_workspace_on_the_account():
    fx = Fx(accounts=FakeAccounts(settings={}))
    svc, fx = make_service(fx)
    inv = team_invite(svc)
    with pytest.raises(ValueError, match="no default workspace"):
        svc.accept(token=inv["token"], password=None, authenticated_user_id="u1", authenticated_email="owner@x.com")


def test_resend_rotates_the_token_on_the_same_row_and_sends_again():
    svc, fx = make_service()
    inv = team_invite(svc)
    again = svc.resend(account_id="acc1", tournament_team_id="team1")
    assert again["id"] == inv["id"] and again["token"] != inv["token"]
    assert len(fx.notifications.team_owner_invited_calls) == 2


def test_resend_without_a_pending_row_creates_one():
    svc, fx = make_service()
    created = svc.resend(account_id="acc1", tournament_team_id="team1")
    assert created["status"] == "pending" and len(fx.invitations.rows) == 1


def test_resend_needs_a_contact_email_and_a_team_of_the_account():
    svc, fx = make_service()
    fx.teams.rows["team1"]["contact_email"] = None
    with pytest.raises(ValueError, match="no contact_email"):
        svc.resend(account_id="acc1", tournament_team_id="team1")
    fx.teams.rows["team1"]["contact_email"] = "owner@x.com"
    fx.tournaments.rows["t1"]["account_id"] = "someone-else"
    with pytest.raises(ValueError, match="not found in account"):
        svc.resend(account_id="acc1", tournament_team_id="team1")


def test_list_for_tournament_is_scoped_to_the_account():
    svc, fx = make_service()
    team_invite(svc)
    fx.invitations.rows["foreign"] = {"id": "foreign", "account_id": "other", "tournament_id": "t1",
                                      "token": "tk", "email": "z@z.com", "status": "pending"}
    listed = svc.list_for_tournament(account_id="acc1", tournament_id="t1")
    assert len(listed) == 1 and listed[0]["account_id"] == "acc1"


def test_team_owner_reinvite_after_acceptance_returns_the_accepted_row_and_does_not_resend():
    svc, fx = make_service()
    inv = team_invite(svc)
    svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)
    again = team_invite(svc)
    assert again["id"] == inv["id"]
    assert again["status"] == "accepted"
    assert len(fx.notifications.team_owner_invited_calls) == 1


def test_admin_reinvite_after_acceptance_returns_the_accepted_row_and_does_not_resend():
    svc, fx = make_service()
    inv = svc.create_admin_invitation(account_id="acc1", email="boss@club.com")
    svc.accept(token=inv["token"], password=None, authenticated_user_id="u9", authenticated_email="boss@club.com")
    again = svc.create_admin_invitation(account_id="acc1", email="boss@club.com")
    assert again["id"] == inv["id"]
    assert again["status"] == "accepted"
    assert len(fx.notifications.admin_invited_calls) == 1


def test_pending_but_past_expiry_is_expired_by_accept_itself():
    svc, fx = make_service()
    inv = team_invite(svc)
    fx.invitations.rows[inv["id"]]["expires_at"] = past()
    with pytest.raises(ValueError, match=r"^Invitation expired$"):
        svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)
    assert fx.invitations.rows[inv["id"]]["status"] == "expired"
    assert fx.cognito.created == [] and fx.memberships.created == []


def test_accepted_token_cannot_be_reused():
    svc, fx = make_service()
    inv = team_invite(svc)
    svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)
    with pytest.raises(ValueError, match="is accepted"):
        svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)


def test_team_invite_with_different_email_casing_creates_a_second_row_current_behavior():
    # CURRENT behavior, not endorsed: the team path does not normalize email case, and the
    # real repo lookup is case-sensitive, so a re-invite with different casing is a new row.
    svc, fx = make_service()
    first = team_invite(svc, email="owner@x.com")
    second = team_invite(svc, email="Owner@X.com")
    assert second["id"] != first["id"]
    assert len(fx.invitations.rows) == 2
    assert len(fx.notifications.team_owner_invited_calls) == 2


def legacy_team_invite(svc, fx, stored):
    """A pending team invitation whose row predates invitation_type (key missing) or stores None."""
    inv = team_invite(svc)
    if stored == "missing":
        del fx.invitations.rows[inv["id"]]["invitation_type"]
    else:
        fx.invitations.rows[inv["id"]]["invitation_type"] = None
    return inv


@pytest.mark.parametrize("stored", ["missing", "none"])
def test_legacy_row_without_invitation_type_summarises_as_team_owner(stored):
    svc, fx = make_service()
    inv = legacy_team_invite(svc, fx, stored)
    summary = svc.get_public_summary(token=inv["token"])
    assert summary["tournament_name"] == "Copa" and summary["team_name"] == "Los Tigres"


@pytest.mark.parametrize("stored", ["missing", "none"])
def test_legacy_row_without_invitation_type_accepts_as_team_owner(stored):
    svc, fx = make_service()
    inv = legacy_team_invite(svc, fx, stored)
    svc.accept(token=inv["token"], password="Pw123456!", authenticated_user_id=None, authenticated_email=None)
    assert fx.memberships.created == [
        {"user_id": "sub-owner@x.com", "account_id": "acc1", "workspace_id": "ws_main", "role": "team_owner"}]
    assert fx.teams.rows["team1"]["owner_user_id"] == "sub-owner@x.com"
