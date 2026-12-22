"""Permission invariant of the partner roles ("aliados"), over EVERY route of the API.

A partner user is a Cognito user with a membership in the club whose role is `aliado_comercial` or `aliado_salud`.
Those roles are outside the admin > coach > user hierarchy, so a route lets them through only if each of its guards
names them. This test walks the dependency tree of every route, evaluates each guard for those roles, and requires
the reachable set to be exactly the allowlist below. A new route that a partner could reach (a guard that forgot a
role check, or no guard at all) fails here.
"""

import pytest
from fastapi.routing import APIRoute

import app as app_module
import auth
from core.capabilities import capabilities_for
from core.partners import PARTNER_ROLES
from core.product import CLUB

SELF_ONLY = "self-only"

# What a partner role may reach, and why.
ALLOWED = {
    ("GET", "/accounts/my-accounts"): True,  # the web loads the user's clubs at login
    ("GET", "/users/{user_id}"): SELF_ONLY,  # its own user row at login, nobody else's
    ("GET", "/memberships/my-memberships"): True,  # its own memberships (no role gate, self-scoped)
    ("GET", "/notifications"): True,  # its own notifications (self-scoped)
    ("POST", "/notifications/read"): True,
    ("POST", "/notifications/{notification_id}/read"): True,
    ("GET", "/partner-portal/me"): True,  # the portal
}


def _calls(dependant, out):
    out.append(dependant.call)
    for d in dependant.dependencies:
        _calls(d, out)
    return out


def _gate_result(gate, role):
    """True (passes), False (refused) or SELF_ONLY, as the guard would answer for a caller whose account and
    workspace role is `role`."""
    if isinstance(gate, auth.RolesOrSelf) and role in gate.self_roles:
        return SELF_ONLY
    if isinstance(gate, (auth.PermissionChecker, auth.WorkspacePermissionChecker)):
        return auth._meets_required_tier(role, gate.required_permissions)
    if isinstance(gate, auth.RequireAnyAccountAdmin):
        return role == "admin"
    if isinstance(gate, auth.RequireCapability):
        membership = {"role": role, "status": "active", "workspace_id": "ws1", "account_id": "acc1"}
        return gate.capability in capabilities_for(CLUB, [membership], "acc1")
    raise AssertionError(f"unknown guard {gate!r}")


GATES = (auth.PermissionChecker, auth.WorkspacePermissionChecker, auth.RequireAnyAccountAdmin, auth.RequireCapability)


def reachable(role):
    """{(method, path): True | SELF_ONLY} of the authenticated routes a caller with `role` passes."""
    out = {}
    for route in app_module.app.routes:
        if not isinstance(route, APIRoute):
            continue
        calls = _calls(route.dependant, [])
        if not any(c is auth.auth or c in (auth.get_current_user, auth.get_user_accounts) for c in calls):
            continue  # public route
        results = [_gate_result(c, role) for c in calls if isinstance(c, GATES)]
        if any(r is False for r in results):
            continue
        verdict = SELF_ONLY if SELF_ONLY in results else True
        for method in route.methods:
            out[(method, route.path)] = verdict
    return out


@pytest.mark.parametrize("role", sorted(PARTNER_ROLES))
def test_partner_roles_reach_only_the_allowlist(role):
    got = reachable(role)
    assert got == ALLOWED, (
        f"{role} reaches routes outside the allowlist: {sorted(set(got) - set(ALLOWED))}; "
        f"missing: {sorted(set(ALLOWED) - set(got))}"
    )


@pytest.mark.parametrize("role", ["admin", "coach", "user", "team_owner"])
def test_club_roles_never_reach_the_partner_portal(role):
    assert not [k for k in reachable(role) if k[1].startswith("/partner-portal")]


@pytest.mark.parametrize("role", ["coach", "user", "team_owner", *sorted(PARTNER_ROLES)])
def test_only_admins_manage_partners(role):
    assert not [k for k in reachable(role) if k[1].startswith("/partners")]


def test_admins_manage_partners():
    assert ("POST", "/partners") in reachable("admin")
