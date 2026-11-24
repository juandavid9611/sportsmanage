from uuid import uuid4
from datetime import datetime
from typing import Any
from repositories.account_repo_ddb import AccountRepo
from api.schemas.accounts import CreateAccount, UpdateAccount
from services.membership_service import MembershipService
from core.product import DEFAULT_PRODUCT, account_product


class ProductChangeError(ValueError):
    """The product of an account is fixed at creation."""


class AccountService:
    def __init__(self, repo: AccountRepo, membership_svc: MembershipService):
        self.repo = repo
        self.membership_svc = membership_svc
    
    def get(self, account_id: str) -> dict[str, Any] | None:
        """Get account by ID"""
        return self.repo.get(account_id)
    
    def create(self, item: CreateAccount, owner_user_id: str | None = None) -> dict[str, Any]:
        """Create new account"""
        now = datetime.now().isoformat()
        
        # Generate unique default workspace ID
        default_workspace_id = f"ws_{uuid4().hex[:12]}"
        
        settings = item.settings.dict() if item.settings else {
            "default_workspace": default_workspace_id,
            "timezone": "America/Bogota",
            "language": "es",
            "currency": "COP",
            "account_type": DEFAULT_PRODUCT,
        }
        # Ensure default_workspace is set if settings were provided
        if "default_workspace" not in settings:
            settings["default_workspace"] = default_workspace_id
        product = settings.get("account_type") or DEFAULT_PRODUCT
        settings["account_type"] = product  # the web still reads this legacy field

        new_account = {
            "id": item.id,
            "name": item.name,
            "created_at": now,
            "updated_at": now,
            "product": product,
            "settings": settings,
            "subscription": item.subscription.dict() if item.subscription else {
                "plan": "free",
                "status": "active",
                "trial_end": None
            },
            "branding": item.branding.dict() if item.branding else {}
        }

        self.repo.put(new_account)
        
        # Create admin membership for account creator
        if owner_user_id:
            self.membership_svc.create_membership(
                user_id=owner_user_id,
                account_id=item.id,
                role="admin",
                status="active",
                workspace_id=new_account["settings"]["default_workspace"]
            )
        
        return new_account
    
    def update(self, account_id: str, item: UpdateAccount) -> dict[str, Any] | None:
        """Update account. `settings`, `subscription` and `branding` are merged into the stored maps (a partial
        update must not drop the other fields), and the product can never change."""
        existing = self.repo.get(account_id)
        if not existing:
            return None

        updates = item.dict(exclude_unset=True, exclude_none=True)
        if not updates:
            return existing

        requested = (updates.get("settings") or {}).get("account_type")
        if requested is not None and requested != account_product(existing):
            raise ProductChangeError("The product of an account cannot be changed.")

        for key in ("settings", "subscription", "branding"):
            if key in updates:
                updates[key] = {**(existing.get(key) or {}), **updates[key]}

        updates["updated_at"] = datetime.now().isoformat()
        self.repo.update(account_id, updates)
        
        return self.repo.get(account_id)
    
    def get_user_accounts(self, user_id: str) -> list[dict[str, Any]]:
        """Get all accounts a user belongs to via memberships"""
        memberships = self.membership_svc.get_user_memberships(user_id)
        
        accounts = []
        for membership in memberships:
            account_id = membership.get("account_id")
            if account_id:
                account = self.repo.get(account_id)
                if account:
                    # Add membership info to account
                    account["membership"] = {
                        "role": membership.get("role"),
                        "status": membership.get("status"),
                        "workspace_id": membership.get("workspace_id")
                    }
                    accounts.append(account)
        
        return accounts
