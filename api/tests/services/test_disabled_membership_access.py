"""A membership disabled in one category gives no access to it, even when the user is active in another one."""
import asyncio

import pytest
from fastapi import HTTPException

from services.membership_service import MembershipService
from services.workspace_service import WorkspaceService

ROWS = [
    {"account_id": "acc1", "workspace_id": "active", "role": "coach", "status": "active"},
    {"account_id": "acc1", "workspace_id": "disabled", "role": "admin", "status": "disabled"},
    {"account_id": "acc1", "workspace_id": "old_row", "role": "user"},  # stored before `status` existed
]


class Memberships:
    def __init__(self, rows):
        self.rows = rows

    def get_user_account_memberships(self, user_id, account_id):
        return self.rows


class Workspaces:
    def list_all(self, account_id):
        return [{"id": i, "name": i} for i in ("active", "disabled", "old_row", "foreign")]


@pytest.fixture
def svc():
    return MembershipService(Memberships(ROWS))


def test_role_only_with_an_active_membership(svc):
    roles = {ws: svc.get_user_role_in_workspace("u", "acc1", ws) for ws in ("active", "disabled", "old_row", "foreign")}
    assert roles == {"active": "coach", "disabled": None, "old_row": "user", "foreign": None}


def test_the_workspace_guard_answers_403_for_the_disabled_category(svc):
    import auth

    def role(workspace_id):
        return asyncio.run(auth.get_workspace_role(workspace_id, {"sub": "u"}, "acc1", svc))

    assert role("active") == "coach"
    with pytest.raises(HTTPException) as denied:
        role("disabled")
    assert denied.value.status_code == 403


def test_the_category_picker_leaves_the_disabled_one_out(svc):
    listed = WorkspaceService(Workspaces(), svc).get_related({"sub": "u"}, "acc1")
    assert [(w["id"], w["role"]) for w in listed] == [("active", "coach"), ("old_row", "user")]


def test_enabling_it_again_gives_the_access_back():
    svc = MembershipService(Memberships([{**ROWS[1], "status": "active"}]))
    assert svc.get_user_role_in_workspace("u", "acc1", "disabled") == "admin"
