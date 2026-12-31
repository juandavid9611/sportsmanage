import os
import boto3


dynamodb = boto3.resource("dynamodb")


def payment_request_table():
    return dynamodb.Table(os.getenv("PAYMENT_REQUEST_TABLE_NAME"))


def user_table():
    return dynamodb.Table(os.getenv("USER_TABLE_NAME"))


def workspace_table():
    return dynamodb.Table(os.getenv("WORKSPACE_TABLE_NAME"))


def membership_table():
    return dynamodb.Table(os.getenv("MEMBERSHIPS_TABLE_NAME"))


def product_table():
    return dynamodb.Table(os.getenv("PRODUCT_TABLE_NAME"))


def order_table():
    return dynamodb.Table(os.getenv("ORDER_TABLE_NAME"))


def account_table():
    return dynamodb.Table(os.getenv("ACCOUNT_TABLE_NAME"))


def file_table():
    return dynamodb.Table(os.getenv("FILE_TABLE_NAME"))


def tournament_table():
    return dynamodb.Table(os.getenv("TOURNAMENT_TABLE_NAME"))


def tournament_team_table():
    return dynamodb.Table(os.getenv("TOURNAMENT_TEAM_TABLE_NAME"))


def tournament_player_table():
    return dynamodb.Table(os.getenv("TOURNAMENT_PLAYER_TABLE_NAME"))


def tournament_match_table():
    return dynamodb.Table(os.getenv("TOURNAMENT_MATCH_TABLE_NAME"))


def tournament_match_event_table():
    return dynamodb.Table(os.getenv("TOURNAMENT_MATCH_EVENT_TABLE_NAME"))


def notification_table():
    return dynamodb.Table(os.getenv("NOTIFICATION_TABLE_NAME"))


def votation_table():
    return dynamodb.Table(os.getenv("VOTATION_TABLE_NAME"))


def tournament_invitation_table():
    return dynamodb.Table(os.getenv("TOURNAMENT_INVITATION_TABLE_NAME"))


def training_session_table():
    return dynamodb.Table(os.getenv("TRAINING_SESSION_TABLE_NAME"))


def microcycle_table():
    return dynamodb.Table(os.getenv("MICROCYCLE_TABLE_NAME"))


def plan_review_table():
    return dynamodb.Table(os.getenv("PLAN_REVIEW_TABLE_NAME"))


def season_plan_table():
    return dynamodb.Table(os.getenv("SEASON_PLAN_TABLE_NAME"))


def training_task_table():
    return dynamodb.Table(os.getenv("TRAINING_TASK_TABLE_NAME"))


def training_diagram_table():
    return dynamodb.Table(os.getenv("TRAINING_DIAGRAM_TABLE_NAME"))


def club_tournament_table():
    return dynamodb.Table(os.getenv("CLUB_TOURNAMENT_TABLE_NAME"))


def club_roster_table():
    return dynamodb.Table(os.getenv("CLUB_ROSTER_TABLE_NAME"))


# ── Finance module (bank accounts, expenses, budget, payment submissions) ─────

def bank_account_table():
    return dynamodb.Table(os.getenv("BANK_ACCOUNT_TABLE_NAME"))


def bank_adjustment_table():
    return dynamodb.Table(os.getenv("BANK_ADJUSTMENT_TABLE_NAME"))


def expense_table():
    return dynamodb.Table(os.getenv("EXPENSE_TABLE_NAME"))


def expense_payment_table():
    return dynamodb.Table(os.getenv("EXPENSE_PAYMENT_TABLE_NAME"))


def budget_item_table():
    return dynamodb.Table(os.getenv("BUDGET_ITEM_TABLE_NAME"))


def budget_quantity_table():
    return dynamodb.Table(os.getenv("BUDGET_QUANTITY_TABLE_NAME"))


def payment_submission_table():
    return dynamodb.Table(os.getenv("PAYMENT_SUBMISSION_TABLE_NAME"))


def participation_table():
    return dynamodb.Table(os.getenv("PARTICIPATION_TABLE_NAME"))


def club_event_table():
    """The canonical club Event (docs/NAMING.md): one record per club event."""
    return dynamodb.Table(os.getenv("CLUB_EVENT_TABLE_NAME"))


def finance_tournament_table():
    endpoint = os.getenv("FINANCE_TOURNAMENT_DDB_ENDPOINT")
    resource = local_dynamodb(endpoint) if endpoint else dynamodb
    return resource.Table(os.getenv("FINANCE_TOURNAMENT_TABLE_NAME"))


# ── Local-only DynamoDB (try a table before infra deploys it) ──────────────────
# `FINANCE_TOURNAMENT_DDB_ENDPOINT=http://127.0.0.1:8010` in a LOCAL .env sends ONLY that table to a DynamoDB on this
# machine (api/scripts/local_ddb.py); every other table keeps using the real dev tables. Refused inside Lambda and for
# any host that is not this machine, and it uses dummy credentials, so real keys never go to that endpoint.
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")
_local_resources: dict[str, object] = {}


def local_dynamodb(endpoint: str):
    from urllib.parse import urlparse

    if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        raise RuntimeError("A local DynamoDB endpoint is not allowed inside AWS Lambda")
    parsed = urlparse(endpoint)
    host = parsed.hostname or ""
    if parsed.scheme != "http" or (host not in _LOCAL_HOSTS and f"[{host}]" not in _LOCAL_HOSTS):
        raise RuntimeError(f"Local DynamoDB endpoint must be http://localhost:<port> (got {endpoint!r})")
    if endpoint not in _local_resources:
        _local_resources[endpoint] = boto3.resource(
            "dynamodb", endpoint_url=endpoint, region_name="us-west-2",
            aws_access_key_id="local", aws_secret_access_key="local",
        )
    return _local_resources[endpoint]


def partner_table():
    """Partner companies ("aliados"); `account_id` is the club that created the partner."""
    return dynamodb.Table(os.getenv("PARTNER_TABLE_NAME"))


def partner_link_table():
    """One row per (partner, club): which clubs a partner works with, and whether that link is active."""
    return dynamodb.Table(os.getenv("PARTNER_LINK_TABLE_NAME"))


def partner_user_table():
    """One row per partner user (id = Cognito sub): the partner that user belongs to."""
    return dynamodb.Table(os.getenv("PARTNER_USER_TABLE_NAME"))


def partner_order_table():
    """Order requests to partners ("aliados"): one row per order; `account_id` is the buyer's club."""
    return dynamodb.Table(os.getenv("PARTNER_ORDER_TABLE_NAME"))
