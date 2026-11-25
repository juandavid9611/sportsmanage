import logging
import os
import boto3
from fastapi import HTTPException
from repositories.cognito_idp_actions import CognitoIdentityProviderWrapper
from repositories.workspace_repo_ddb import WorkspaceRepo
from services.tour_service import TourService
from services.user_service import UserService
from repositories.s3_adapter import S3Adapter
from repositories.tour_repo_ddb import TourRepo
from repositories.user_repo_ddb import UserRepo
from services.calendar_service import CalendarService
from repositories.calendar_repo_ddb import CalendarRepo
from services.notification_orchestator import Notifications
from services.payment_request_service import PaymentRequestService
from repositories.payment_requests_repo_ddb import PaymentRequestsRepo
from repositories.payment_submission_repo_ddb import PaymentSubmissionRepo
from repositories.notifications.onesignal_impl import OneSignalNotificationSender
from repositories.notifications.courier_email_impl import CourierNotificationSender
from repositories.notification_repo_ddb import NotificationRepo
from repositories.notifications.ddb_impl import DdbInAppSender
from services.workspace_service import WorkspaceService
from services.product_service import ProductService
from repositories.product_repo_ddb import ProductRepo
from services.order_service import OrderService
from repositories.order_repo_ddb import OrderRepo
from services.membership_service import MembershipService
from repositories.membership_repo_ddb import MembershipRepo
from repositories.account_repo_ddb import AccountRepo
from services.account_service import AccountService
from services.file_service import FileService
from repositories.file_repo_ddb import FileRepo
from repositories.tournament_repo_ddb import TournamentRepo
from repositories.tournament_team_repo_ddb import TournamentTeamRepo
from repositories.tournament_player_repo_ddb import TournamentPlayerRepo
from repositories.tournament_match_repo_ddb import TournamentMatchRepo
from repositories.tournament_match_event_repo_ddb import TournamentMatchEventRepo
from services.tournament_service import TournamentService
from services.tournament_team_service import TournamentTeamService
from services.tournament_player_service import TournamentPlayerService
from services.tournament_match_service import TournamentMatchService
from services.tournament_match_event_service import TournamentMatchEventService
from services.tournament_match_notification_service import TournamentMatchNotificationService
from services.standings_service import StandingsService
from services.tournament_stats_service import TournamentStatsService
from repositories.votation_repo_ddb import VotationRepo
from repositories.budget_item_repo_ddb import BudgetItemRepo
from repositories.budget_quantity_repo_ddb import BudgetQuantityRepo
from services.budget_read_service import BudgetReadService
from services.budget_service import BudgetService
from services.votation_service import VotationService
from services.invitation_kinds import AdminKind, TeamOwnerKind
from services.invitation_service import InvitationService
from services.tournament_invitations import TeamInvitations
from repositories.tournament_invitation_repo_ddb import TournamentInvitationRepo
from repositories.training_session_repo_ddb import TrainingSessionRepo
from services.training_session_service import TrainingSessionService
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_match_repo_ddb import ClubMatchRepo
from services.club_tournament_service import ClubTournamentService
from services.public_club_service import PublicClubService
from repositories.bank_account_repo_ddb import BankAccountRepo
from repositories.bank_adjustment_repo_ddb import BankAdjustmentRepo
from repositories.expense_repo_ddb import ExpenseRepo
from repositories.finance_tournament_repo_ddb import FinanceTournamentRepo
from services.finance_tournament_service import FinanceTournamentService
from repositories.expense_payment_repo_ddb import ExpensePaymentRepo
from repositories.s3_keys import KeyBuilder
from services.bank_account_service import BankAccountService
from services.expense_service import ExpenseService
from utils.env_utils import _env


def get_notification_repo() -> NotificationRepo:
    return NotificationRepo()

