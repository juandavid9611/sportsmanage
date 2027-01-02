import os

from aws_cdk import (
    # Duration,
    Duration,
    RemovalPolicy,
    Stack,
    aws_dynamodb as dynamodb,
    aws_lambda as lambda_,
    CfnOutput,
    aws_cognito as cognito,
    aws_s3 as s3,
    aws_events as events,
    aws_events_targets as targets,
)
from constructs import Construct

class SportsManageInfraStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, env_name: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        payment_request_table = dynamodb.Table(self, "PaymentRequest",
            partition_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery=True,
        )

        payment_request_table.add_global_secondary_index(
            index_name="user_index",
            partition_key=dynamodb.Attribute(
                name="user_id",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="created_time",
                type=dynamodb.AttributeType.NUMBER
            ),
        )

        payment_request_table.add_global_secondary_index(
            index_name="status_index",
            partition_key=dynamodb.Attribute(
                name="payment_status",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="created_time",
                type=dynamodb.AttributeType.NUMBER
            ),
        )

        payment_request_table.add_global_secondary_index(
            index_name="account_id_index",
            partition_key=dynamodb.Attribute(
                name="account_id",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
        )

        # Sparse: the generic subject of a charge, "{subject_type}#{subject_id}" (finance_tournament, tournament,
        # order; manual charges carry no key). It superseded the old `tournament_id_index` (removed in R5).
        payment_request_table.add_global_secondary_index(
            index_name="subject_index",
            partition_key=dynamodb.Attribute(
                name="subject_key",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        user_table = dynamodb.Table(self, "User",
            partition_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery=True,
        )

        workspace_table = dynamodb.Table(self, "Workspace",
            partition_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
        )

        workspace_table.add_global_secondary_index(
            index_name="account_id_index",
            partition_key=dynamodb.Attribute(
                name="account_id",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
        )

        memberships_table = dynamodb.Table(
            self, "Memberships",
            partition_key=dynamodb.Attribute(name="PK", type=dynamodb.AttributeType.STRING),   # USER#{sub}
            sort_key=dynamodb.Attribute(name="SK", type=dynamodb.AttributeType.STRING),        # ACCOUNT#{account_id}
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,   # keep prod data if stack deleted
            point_in_time_recovery=True,
            time_to_live_attribute="ttl",          # optional, safe to keep
        )

        # GSI to list users by account in admin screens (optional but handy)
        memberships_table.add_global_secondary_index(
            index_name="byAccount",
            partition_key=dynamodb.Attribute(name="ACCOUNT_ID", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="USER_ID", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # GSI to list users by workspace
        memberships_table.add_global_secondary_index(
            index_name="byWorkspace",
            partition_key=dynamodb.Attribute(name="WORKSPACE_ID", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="USER_ID", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        product_table = dynamodb.Table(
            self,
            "Product",
            partition_key=dynamodb.Attribute(
                name="pk",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="sk",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,     # no perder productos si borras el stack
            point_in_time_recovery=True,
        )

        order_table = dynamodb.Table(
            self,
            "Order",
            partition_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )

        order_table.add_global_secondary_index(
            index_name="account_id_index",
            partition_key=dynamodb.Attribute(
                name="account_id",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
        )

        account_table = dynamodb.Table(
            self, "Account",
            partition_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )

        file_table = dynamodb.Table(
            self, "File",
            partition_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )

        file_table.add_global_secondary_index(
            index_name="account_id_index",
            partition_key=dynamodb.Attribute(
                name="account_id",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="created_at",
                type=dynamodb.AttributeType.STRING
            ),
        )

        notification_table = dynamodb.Table(self, "Notification",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
        )
        notification_table.add_global_secondary_index(
            index_name="user_email_index",
            partition_key=dynamodb.Attribute(name="user_email", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sent_at", type=dynamodb.AttributeType.NUMBER),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # ── Votations Feature ───────────────────────────────────────────

        votation_table = dynamodb.Table(
            self, "Votation",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )
        votation_table.add_global_secondary_index(
            index_name="account_id_index",
            partition_key=dynamodb.Attribute(name="account_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # ── Club Training & Engagement Features ─────────────────────────

        def club_table(construct_id, extra_gsis=()):
            table = dynamodb.Table(
                self, construct_id,
                partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
                billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
                removal_policy=RemovalPolicy.RETAIN,
                point_in_time_recovery=True,
            )
            table.add_global_secondary_index(
                index_name="account_id_index",
                partition_key=dynamodb.Attribute(name="account_id", type=dynamodb.AttributeType.STRING),
                sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
                projection_type=dynamodb.ProjectionType.ALL,
            )
            for index_name, pk_name, sk_name in extra_gsis:
                table.add_global_secondary_index(
                    index_name=index_name,
                    partition_key=dynamodb.Attribute(name=pk_name, type=dynamodb.AttributeType.STRING),
                    sort_key=dynamodb.Attribute(name=sk_name, type=dynamodb.AttributeType.STRING),
                    projection_type=dynamodb.ProjectionType.ALL,
                )
            return table

        training_session_table = club_table("TrainingSession")
        # Tactical-board diagrams (gzipped JSON), one row per exercise: id "{session_id}#{exercise_id}".
        training_diagram_table = club_table("TrainingDiagram")
        # Task library, and the favourite tasks of each person (rows without `account_id`).
        training_task_table = club_table("TrainingTask")
        # History and comments of a training week or a season: id "{plan_id}#{created_at}#{suffix}".
        plan_review_table = club_table("PlanReview")
        # Training weeks; `start_date` is YYYY-MM-DD.
        microcycle_table = club_table("Microcycle", [
            ("workspace_start_index", "workspace_id", "start_date"),
        ])
        # Season plans, with their periods and mesocycles; `start_date` is YYYY-MM-DD.
        season_plan_table = club_table("SeasonPlan", [
            ("workspace_start_index", "workspace_id", "start_date"),
        ])
        club_tournament_table = club_table("ClubTournament")
        club_roster_table = club_table("ClubRosterEntry", [
            ("tournament_index", "tournament_id", "id"),
            ("user_id_index", "user_id", "id"),
        ])

        # ── Club Finance (bank accounts, expenses, budget, installment submissions) ──
        # Every table: key `id`, `account_id_index` (tenant) from club_table, plus the lookups below.
        bank_account_table = club_table("BankAccount")
        bank_adjustment_table = club_table("BankAccountAdjustment", [
            ("bank_account_id_index", "bank_account_id", "id"),
        ])
        # Sparse GSI: only expenses linked to a Finanzas > Torneos tournament (`tournament_id`) are indexed.
        expense_table = club_table("Expense", [
            ("tournament_id_index", "tournament_id", "id"),
        ])
        expense_payment_table = club_table("ExpensePayment", [
            ("expense_id_index", "expense_id", "id"),
            ("bank_account_id_index", "bank_account_id", "id"),
        ])
        budget_item_table = club_table("BudgetItem")
        budget_quantity_table = club_table("BudgetQuantity", [
            ("account_month_index", "account_id", "month"),
        ])
        payment_submission_table = club_table("PaymentSubmission", [
            ("payment_request_id_index", "payment_request_id", "id"),
        ])
        # Tournaments the club budgets in Finanzas (own entity, not "Torneos del Club"); charges and expenses
        # point at them with a plain `tournament_id` attribute (sparse `tournament_id_index` on both tables).
        finance_tournament_table = club_table("FinanceTournament")
        # The per-person facts of a club event (sign-up, attendance, call-up, stats): one row per (event, person),
        # id "{event_id}#{person_id}", so writes are idempotent.
        participation_table = club_table("Participation", [
            ("event_index", "event_id", "user_id"),
            ("user_index", "user_id", "event_id"),
        ])

        # Canonical club event (training, match, other). Ids frozen at migration; legacy calendar and match ids
        # resolve through calendar_index / match_index.
        club_event_table = club_table("ClubEvent", [
            ("account_start_index", "account_id", "start_at"),
            ("workspace_start_index", "workspace_id", "start_at"),
            ("competition_index", "competition_id", "start_at"),
            ("calendar_index", "calendar_event_id", "id"),
            ("match_index", "club_match_id", "id"),
        ])

        # Partners ("aliados"): companies with an agreement with the club. `account_id` of Partner is the club that
        # created it; PartnerLink is one row per (partner, club), id "{partner_id}#{account_id}"; PartnerUser is one
        # row per partner user (id = Cognito sub).
        partner_table = club_table("Partner")
        partner_link_table = club_table("PartnerLink", [
            ("partner_index", "partner_id", "account_id"),
        ])
        partner_user_table = club_table("PartnerUser", [
            ("partner_index", "partner_id", "id"),
        ])
        # Order requests to partners: `account_id` is the buyer's club; newest first per partner and per buyer.
        partner_order_table = club_table("PartnerOrder", [
            ("partner_index", "partner_account", "created_at"),  # partner_account = <partner_id>#<account_id>
            ("user_index", "user_id", "created_at"),
        ])

        # ── Tournaments Feature ──────────────────────────────────────────

        tournament_table = dynamodb.Table(
            self, "Tournament",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )
        tournament_table.add_global_secondary_index(
            index_name="account_id_index",
            partition_key=dynamodb.Attribute(name="account_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        tournament_team_table = dynamodb.Table(
            self, "TournamentTeam",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )
        tournament_team_table.add_global_secondary_index(
            index_name="tournament_index",
            partition_key=dynamodb.Attribute(name="tournament_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )
        tournament_team_table.add_global_secondary_index(
            index_name="group_index",
            partition_key=dynamodb.Attribute(name="group_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        tournament_player_table = dynamodb.Table(
            self, "TournamentPlayer",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )
        tournament_player_table.add_global_secondary_index(
            index_name="tournament_index",
            partition_key=dynamodb.Attribute(name="tournament_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )
        tournament_player_table.add_global_secondary_index(
            index_name="team_index",
            partition_key=dynamodb.Attribute(name="team_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        tournament_match_table = dynamodb.Table(
            self, "TournamentMatch",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )
        tournament_match_table.add_global_secondary_index(
            index_name="tournament_index",
            partition_key=dynamodb.Attribute(name="tournament_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="date", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )
        tournament_match_table.add_global_secondary_index(
            index_name="matchweek_index",
            partition_key=dynamodb.Attribute(name="tournament_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="matchweek", type=dynamodb.AttributeType.NUMBER),
            projection_type=dynamodb.ProjectionType.ALL,
        )
        tournament_match_table.add_global_secondary_index(
            index_name="status_index",
            partition_key=dynamodb.Attribute(name="tournament_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="status", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        tournament_match_event_table = dynamodb.Table(
            self, "TournamentMatchEvent",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )
        tournament_match_event_table.add_global_secondary_index(
            index_name="match_index",
            partition_key=dynamodb.Attribute(name="match_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="event_index", type=dynamodb.AttributeType.NUMBER),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        tournament_invitation_table = dynamodb.Table(
            self, "TournamentInvitation",
            partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery=True,
        )
        tournament_invitation_table.add_global_secondary_index(
            index_name="account_id_index",
            partition_key=dynamodb.Attribute(name="account_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )
        tournament_invitation_table.add_global_secondary_index(
            index_name="token_index",
            partition_key=dynamodb.Attribute(name="token", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )
        tournament_invitation_table.add_global_secondary_index(
            index_name="tournament_index",
            partition_key=dynamodb.Attribute(name="tournament_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # GSI1: categoría + created_at (newest)
        product_table.add_global_secondary_index(
            index_name="GSI1_CategoryNewest",
            partition_key=dynamodb.Attribute(
                name="gsi1_pk",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="gsi1_sk",
                type=dynamodb.AttributeType.STRING,
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # GSI2: featured (totalSold desc usando neg_total_sold)
        product_table.add_global_secondary_index(
            index_name="GSI2_Featured",
            partition_key=dynamodb.Attribute(
                name="gsi2_pk",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="gsi2_sk",  # neg_total_sold
                type=dynamodb.AttributeType.NUMBER,
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # GSI3: precio (para rangos + sort asc/desc)
        product_table.add_global_secondary_index(
            index_name="GSI3_Price",
            partition_key=dynamodb.Attribute(
                name="gsi3_pk",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="gsi3_sk",  # price
                type=dynamodb.AttributeType.NUMBER,
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # GSI5: búsqueda por tag / token (tag search)
        product_table.add_global_secondary_index(
            index_name="GSI5_TagSearch",
            partition_key=dynamodb.Attribute(
                name="gsi5_pk",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="gsi5_sk",  # created_at o similar
                type=dynamodb.AttributeType.STRING,
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # GSI: listado de productos por cuenta (tenant). Reemplaza el scan.
        # Nota: CloudFormation solo permite crear/borrar UN GSI por update;
        # este es el unico cambio de GSI en este deploy.
        product_table.add_global_secondary_index(
            index_name="account_id_index",
            partition_key=dynamodb.Attribute(
                name="account_id",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="id",
                type=dynamodb.AttributeType.STRING,
            ),
            projection_type=dynamodb.ProjectionType.ALL,
        )
        pool = cognito.UserPool(
            self, "JmanageUserPool", 
            account_recovery=cognito.AccountRecovery.EMAIL_ONLY, 
            auto_verify=cognito.AutoVerifiedAttrs(email=True), 
            self_sign_up_enabled=True,
            sign_in_aliases=cognito.SignInAliases(email=True),
            password_policy=cognito.PasswordPolicy(
                min_length=8,
                require_digits=True,
            ),
            deletion_protection=True,
            custom_attributes={
                "role": cognito.StringAttribute(mutable=True),
                "account_ids": cognito.StringAttribute(mutable=True, max_len=2048),
                "accounts_roles": cognito.StringAttribute(mutable=True, max_len=2048),
            }
        )
        pool_web_client = pool.add_client("jmanage-web")
        pool_api_client = pool.add_client("jmanage-api")

        if env_name == 'prod':
            environment = {
                "SLACK_WEBHOOK_URL": os.environ["SLACK_WEBHOOK_URL_PROD"],
                "ONESIGNAL_APP_ID": os.environ["ONESIGNAL_APP_ID_PROD"],
                "ONESIGNAL_REST_API_KEY": os.environ["ONESIGNAL_REST_API_KEY_PROD"],
                "BASE_ACTION_URL": "https://sportsmanage.app",
                "APP_VERSION": "prod",
                "LOG_LEVEL": "WARNING",
            }
        else:
            environment = {
                "SLACK_WEBHOOK_URL": os.environ["SLACK_WEBHOOK_URL_DEV"],
                "ONESIGNAL_APP_ID": os.environ["ONESIGNAL_APP_ID_DEV"],
                "ONESIGNAL_REST_API_KEY": os.environ["ONESIGNAL_REST_API_KEY_DEV"],
                "BASE_ACTION_URL": "https://dev-jmanage-web.vercel.app",
                "APP_VERSION": "dev",
                "LOG_LEVEL": "INFO",
            }

        api = lambda_.Function(self, "API",
            function_name=f"jmanage-api-{env_name}",
            runtime=lambda_.Runtime.PYTHON_3_12,
            code=lambda_.Code.from_asset("../api/lambda_function.zip"),
            handler="app.handler",
            environment={
                "PAYMENT_REQUEST_TABLE_NAME": payment_request_table.table_name,
                "USER_TABLE_NAME": user_table.table_name,
                "WORKSPACE_TABLE_NAME": workspace_table.table_name,
                "MEMBERSHIPS_TABLE_NAME": memberships_table.table_name,
                "PRODUCT_TABLE_NAME": product_table.table_name,
                "PRODUCT_ACCOUNT_GSI": "account_id_index",
                "ORDER_TABLE_NAME": order_table.table_name,
                "ACCOUNT_TABLE_NAME": account_table.table_name,
                "FILE_TABLE_NAME": file_table.table_name,
                "TOURNAMENT_TABLE_NAME": tournament_table.table_name,   
                "TOURNAMENT_TEAM_TABLE_NAME": tournament_team_table.table_name,
                "TOURNAMENT_PLAYER_TABLE_NAME": tournament_player_table.table_name,
                "TOURNAMENT_MATCH_TABLE_NAME": tournament_match_table.table_name,
                "TOURNAMENT_MATCH_EVENT_TABLE_NAME": tournament_match_event_table.table_name,
                "TOURNAMENT_INVITATION_TABLE_NAME": tournament_invitation_table.table_name,
                "VOTATION_TABLE_NAME": votation_table.table_name,
                "TRAINING_SESSION_TABLE_NAME": training_session_table.table_name,
                "TRAINING_DIAGRAM_TABLE_NAME": training_diagram_table.table_name,
                "TRAINING_TASK_TABLE_NAME": training_task_table.table_name,
                "MICROCYCLE_TABLE_NAME": microcycle_table.table_name,
                "SEASON_PLAN_TABLE_NAME": season_plan_table.table_name,
                "PLAN_REVIEW_TABLE_NAME": plan_review_table.table_name,
                "CLUB_TOURNAMENT_TABLE_NAME": club_tournament_table.table_name,
                "CLUB_ROSTER_TABLE_NAME": club_roster_table.table_name,
                "MATCH_MATCHWEEK_GSI": "matchweek_index",
                "MATCH_STATUS_GSI": "status_index",
                "NOTIFICATION_TABLE_NAME": notification_table.table_name,
                "BANK_ACCOUNT_TABLE_NAME": bank_account_table.table_name,
                "BANK_ADJUSTMENT_TABLE_NAME": bank_adjustment_table.table_name,
                "EXPENSE_TABLE_NAME": expense_table.table_name,
                "EXPENSE_PAYMENT_TABLE_NAME": expense_payment_table.table_name,
                "BUDGET_ITEM_TABLE_NAME": budget_item_table.table_name,
                "BUDGET_QUANTITY_TABLE_NAME": budget_quantity_table.table_name,
                "PAYMENT_SUBMISSION_TABLE_NAME": payment_submission_table.table_name,
                "FINANCE_TOURNAMENT_TABLE_NAME": finance_tournament_table.table_name,
                "PARTICIPATION_TABLE_NAME": participation_table.table_name,
                "CLUB_EVENT_TABLE_NAME": club_event_table.table_name,
                "PARTNER_TABLE_NAME": partner_table.table_name,
                "PARTNER_LINK_TABLE_NAME": partner_link_table.table_name,
                "PARTNER_USER_TABLE_NAME": partner_user_table.table_name,
                "PARTNER_ORDER_TABLE_NAME": partner_order_table.table_name,
                "USER_POOL_ID": pool.user_pool_id,
                "USER_POOL_API_CLIENT_ID": pool_api_client.user_pool_client_id,
                "COURIER_AUTH_TOKEN": "pk_prod_SP8ZHJC1A549JCKN1MGYF6CWDG54",
                "COURIER_TOURNAMENTS_AUTH_TOKEN": "pk_3HNYYZ6N41MNN4Q9HEEDG5EGTP3M",
                "BUCKET_NAME": "jmanage-bucket",
                "ENV": env_name,
                **environment
            },
            timeout=Duration.seconds(120),
            memory_size=512
        )


        function_url = api.add_function_url(
            auth_type=lambda_.FunctionUrlAuthType.NONE
        )

        CfnOutput(self, "APIUrl",
            value=function_url.url,
            description="URL of the API function"
        )

        # ── Scheduled payment processor ──────────────────────────────────────
        payment_scheduler = lambda_.Function(self, "PaymentScheduler",
            function_name=f"jmanage-payment-scheduler-{env_name}",
            runtime=lambda_.Runtime.PYTHON_3_12,
            code=lambda_.Code.from_asset("../api/lambda_function.zip"),
            handler="scheduled_handler.handler",
            timeout=Duration.seconds(300),
            memory_size=256,
            environment={
                "PAYMENT_REQUEST_TABLE_NAME": payment_request_table.table_name,
                "NOTIFICATION_TABLE_NAME": notification_table.table_name,
                "USER_TABLE_NAME": user_table.table_name,
                "MEMBERSHIPS_TABLE_NAME": memberships_table.table_name,
                "PAYMENT_SUBMISSION_TABLE_NAME": payment_submission_table.table_name,
                "BANK_ADJUSTMENT_TABLE_NAME": bank_adjustment_table.table_name,
                "BUCKET_NAME": "jmanage-bucket",
                "COURIER_AUTH_TOKEN": "pk_prod_SP8ZHJC1A549JCKN1MGYF6CWDG54",
                **{k: environment[k] for k in ("SLACK_WEBHOOK_URL", "ONESIGNAL_APP_ID", "ONESIGNAL_REST_API_KEY")},
                "ENV": env_name,
            }
        )

        payment_request_table.grant_read_write_data(payment_scheduler)
        notification_table.grant_read_write_data(payment_scheduler)
        user_table.grant_read_write_data(payment_scheduler)
        memberships_table.grant_read_write_data(payment_scheduler)
        payment_submission_table.grant_read_write_data(payment_scheduler)
        bank_adjustment_table.grant_read_write_data(payment_scheduler)

        # 1am US Eastern = 06:00 UTC
        events.Rule(self, "PaymentSchedulerRule",
            schedule=events.Schedule.cron(hour="6", minute="0"),
            targets=[targets.LambdaFunction(payment_scheduler)]
        )

        # ── Training week reminders ─────────────────────────────────────────
        # Hourly, because each club chooses its deadline in its own timezone. Each notice is sent once.
        training_reminders = lambda_.Function(self, "TrainingReminders",
            function_name=f"jmanage-training-reminders-{env_name}",
            runtime=lambda_.Runtime.PYTHON_3_12,
            code=lambda_.Code.from_asset("../api/lambda_function.zip"),
            handler="services.training_reminders.handler",
            timeout=Duration.seconds(300),
            memory_size=256,
            environment={
                "ACCOUNT_TABLE_NAME": account_table.table_name,
                "WORKSPACE_TABLE_NAME": workspace_table.table_name,
                "MEMBERSHIPS_TABLE_NAME": memberships_table.table_name,
                "USER_TABLE_NAME": user_table.table_name,
                "MICROCYCLE_TABLE_NAME": microcycle_table.table_name,
                "PLAN_REVIEW_TABLE_NAME": plan_review_table.table_name,
                "NOTIFICATION_TABLE_NAME": notification_table.table_name,
                **{k: environment[k] for k in ("ONESIGNAL_APP_ID", "ONESIGNAL_REST_API_KEY", "BASE_ACTION_URL")},
                "ENV": env_name,
            }
        )
        for table in (account_table, workspace_table, memberships_table, user_table, microcycle_table):
            table.grant_read_data(training_reminders)
        plan_review_table.grant_read_write_data(training_reminders)
        notification_table.grant_read_write_data(training_reminders)

        events.Rule(self, "TrainingRemindersRule",
            schedule=events.Schedule.cron(minute="0"),
            targets=[targets.LambdaFunction(training_reminders)]
        )

        CfnOutput(self, "PaymentRequestTableName",
            value=payment_request_table.table_name,
            description="Name of the PaymentRequest table")
        
        CfnOutput(self, "UserTableName",
            value=user_table.table_name,
            description="Name of the User table")
        
        CfnOutput(self, "WorkspaceTableName",
            value=workspace_table.table_name,
            description="Name of the Workspace table")   
        
        CfnOutput(self, "MembershipsTableName",
            value=memberships_table.table_name,
            description="Name of the Memberships table")
        
        CfnOutput(self, "ProductTableName",
            value=product_table.table_name,
            description="Name of the Product table")

        CfnOutput(self, "OrderTableName",
            value=order_table.table_name,
            description="Name of the Order table")
        
        CfnOutput(self, "AccountTableName",
            value=account_table.table_name,
            description="Name of the Account table")
        
        CfnOutput(self, "FileTableName",
            value=file_table.table_name,
            description="Name of the File table")
        
        CfnOutput(self, "TournamentTableName",
            value=tournament_table.table_name,
            description="Name of the Tournament table")
        
        CfnOutput(self, "TournamentTeamTableName",
            value=tournament_team_table.table_name,
            description="Name of the TournamentTeam table")
        
        CfnOutput(self, "TournamentPlayerTableName",
            value=tournament_player_table.table_name,
            description="Name of the TournamentPlayer table")
        
        CfnOutput(self, "TournamentMatchTableName",
            value=tournament_match_table.table_name,
            description="Name of the TournamentMatch table")
        
        CfnOutput(self, "TournamentMatchEventTableName",
            value=tournament_match_event_table.table_name,
            description="Name of the TournamentMatchEvent table")

        CfnOutput(self, "TournamentInvitationTableName",
            value=tournament_invitation_table.table_name,
            description="Name of the TournamentInvitation table")

        CfnOutput(self, "VotationTableName",
            value=votation_table.table_name,
            description="Name of the Votation table")

        CfnOutput(self, "TrainingSessionTableName",
            value=training_session_table.table_name,
            description="Name of the TrainingSession table")

        CfnOutput(self, "ClubTournamentTableName",
            value=club_tournament_table.table_name,
            description="Name of the ClubTournament table")

        CfnOutput(self, "ClubRosterEntryTableName",
            value=club_roster_table.table_name,
            description="Name of the ClubRosterEntry table")

        CfnOutput(self, "ClubEventTableName",
            value=club_event_table.table_name,
            description="Name of the ClubEvent table")
        CfnOutput(self, "PartnerTableName",
            value=partner_table.table_name,
            description="Name of the Partner table")
        CfnOutput(self, "PartnerLinkTableName",
            value=partner_link_table.table_name,
            description="Name of the PartnerLink table")
        CfnOutput(self, "PartnerUserTableName",
            value=partner_user_table.table_name,
            description="Name of the PartnerUser table")
        CfnOutput(self, "PartnerOrderTableName",
            value=partner_order_table.table_name,
            description="Name of the PartnerOrder table")

        CfnOutput(self, "NotificationTableName",
            value=notification_table.table_name,
            description="Name of the Notification table")
        
        CfnOutput(self, "UserPoolId",
            value=pool.user_pool_id,
            description="ID of the User Pool")
        
        CfnOutput(self, "UserPoolWebClientId",
            value=pool_web_client.user_pool_client_id,
            description="ID of the User Pool Client")
        
        CfnOutput(self, "UserPoolApiClientId",
            value=pool_api_client.user_pool_client_id,
            description="ID of the User Pool API Client")

        CfnOutput(self, "EnvUsed",
            value=env_name,
            description="Environment used")

        CfnOutput(self, "matchweek_index",
            value="Matchweek index",
            description="Name of the matchweek index")
        
        payment_request_table.grant_read_write_data(api);
        user_table.grant_read_write_data(api);
        workspace_table.grant_read_write_data(api);
        memberships_table.grant_read_write_data(api);
        product_table.grant_read_write_data(api);
        order_table.grant_read_write_data(api);
        account_table.grant_read_write_data(api);
        file_table.grant_read_write_data(api);
        tournament_table.grant_read_write_data(api);
        tournament_team_table.grant_read_write_data(api);
        tournament_player_table.grant_read_write_data(api);
        tournament_match_table.grant_read_write_data(api);
        tournament_match_event_table.grant_read_write_data(api);
        tournament_invitation_table.grant_read_write_data(api);
        votation_table.grant_read_write_data(api);
        training_diagram_table.grant_read_write_data(api)
        training_task_table.grant_read_write_data(api)
        microcycle_table.grant_read_write_data(api)
        season_plan_table.grant_read_write_data(api)
        plan_review_table.grant_read_write_data(api)
        training_session_table.grant_read_write_data(api);
        club_tournament_table.grant_read_write_data(api);
        club_roster_table.grant_read_write_data(api);
        notification_table.grant_read_write_data(api);
        bank_account_table.grant_read_write_data(api);
        bank_adjustment_table.grant_read_write_data(api);
        expense_table.grant_read_write_data(api);
        expense_payment_table.grant_read_write_data(api);
        budget_item_table.grant_read_write_data(api);
        budget_quantity_table.grant_read_write_data(api);
        payment_submission_table.grant_read_write_data(api);
        finance_tournament_table.grant_read_write_data(api);
        participation_table.grant_read_write_data(api)
        club_event_table.grant_read_write_data(api)
        partner_table.grant_read_write_data(api)
        partner_link_table.grant_read_write_data(api)
        partner_user_table.grant_read_write_data(api)
        partner_order_table.grant_read_write_data(api)
        pool.grant(api, "cognito-idp:ListUsers")
        pool.grant(api, "cognito-idp:SignUp")
        pool.grant(api, "cognito-idp:AdminGetUser")
        pool.grant(api, "cognito-idp:AdminUpdateUserAttributes")
        pool.grant(api, "cognito-idp:AdminDeleteUser")
        pool.grant(api, "cognito-idp:AdminDisableUser")
        pool.grant(api, "cognito-idp:AdminEnableUser")
        # Team-owner invitation accept flow creates a confirmed user with a permanent
        # password (see repositories/cognito_idp_actions.py:admin_create_confirmed_user).
        pool.grant(api, "cognito-idp:AdminCreateUser")
        pool.grant(api, "cognito-idp:AdminSetUserPassword")
