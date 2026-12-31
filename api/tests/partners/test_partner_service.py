"""Partners ("aliados"), phase 1: the club admin creates, invites, activates and deactivates; the partner user joins
the club with a tier-0 role, never mixes with the club's own users, and loses access when it is deactivated."""

import pytest

from core.partners import PartnerError
from tests.partners.support import CLUB, OTHER_CLUB, invite_and_accept, make_world, new_partner


def test_create_links_the_partner_to_the_club(finance_db):
    world = make_world()
    view = new_partner(world)
    assert view["name"] == "Elite Motion Lab" and view["type"] == "salud"
    assert view["link_status"] == "active" and view["owned_by_this_club"] is True
    assert [p["id"] for p in world.svc.list_for_account(CLUB)] == [view["id"]]
    assert world.svc.list_for_account(OTHER_CLUB) == []


def test_invalid_type_is_refused(finance_db):
    world = make_world()
    with pytest.raises(PartnerError) as exc:
        world.svc.create(CLUB, {"name": "X", "type": "otro"}, actor_id="a")
    assert exc.value.kind == "invalid"


def test_invitation_accept_gives_the_partner_role_and_a_partner_user_row(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")

    assert world.memberships.role(user_id, CLUB) == "aliado_salud"
    assert world.partner_users.get(user_id)["partner_id"] == partner["id"]
    assert world.cognito.created[0]["role"] == "aliado_salud"
    view = world.svc.get_for_account(CLUB, partner["id"])
    assert [u["user_id"] for u in view["users"]] == [user_id]
    assert view["invitations"] == []  # accepted invitations leave the pending list


def test_commercial_partner_gets_the_commercial_role(finance_db):
    world = make_world()
    partner = new_partner(world, name="FL Shop 10", type_="comercial")
    user_id = invite_and_accept(world, partner["id"], "ventas@flshop10.co")
    assert world.memberships.role(user_id, CLUB) == "aliado_comercial"


def test_pending_invitation_exposes_a_shareable_link_and_is_idempotent(finance_db):
    world = make_world()
    partner = new_partner(world)
    first = world.svc.invite(CLUB, partner["id"], "Fisio@MotionLab.co")
    again = world.svc.invite(CLUB, partner["id"], "fisio@motionlab.co")
    assert len(first["invitations"]) == len(again["invitations"]) == 1
    inv = first["invitations"][0]
    assert inv["email"] == "fisio@motionlab.co" and inv["invite_url"].endswith("/invite/" + next(
        r["token"] for r in world.invitation_rows.rows.values()))
    assert len(world.notifications.partner_invited_calls) == 1
    assert world.notifications.partner_invited_calls[0]["club_name"] == "CD Vittoria"


def test_a_club_user_email_cannot_be_invited_as_partner(finance_db):
    world = make_world()
    partner = new_partner(world)
    world.users.add("player1", "jugador@gmail.com")
    world.memberships.add("player1", CLUB, "user", status="disabled")  # even a disabled membership counts
    with pytest.raises(PartnerError) as exc:
        world.svc.invite(CLUB, partner["id"], "jugador@gmail.com")
    assert exc.value.kind == "conflict"


def test_a_club_user_cannot_accept_a_partner_invitation_signed_in(finance_db):
    world = make_world()
    partner = new_partner(world)
    world.svc.invite(CLUB, partner["id"], "coach@vittoria.co")
    # the email became a club user after the invitation was sent
    world.memberships.add("coach1", CLUB, "coach")
    inv = next(iter(world.invitation_rows.rows.values()))
    with pytest.raises(ValueError, match="usuario del club"):
        world.invitations.accept(token=inv["token"], password=None, authenticated_user_id="coach1",
                                 authenticated_email="coach@vittoria.co")
    assert world.memberships.role("coach1", CLUB) == "coach"  # untouched
    assert world.partner_users.get("coach1") is None


def test_a_user_of_one_partner_cannot_join_another(finance_db):
    world = make_world()
    lab = new_partner(world)
    shop = new_partner(world, name="Vass Red", type_="comercial")
    user_id = invite_and_accept(world, lab["id"], "fisio@motionlab.co")
    world.users.add(user_id, "fisio@motionlab.co")
    with pytest.raises(PartnerError, match="otro aliado"):
        world.svc.invite(CLUB, shop["id"], "fisio@motionlab.co")


def test_deactivating_the_link_disables_every_user_and_blocks_new_accepts(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    world.svc.invite(CLUB, partner["id"], "otra@motionlab.co")

    view = world.svc.set_link_status(CLUB, partner["id"], "disabled")
    assert view["link_status"] == "disabled"
    assert world.memberships.role(user_id, CLUB) is None  # no active membership: every request is refused
    with pytest.raises(PartnerError):
        world.svc.portal_me(user_id, CLUB)
    pending = next(i for i in world.invitation_rows.rows.values() if i["status"] == "pending")
    with pytest.raises(ValueError, match="no está activo"):
        world.invitations.accept(token=pending["token"], password="Clave123!", authenticated_user_id=None,
                                 authenticated_email=None)
    assert world.cognito.created[-1]["user_email"] != "otra@motionlab.co"  # refused before creating the user
    with pytest.raises(PartnerError):
        world.svc.invite(CLUB, partner["id"], "tercera@motionlab.co")

    world.svc.set_link_status(CLUB, partner["id"], "active")
    assert world.memberships.role(user_id, CLUB) == "aliado_salud"


def test_one_user_can_be_disabled_and_enabled(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    view = world.svc.set_user_status(CLUB, partner["id"], user_id, active=False)
    assert view["users"][0]["status"] == "disabled"
    assert world.memberships.role(user_id, CLUB) is None
    world.svc.set_user_status(CLUB, partner["id"], user_id, active=True)
    assert world.memberships.role(user_id, CLUB) == "aliado_salud"


def test_reactivating_the_partner_keeps_a_user_the_admin_disabled_by_hand(finance_db):
    world = make_world()
    partner = new_partner(world)
    kept = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    removed = invite_and_accept(world, partner["id"], "salio@motionlab.co")
    world.svc.set_user_status(CLUB, partner["id"], removed, active=False)

    world.svc.set_link_status(CLUB, partner["id"], "disabled")
    world.svc.set_link_status(CLUB, partner["id"], "active")
    assert world.memberships.role(kept, CLUB) == "aliado_salud"
    assert world.memberships.role(removed, CLUB) is None


def test_disabling_a_user_while_the_partner_is_off_survives_the_reactivation(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    world.svc.set_link_status(CLUB, partner["id"], "disabled")
    world.svc.set_user_status(CLUB, partner["id"], user_id, active=False)
    world.svc.set_link_status(CLUB, partner["id"], "active")
    assert world.memberships.role(user_id, CLUB) is None


def test_while_the_partner_is_off_the_admin_chooses_who_returns(finance_db):
    world = make_world()
    partner = new_partner(world)
    stays = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    left = invite_and_accept(world, partner["id"], "salio@motionlab.co")
    view = world.svc.set_link_status(CLUB, partner["id"], "disabled")
    assert {u["email"]: u["returns_on_reactivation"] for u in view["users"]} == {
        "fisio@motionlab.co": True, "salio@motionlab.co": True}

    view = world.svc.set_user_status(CLUB, partner["id"], left, active=False)
    assert {u["email"]: u["returns_on_reactivation"] for u in view["users"]}["salio@motionlab.co"] is False
    assert world.memberships.role(stays, CLUB) is None  # nobody enters while the partner is off

    world.svc.set_user_status(CLUB, partner["id"], left, active=True)  # changed their mind: back on the list
    world.svc.set_user_status(CLUB, partner["id"], left, active=False)
    view = world.svc.set_link_status(CLUB, partner["id"], "active")
    assert world.memberships.role(stays, CLUB) == "aliado_salud"
    assert world.memberships.role(left, CLUB) is None
    assert not any(u["returns_on_reactivation"] for u in view["users"])


def test_repeating_a_deactivation_finishes_a_cut_short_loop(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    world.svc.set_link_status(CLUB, partner["id"], "disabled")
    world.memberships.enable_membership(user_id, CLUB, "ws_main")  # as if the loop had stopped before this user
    world.svc.set_link_status(CLUB, partner["id"], "disabled")
    assert world.memberships.role(user_id, CLUB) is None


def test_removing_a_user_after_a_cut_short_deactivation_disables_the_membership(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    world.svc.set_link_status(CLUB, partner["id"], "disabled")
    world.memberships.enable_membership(user_id, CLUB, "ws_main")  # as if the loop had stopped before this user
    world.svc.set_user_status(CLUB, partner["id"], user_id, active=False)
    assert world.memberships.role(user_id, CLUB) is None
    world.svc.set_link_status(CLUB, partner["id"], "active")
    assert world.memberships.role(user_id, CLUB) is None


def test_admin_can_clear_optional_fields_but_not_the_name(finance_db):
    world = make_world()
    partner = world.svc.create(CLUB, {"name": "La Oficina", "type": "comercial", "website": "laoficina.co",
                                      "description": "Convenio"}, actor_id="admin1")
    view = world.svc.update(CLUB, partner["id"], {"website": None, "description": ""})
    assert view["website"] is None and view["description"] is None and view["name"] == "La Oficina"
    with pytest.raises(PartnerError) as exc:
        world.svc.update(CLUB, partner["id"], {"name": None})
    assert exc.value.kind == "invalid"


def test_another_club_cannot_see_or_touch_a_partner_it_is_not_linked_to(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    for call in (
        lambda: world.svc.get_for_account(OTHER_CLUB, partner["id"]),
        lambda: world.svc.update(OTHER_CLUB, partner["id"], {"name": "Hack"}),
        lambda: world.svc.set_link_status(OTHER_CLUB, partner["id"], "disabled"),
        lambda: world.svc.invite(OTHER_CLUB, partner["id"], "x@x.co"),
        lambda: world.svc.set_user_status(OTHER_CLUB, partner["id"], user_id, active=False),
    ):
        with pytest.raises(PartnerError) as exc:
            call()
        assert exc.value.kind == "not_found"


def test_a_linked_club_that_did_not_create_the_partner_cannot_edit_its_data(finance_db):
    world = make_world()
    partner = new_partner(world)
    world.links.create({"id": f"{partner['id']}#{OTHER_CLUB}", "partner_id": partner["id"],
                        "account_id": OTHER_CLUB, "status": "active"})
    assert world.svc.get_for_account(OTHER_CLUB, partner["id"])["owned_by_this_club"] is False
    with pytest.raises(PartnerError) as exc:
        world.svc.update(OTHER_CLUB, partner["id"], {"name": "Otro nombre"})
    assert exc.value.kind == "forbidden"


def test_invitation_ids_of_another_partner_are_not_found(finance_db):
    world = make_world()
    lab = new_partner(world)
    shop = new_partner(world, name="La Oficina", type_="comercial")
    world.svc.invite(CLUB, lab["id"], "fisio@motionlab.co")
    inv_id = next(iter(world.invitation_rows.rows))
    with pytest.raises(PartnerError) as exc:
        world.svc.revoke(CLUB, shop["id"], inv_id)
    assert exc.value.kind == "not_found"
    world.svc.revoke(CLUB, lab["id"], inv_id)
    assert world.invitation_rows.rows[inv_id]["status"] == "revoked"


def test_portal_me_shows_the_partner_and_its_active_clubs(finance_db):
    world = make_world()
    partner = new_partner(world)
    user_id = invite_and_accept(world, partner["id"], "fisio@motionlab.co")
    me = world.svc.portal_me(user_id, CLUB)
    assert me["partner"]["name"] == "Elite Motion Lab" and me["role"] == "aliado_salud"
    assert me["clubs"] == [{"account_id": CLUB, "name": "CD Vittoria"}]


def test_portal_me_refuses_a_user_of_no_partner(finance_db):
    world = make_world()
    world.memberships.add("player1", CLUB, "user")
    with pytest.raises(PartnerError) as exc:
        world.svc.portal_me("player1", CLUB)
    assert exc.value.kind == "forbidden"