def get_notification_orchestator() -> Notifications:
    email_sender = CourierNotificationSender()
    # Tournaments live in their own Courier workspace — no fallback to the main token,
    # because routing tournament templates through the wrong workspace silently breaks email.
    tournaments_token = os.environ.get("COURIER_TOURNAMENTS_AUTH_TOKEN")
    tournaments_email_sender = (
        CourierNotificationSender(auth_token=tournaments_token) if tournaments_token else None
    )
    repo = get_notification_repo()
    in_app_sender = DdbInAppSender(repo=repo, onesignal=OneSignalNotificationSender())
    return Notifications(
        email_sender=email_sender,
        in_app_sender=in_app_sender,
        tournaments_email_sender=tournaments_email_sender,
    )

def get_cognito_wrapper() -> CognitoIdentityProviderWrapper:
    return CognitoIdentityProviderWrapper(
        boto3.client("cognito-idp"), os.environ.get("USER_POOL_ID"), os.environ.get("USER_POOL_API_CLIENT_ID")
    )

class _Lazy:
    """Builds the wrapped collaborator on first use, so a lambda that never reaches the money flows
    (e.g. the overdue scheduler) does not need their tables/env vars nor their modules at import time."""

    def __init__(self, factory):
        self._factory = factory
        self._obj = None

    def __getattr__(self, name):
        if self._obj is None:
            self._obj = self._factory()
        return getattr(self._obj, name)


def _bank_account_repo():
    from repositories.bank_account_repo_ddb import BankAccountRepo
    return BankAccountRepo()


def _bank_adjustment_repo():
    from repositories.bank_adjustment_repo_ddb import BankAdjustmentRepo
    return BankAdjustmentRepo()


def get_payment_request_service() -> PaymentRequestService:
    return PaymentRequestService(
        PaymentRequestsRepo(subject_reads=get_charge_subject_reads()),
        S3Adapter(),
        get_notification_orchestator(),
        order_repo=_Lazy(OrderRepo),
        submissions=PaymentSubmissionRepo(),
        adjustments=_Lazy(_bank_adjustment_repo),
        bank_accounts=_Lazy(_bank_account_repo),
        membership=_Lazy(get_membership_service),
        accounts=_Lazy(get_account_service),
        tournaments=_Lazy(FinanceTournamentRepo),  # lazy: the overdue scheduler has no finance tournament table
    )

def get_invitation_service() -> InvitationService | None:
    if not os.environ.get("TOURNAMENT_INVITATION_TABLE_NAME"):
        return None
    notifications = get_notification_orchestator()
    account_repo = AccountRepo()
    kinds = {
        "admin": AdminKind(account_repo, notifications),
        "team_owner": TeamOwnerKind(TournamentRepo(), TournamentTeamRepo(), notifications),
    }
    return InvitationService(
        invitation_repo=TournamentInvitationRepo(),
        account_repo=account_repo,
        membership_svc=get_membership_service(),
        cognito_wrapper=get_cognito_wrapper(),
        user_repo=UserRepo(),
        kinds=kinds,
    )


def get_team_invitations() -> TeamInvitations | None:
    platform = get_invitation_service()
    if platform is None:
        return None
    return TeamInvitations(platform, TournamentInvitationRepo(), TournamentRepo(), TournamentTeamRepo())

def get_calendar_service() -> CalendarService:
    repo = CalendarRepo()
    s3 = S3Adapter()
    tour_svc = get_tour_service()
    user_svc = get_user_service()
    return CalendarService(
        repo,
        s3,
        get_notification_orchestator(),
        tour_svc=tour_svc,
        user_svc=user_svc,
        club_match_repo=ClubMatchRepo() if os.environ.get("CLUB_MATCH_TABLE_NAME") else None,
        account_svc=get_account_service(),
        event_sync=get_event_sync(),
    )


