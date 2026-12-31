from repositories.membership_repo_ddb import MembershipRepo
from typing import Dict, Any, List

VALID_ROLES = {"admin", "user", "team_owner", "coach", "aliado_comercial", "aliado_salud"}


class MembershipService:
    def __init__(self, repo: MembershipRepo):
        self.repo = repo

    def get_user_memberships(self, user_id: str) -> List[Dict[str, Any]]:
        """Get active memberships for a user across all accounts"""
        return self.repo.get_active_memberships(user_id)
    
    def get_all_user_memberships(self, user_id: str) -> List[Dict[str, Any]]:
        """Every membership of a user (any account, any status)."""
        return self.repo.get_all_memberships(user_id)

    def get_user_account_memberships(self, user_id: str, account_id: str, include_workspaceless: bool = False) -> List[Dict[str, Any]]:
        """Get all memberships for a user in a specific account"""
        if include_workspaceless:
            return self.repo.get_user_account_memberships(user_id, account_id, include_workspaceless=True)
        return self.repo.get_user_account_memberships(user_id, account_id)
    
    def list_account_memberships(self, account_id: str, include_workspaceless: bool = False,
                                 include_partners: bool = False) -> List[Dict[str, Any]]:
        """List all memberships for an account (optionally including legacy rows with no workspace). Partner users
        ("aliados") are not club members and are left out unless include_partners."""
        if include_partners:
            return self.repo.list_by_account(account_id, include_workspaceless=include_workspaceless,
                                             include_partners=True)
        return self.repo.list_by_account(account_id, include_workspaceless=include_workspaceless)
    
    def list_workspace_memberships(self, workspace_id: str) -> List[Dict[str, Any]]:
        """List all memberships for a workspace"""
        return self.repo.get_workspace_memberships(workspace_id)
    
    def create_membership(self, user_id: str, account_id: str, workspace_id: str, role: str = "user", status: str = "active") -> None:
        """Create a new membership - workspace_id is now REQUIRED"""
        self.repo.create(user_id, account_id, workspace_id, role, status)
    
    def delete_membership(self, user_id: str, account_id: str, workspace_id: str) -> None:
        """Delete a specific membership - now requires workspace_id"""
        self.repo.delete(user_id, account_id, workspace_id)
    
    def enable_membership(self, user_id: str, account_id: str, workspace_id: str) -> None:
        """Enable a membership - now requires workspace_id"""
        self.repo.update_status(user_id, account_id, workspace_id, "active")
    
    def disable_membership(self, user_id: str, account_id: str, workspace_id: str) -> None:
        """Disable a membership - now requires workspace_id"""
        self.repo.update_status(user_id, account_id, workspace_id, "disabled")

    def update_role(self, user_id: str, account_id: str, workspace_id: str, role: str) -> Dict[str, Any]:
        """Change a membership's role. Non-destructive — only the role attribute changes."""
        if role not in VALID_ROLES:
            raise ValueError(f"Invalid role '{role}'. Must be one of: {sorted(VALID_ROLES)}")
        self.repo.update_role(user_id, account_id, workspace_id, role)
        return {
            "user_id": user_id,
            "account_id": account_id,
            "workspace_id": workspace_id,
            "role": role,
        }
    
    def delete_all_user_memberships(self, user_id: str) -> None:
        """Delete all memberships for a user (used when deleting user)"""
        self.repo.delete_all_for_user(user_id)
    
    def get_user_workspaces(self, user_id: str, account_id: str) -> List[str]:
        """Get all workspace IDs user has access to in an account"""
        memberships = self.repo.get_user_account_memberships(user_id, account_id)
        return [m["workspace_id"] for m in memberships if m.get("workspace_id")]
    
    def is_active_member(self, user_id: str, account_id: str, workspace_id: str) -> bool:
        """True only for an ACTIVE membership of the user in that workspace of the account (a disabled one is
        not enough: `get_user_workspaces` lists every membership regardless of status)."""
        memberships = self.repo.get_user_account_memberships(user_id, account_id)
        return any(m.get("workspace_id") == workspace_id and (m.get("status") or "active") == "active"
                   for m in memberships)

    def get_user_role_in_workspace(self, user_id: str, account_id: str, workspace_id: str) -> str | None:
        """The user's role in a workspace, None without an ACTIVE membership in it: a user disabled in one category
        and active in another keeps the account, but not the category they were disabled in."""
        memberships = self.repo.get_user_account_memberships(user_id, account_id)
        for m in memberships:
            if m.get("workspace_id") == workspace_id and (m.get("status") or "active") == "active":
                return m.get("role")
        return None
