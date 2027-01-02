"""Every route prefix of the API must be classified. A new prefix with no classification fails here."""
from fastapi.routing import APIRoute

import app as app_module
from auth import RequireProduct
from core.product import CLUB, TOURNAMENT

# Routers that get a router-level soft guard in app.py.
CLUB_GUARDED = {"/events", "/votations", "/insights", "/career", "/orders", "/products", "/products_search", "/shop",
                "/player-cards"}
TOURNAMENT_GUARDED = {"/tournaments"}
# Club prefixes that already carry hard per-route guards (ClubAccountChecker / ClubFinanceAdminChecker).
CLUB_HARD_GUARDED = {
    "/bank-accounts", "/budget-items", "/budget-quantities", "/budgets", "/expenses", "/finance-tournaments", "/incomes",
    "/finance",
    "/training-sessions", "/training-tasks", "/microcycles", "/season-plans", "/club-tournaments",
    "/partners", "/partner-portal", "/partner-shop",
}
# Shared by both products or mixed (guarded per route), and unauthenticated routes.
PLATFORM = {
    "/accounts", "/admin-invitations", "/files", "/memberships", "/notifications", "/users",
    "/payment_requests", "/workspaces",
    "/assists_stats", "/top_goals_and_assists", "/wins_draws_loses", "/workspace_assists_stats",
    "/health_check", "/raise_error", "/send_christmas_greetings", "/process_overdue_request_payments",
}
PUBLIC = {"/public"}


def _routes():
    return [r for r in app_module.app.routes if isinstance(r, APIRoute)]


def _segment(route):
    return "/" + route.path.strip("/").split("/")[0]


def _soft_guards(route):
    return {d.dependency.product for d in route.dependencies if isinstance(d.dependency, RequireProduct) and d.dependency.soft}


def test_every_route_prefix_is_classified():
    known = CLUB_GUARDED | TOURNAMENT_GUARDED | CLUB_HARD_GUARDED | PLATFORM | PUBLIC
    unclassified = sorted({_segment(r) for r in _routes()} - known)
    assert not unclassified, f"Classify these prefixes in tests/test_product_routes.py and app.py: {unclassified}"


def test_club_routers_carry_the_club_guard():
    bad = [r.path for r in _routes() if _segment(r) in CLUB_GUARDED and _soft_guards(r) != {CLUB}]
    assert not bad, bad


def test_tournament_router_carries_the_tournament_guard():
    bad = [r.path for r in _routes() if _segment(r) in TOURNAMENT_GUARDED and _soft_guards(r) != {TOURNAMENT}]
    assert not bad, bad


def test_platform_and_public_routes_have_no_soft_product_guard():
    bad = [r.path for r in _routes() if _segment(r) in (PLATFORM | PUBLIC) and _soft_guards(r)]
    assert not bad, bad