def get_lineup_sync():
    """The lineup mirror (ClubMatch.lineup -> Participation), or None unless LINEUP_MIRROR=on and both the
    Participation and Event tables are configured."""
    from services.lineup_sync import lineup_mirror_on
    if not (lineup_mirror_on() and os.environ.get("PARTICIPATION_TABLE_NAME") and os.environ.get("EVENT_TABLE_NAME")):
        return None
    try:
        from repositories.event_repo_ddb import EventSources
        from repositories.participation_repo_ddb import ParticipationRepo
        from services.lineup_sync import LineupSync
        return LineupSync(ParticipationRepo(), EventSources(), ClubRosterRepo())
    except Exception:  # noqa: BLE001 - the mirror must never break a request
        logging.getLogger(__name__).warning("lineup mirror disabled: could not be built", exc_info=True)
        return None


def get_event_sync():
    """The Event mirror, or None when the table is not configured (the API then behaves as before)."""
    if not os.environ.get("EVENT_TABLE_NAME"):
        return None
    try:
        from repositories.event_repo_ddb import EventRepo, EventSources
        from services.event_sync import EventSync
        return EventSync(EventRepo(), EventSources(), lineup_sync=get_lineup_sync())
    except Exception:  # noqa: BLE001 - the mirror must never break a request
        logging.getLogger(__name__).warning("event mirror disabled: could not be built", exc_info=True)
        try:
            import traceback
            from utils.slack_alerts import alert_with_stack
            alert_with_stack(title="Event mirror disabled", detail_fields={"reason": "could not be built"},
                             stack=traceback.format_exc(), level="error", suppress_sec=900,
                             dedupe_key="Event mirror disabled")
        except Exception:  # noqa: BLE001
            pass
        return None


def get_participation_sync():
    """The Participation mirror, or None when the table is not configured (the API then behaves as before)."""
    if not os.environ.get("PARTICIPATION_TABLE_NAME"):
        return None
    try:
        from repositories.participation_repo_ddb import ParticipationRepo
        from services.participation_sync import ParticipationSync
        return ParticipationSync(ParticipationRepo())
    except Exception:  # noqa: BLE001 - the mirror must never break a request
        logging.getLogger(__name__).warning("participation mirror disabled: could not be built", exc_info=True)
        return None


_participation_reads = None


def get_participation_reads():
    """Process-wide reads of attendance/stats through Participation (shadow by default), or None when the table is
    not configured. One shared instance so the throttle and mismatch state survive across requests."""
    global _participation_reads
    if not os.environ.get("PARTICIPATION_TABLE_NAME"):
        return None
    if _participation_reads is None:
        try:
            from repositories.participation_repo_ddb import ParticipationRepo
            from services.participation_reads import ParticipationReads
            _participation_reads = ParticipationReads(ParticipationRepo())
        except Exception:  # noqa: BLE001 - the reads must never break a request
            logging.getLogger(__name__).warning("participation reads disabled: could not be built", exc_info=True)
            return None
    return _participation_reads


_charge_subject_reads = None


def get_charge_subject_reads():
    """One shared ChargeSubjectReads so the throttle and mismatch state survive across requests."""
    global _charge_subject_reads
    if _charge_subject_reads is None:
        from services.charge_subject_reads import ChargeSubjectReads
        _charge_subject_reads = ChargeSubjectReads()
    return _charge_subject_reads


def _reset_participation_reads_for_tests() -> None:
    global _participation_reads
    _participation_reads = None


_event_reads = None


def get_event_reads():
    """Process-wide event-list reads (shadow by default), or None when the Event table is not configured. One shared
    instance so the throttle and mismatch state survive across requests."""
    global _event_reads
    if not os.environ.get("EVENT_TABLE_NAME"):
        return None
    if _event_reads is None:
        try:
            from services.event_reads import EventReads
            _event_reads = EventReads()
        except Exception:  # noqa: BLE001 - the reads must never break a request
            logging.getLogger(__name__).warning("event reads disabled: could not be built", exc_info=True)
            return None
    return _event_reads


def _reset_event_reads_for_tests() -> None:
    global _event_reads
    _event_reads = None


