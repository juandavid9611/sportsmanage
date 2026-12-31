import locale
import logging
from mangum import Mangum
from fastapi import Depends, FastAPI
from dotenv import load_dotenv, find_dotenv
load_dotenv(find_dotenv(".env", usecwd=True), override=True)
from api.users import router as users_router
from fastapi.middleware.cors import CORSMiddleware
from api.payments import router as payments_router
from api.events import router as events_router
from api.scheduled import router as scheduled_router
from api.workspaces import router as workspaces_router
from api.friendly_scripts import router as friendly_scripts_router
from api.products import router as products_router
from api.products import search_router as search_product_router
from api.orders import router as orders_router
from api.shop import router as shop_router
from api.memberships import router as memberships_router
from api.accounts import router as accounts_router
from api.files import router as files_router
from api.tournaments import router as tournaments_router
from api.notifications import router as notifications_router
from api.public_tournaments import router as public_tournaments_router
from api.public_clubs import router as public_clubs_router
from api.player_cards import router as player_cards_router, public_router as public_player_cards_router
from api.votations import router as votations_router
from api.insights import router as insights_router
from api.career import router as career_router
from api.budget import router as budget_router
from api.budgets_unified import router as budgets_unified_router
from api.bank_accounts import router as bank_accounts_router
from api.expenses import router as expenses_router
from api.incomes import router as incomes_router
from api.finance_summary import router as finance_summary_router
from api.invitations import router as invitations_router
from api.public_invitations import router as public_invitations_router
from api.admin_invitations import router as admin_invitations_router
from api.microcycles import router as microcycles_router
from api.season_plans import router as season_plans_router
from api.training_tasks import router as training_tasks_router
from api.training_sessions import router as training_sessions_router
from api.club_tournaments import router as club_tournaments_router
from api.finance_tournaments import router as finance_tournaments_router
from api.partners import router as partners_router
from api.partner_portal import router as partner_portal_router
from api.partner_shop import router as partner_shop_router
from api.partner_portal_shop import router as partner_portal_shop_router
from auth import RequireProduct, product_enforcement
from core.product import CLUB, TOURNAMENT
from core.error_handlers import install_error_handlers
from core.logging_config import configure_logging
from core.request_context import RequestContextMiddleware
from utils.env_utils import _use_mangum

logger = logging.getLogger(__name__)

CLUB_ONLY = [Depends(RequireProduct(CLUB, soft=True))]
TOURNAMENT_ONLY = [Depends(RequireProduct(TOURNAMENT, soft=True))]


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(title="SportsManagement API", version="7.0.0")

    origins = [
        "http://localhost",
        "http://localhost:3031",
        "http://localhost:3041",
        "http://localhost:3030",
        "https://dev-jmanage-web.vercel.app",
        "https://sportsmanage.app",
        "https://www.sportsmanage.app",
    ]
    
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"]
    )
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    
    app.include_router(payments_router)
    app.include_router(events_router, dependencies=CLUB_ONLY)
    app.include_router(users_router)
    app.include_router(workspaces_router)
    app.include_router(friendly_scripts_router)
    app.include_router(scheduled_router)
    app.include_router(products_router, dependencies=CLUB_ONLY)
    app.include_router(search_product_router, dependencies=CLUB_ONLY)
    app.include_router(orders_router, dependencies=CLUB_ONLY)
    app.include_router(shop_router, dependencies=CLUB_ONLY)
    app.include_router(memberships_router)
    app.include_router(accounts_router)
    app.include_router(files_router)
    app.include_router(tournaments_router, dependencies=TOURNAMENT_ONLY)
    app.include_router(notifications_router)
    app.include_router(public_tournaments_router)
    app.include_router(public_clubs_router)
    app.include_router(player_cards_router, dependencies=CLUB_ONLY)
    app.include_router(public_player_cards_router)
    app.include_router(votations_router, dependencies=CLUB_ONLY)
    app.include_router(insights_router, dependencies=CLUB_ONLY)
    app.include_router(career_router, dependencies=CLUB_ONLY)
    app.include_router(budget_router)
    app.include_router(budgets_unified_router)
    app.include_router(invitations_router, dependencies=TOURNAMENT_ONLY)
    app.include_router(public_invitations_router)
    app.include_router(admin_invitations_router)
    app.include_router(training_sessions_router)
    app.include_router(microcycles_router)
    app.include_router(training_tasks_router)
    app.include_router(season_plans_router)
    app.include_router(club_tournaments_router)
    app.include_router(bank_accounts_router)
    app.include_router(expenses_router)
    app.include_router(incomes_router)
    app.include_router(finance_summary_router)
    app.include_router(finance_tournaments_router)
    app.include_router(partners_router)
    app.include_router(partner_portal_router)
    app.include_router(partner_portal_shop_router)
    app.include_router(partner_shop_router)
    logger.info("product enforcement mode: %s", product_enforcement())
    # locale.setlocale(locale.LC_ALL, 'en_US.utf-8')
    return app

app = create_app()

if _use_mangum():
    handler = Mangum(app)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8085,
        reload=True,
        access_log=False,    # 🔹 Evita logs duplicados
    )