def _event_repo_or_none():
    if not os.environ.get("EVENT_TABLE_NAME"):
        return None
    try:
        from repositories.event_repo_ddb import EventRepo
        return EventRepo()
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning("event repo unavailable", exc_info=True)
        return None


def get_event_list_service():
    """GET /events. None (the route answers 503 and the web falls back to /calendar) when the Event table is not
    configured or EVENTS_API=off."""
    if os.environ.get("EVENTS_API", "").strip().lower() == "off":
        return None
    repo = _event_repo_or_none()
    if repo is None:
        return None
    from services.event_list_service import EventListService
    return EventListService(repo)


def get_calendar_events_shadow():
    """The GET /calendar vs Event shadow. None when the Event table is not configured (GET /calendar is then
    exactly as before)."""
    reads = get_event_reads()
    repo = _event_repo_or_none() if reads is not None else None
    if repo is None:
        return None
    from services.calendar_events_shadow import CalendarEventsShadow
    return CalendarEventsShadow(reads, repo)


def get_insights_service():
    """Pillar insights over Participation, or None when the table is not configured or cannot be built."""
    if not os.environ.get("PARTICIPATION_TABLE_NAME"):
        return None
    try:
        from repositories.participation_repo_ddb import ParticipationRepo
        from services.insights_service import InsightsService
        return InsightsService(get_tour_service(), ParticipationRepo(), get_user_service(), get_membership_service(),
                               event_reads=get_event_reads(), event_repo=_event_repo_or_none())
    except Exception:  # noqa: BLE001 - insights must never break a request
        logging.getLogger(__name__).warning("insights disabled: could not be built", exc_info=True)
        return None


def get_tour_service() -> TourService:
    repo = TourRepo()
    s3 = S3Adapter()
    return TourService(repo, s3, get_notification_orchestator(), participation_sync=get_participation_sync(),
                       event_sync=get_event_sync())

def get_user_service() -> UserService:
    repo = UserRepo()
    s3 = S3Adapter()
    cog_wrapper = get_cognito_wrapper()
    membership_svc = get_membership_service()
    # Pass getter function to avoid circular dependency for account_service
    return UserService(
        repo, 
        s3, 
        get_notification_orchestator(), 
        cog_wrapper, 
        event_repo=get_club_event_repo(),
        membership_svc=membership_svc, 
        get_account_svc=get_account_service,
        participation_reads=get_participation_reads(),
    )

def get_workspace_service() -> WorkspaceService:
    repo = WorkspaceRepo()
    membership_svc = get_membership_service()
    return WorkspaceService(
        repo,
        membership_svc=membership_svc,
        account_svc=get_account_service(),
        calendar_repo=CalendarRepo(),
        tour_repo=TourRepo(),
    )


def get_product_service() -> ProductService:
    repo = ProductRepo()
    s3 = S3Adapter()
    return ProductService(repo, s3)

def get_order_service() -> OrderService:
    return OrderService(
        OrderRepo(),
        get_payment_request_service(),
        get_notification_orchestator(),
        product_repo=ProductRepo(),
        membership_svc=get_membership_service(),
        s3=S3Adapter(),
    )

def get_bulk_user_status_service():
    from services.bulk_user_status_service import BulkUserStatusService
    return BulkUserStatusService(get_user_service(), get_membership_service())


def get_bulk_membership_service():
    from services.bulk_membership_service import BulkMembershipService
    return BulkMembershipService(MembershipRepo(), get_workspace_service())


def get_membership_service() -> MembershipService:
    repo = MembershipRepo()
    return MembershipService(repo)

def get_account_service():
    repo = AccountRepo()
    membership_svc = get_membership_service()
    return AccountService(repo, membership_svc)

def get_file_service() -> FileService:
    repo = FileRepo()
    s3 = S3Adapter()
    return FileService(repo, s3)

# ── Tournament domain ───────────────────────────────────────────────
def get_tournament_service() -> TournamentService:
    repo = TournamentRepo()
    match_repo = TournamentMatchRepo()
    team_repo = TournamentTeamRepo()
    standings_svc = StandingsService(match_repo, team_repo=team_repo)
    from repositories.s3_adapter import S3Adapter
    return TournamentService(repo, standings_service=standings_svc, team_repo=team_repo, match_repo=match_repo, s3=S3Adapter())

def get_tournament_team_service() -> TournamentTeamService:
    repo = TournamentTeamRepo()
    tournament_repo = TournamentRepo()
    from repositories.s3_adapter import S3Adapter
    return TournamentTeamService(
        repo,
        tournament_repo=tournament_repo,
        s3=S3Adapter(),
        notifications=get_notification_orchestator(),
        invitation_svc=get_team_invitations(),
    )

def get_tournament_player_service() -> TournamentPlayerService:
    repo = TournamentPlayerRepo()
    match_repo = TournamentMatchRepo()
    event_repo = TournamentMatchEventRepo()
    from repositories.s3_adapter import S3Adapter
    return TournamentPlayerService(repo, match_repo, event_repo, s3=S3Adapter(), team_repo=TournamentTeamRepo())

def get_tournament_match_notification_service() -> TournamentMatchNotificationService:
    return TournamentMatchNotificationService(
        team_repo=TournamentTeamRepo(),
        invitation_repo=TournamentInvitationRepo(),
        notifications=get_notification_orchestator(),
    )

def get_match_service() -> TournamentMatchService:
    repo = TournamentMatchRepo()
    event_repo = TournamentMatchEventRepo()
    team_repo = TournamentTeamRepo()
    tournament_repo = TournamentRepo()
    return TournamentMatchService(
        repo,
        event_repo,
        team_repo=team_repo,
        tournament_repo=tournament_repo,
        match_notifications=get_tournament_match_notification_service(),
    )

def get_match_event_service() -> TournamentMatchEventService:
    repo = TournamentMatchEventRepo()
    match_repo = TournamentMatchRepo()
    team_repo = TournamentTeamRepo()
    player_repo = TournamentPlayerRepo()
    tournament_repo = TournamentRepo()
    return TournamentMatchEventService(
        repo,
        match_repo=match_repo,
        team_repo=team_repo,
        player_repo=player_repo,
        tournament_repo=tournament_repo,
        match_notifications=get_tournament_match_notification_service(),
    )

def get_standings_service() -> StandingsService:
    match_repo = TournamentMatchRepo()
    team_repo = TournamentTeamRepo()
    return StandingsService(match_repo, team_repo=team_repo)

def get_budget_service() -> BudgetService:
    return BudgetService(BudgetItemRepo(), BudgetQuantityRepo(), WorkspaceRepo())


def get_budget_read_service() -> BudgetReadService:
    return BudgetReadService(BudgetItemRepo(), BudgetQuantityRepo(), _Lazy(FinanceTournamentRepo))


def get_votation_service() -> VotationService:
    repo = VotationRepo()
    tour_repo = TourRepo()
    return VotationService(repo, tour_repo, get_user_service(), get_notification_orchestator(),
                           participation_reads=get_participation_reads())


def get_tournament_stats_service() -> TournamentStatsService:
    match_repo = TournamentMatchRepo()
    event_repo = TournamentMatchEventRepo()
    team_repo = TournamentTeamRepo()
    player_repo = TournamentPlayerRepo()
    return TournamentStatsService(match_repo, event_repo, team_repo, player_repo)


def get_training_session_service() -> TrainingSessionService:
    return TrainingSessionService(TrainingSessionRepo())


def get_club_tournament_service() -> ClubTournamentService:
    return ClubTournamentService(
        ClubTournamentRepo(),
        ClubRosterRepo(),
        ClubMatchRepo(),
        calendar_repo=CalendarRepo(),
        event_sync=get_event_sync(),
        lineup_sync=get_lineup_sync(),
    )


def get_club_event_repo():
    """The canonical club Event repo (ClubEvent table). Part 3 renames it get_event_repo."""
    from repositories.club_event_repo_ddb import ClubEventRepo
    return ClubEventRepo()


def get_event_writes():
    from services.event_writes import EventWrites
    return EventWrites()


def get_club_event_service():
    """The canonical club Event service (ClubEvent table), or None when CLUB_EVENT_TABLE_NAME is not configured
    (the /events item routes then answer 503). Part 3 of remove-tour-term renames it get_event_service."""
    if not os.environ.get("CLUB_EVENT_TABLE_NAME"):
        return None
    from repositories.club_event_repo_ddb import ClubEventRepo
    from services.club_event_service import ClubEventService
    participation_sync = lineup_sync = None
    if os.environ.get("PARTICIPATION_TABLE_NAME"):
        from repositories.participation_repo_ddb import ParticipationRepo
        from services.event_lineup_sync import EventLineupSync
        from services.participation_sync import ParticipationSync
        participation_sync = ParticipationSync(ParticipationRepo())
        lineup_sync = EventLineupSync(ParticipationRepo(), ClubRosterRepo())
    return ClubEventService(
        ClubEventRepo(), writes=get_event_writes(), s3=S3Adapter(), notifier=get_notification_orchestator(),
        user_svc=get_user_service(), competitions=ClubTournamentRepo(), roster=ClubRosterRepo(),
        participation_sync=participation_sync, lineup_sync=lineup_sync)


def get_competition_service():
    """Account-wide competition reads (stored in ClubTournament), for finance and other modules."""
    from services.competition_service import CompetitionService
    return CompetitionService(ClubTournamentRepo())


_public_club_service: PublicClubService | None = None


def get_public_club_service() -> PublicClubService:
    """Process-wide singleton so its short in-memory cache survives across warm Lambda invocations."""
    global _public_club_service
    if _public_club_service is None:
        _public_club_service = PublicClubService(
            account_repo=AccountRepo(),
            membership_repo=MembershipRepo(),
            workspace_repo=WorkspaceRepo(),
            tour_repo=TourRepo(),
            tournament_repo=TournamentRepo(),
            tournament_service=get_tournament_service(),
            s3=S3Adapter(),
            participation_reads=get_participation_reads(),
        )
    return _public_club_service


# ── Finance: bank accounts + expenses ────────────────────────────────────────

def get_bank_account_service() -> BankAccountService:
    return BankAccountService(BankAccountRepo(), BankAdjustmentRepo(), ExpensePaymentRepo(), get_account_service(),
                              WorkspaceRepo())


def get_expense_service() -> ExpenseService:
    return ExpenseService(
        expenses=ExpenseRepo(),
        payments=ExpensePaymentRepo(),
        bank_accounts=BankAccountRepo(),
        budget_items=BudgetItemRepo(),
        membership=get_membership_service(),
        account_svc=get_account_service(),
        s3=S3Adapter(),
        keys=KeyBuilder(env=_env()),
        workspaces=WorkspaceRepo(),
        tournaments=_Lazy(FinanceTournamentRepo),
    )


def get_finance_tournament_service() -> FinanceTournamentService:
    """Tournaments budgeted in Finanzas (ClubFinanceAdminChecker on its routes)."""
    if not os.getenv("FINANCE_TOURNAMENT_TABLE_NAME"):
        # The table arrives with the infra deploy; until then (or in a local .env without it) only these routes
        # answer 503 with a clear message instead of a 500.
        raise HTTPException(status_code=503, detail="Finance tournaments are not available yet: "
                                                    "FINANCE_TOURNAMENT_TABLE_NAME is not configured.")
    return FinanceTournamentService(
        FinanceTournamentRepo(),
        get_account_service(),
        WorkspaceRepo(),
        payment_requests=get_payment_request_service(),
        expenses=ExpenseRepo(),
        users=UserRepo(),
        membership=get_membership_service(),
    )
