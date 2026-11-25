# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
source .venv/bin/activate
cdk synth        # Preview the CloudFormation template
cdk diff         # Compare current code with deployed stack
cdk deploy       # Deploy to AWS
cdk ls           # List stacks
```

## Architecture

Single CDK stack (`sportsmanage_infra/sportsmanage_infra_stack.py`) that provisions all AWS resources. The stack accepts an `env_name` parameter (`dev` or `prod`) which controls environment-specific config (log level, Slack webhook).

**Resources provisioned:**
- DynamoDB tables — one per entity (User, ClubEvent, Workspace, Membership, Product, Order, Account, File, Tournament, TournamentTeam, TournamentPlayer, TournamentMatch, TournamentMatchEvent, ...). Each has an `account_id_index` GSI for tenant-scoped queries. `ClubEvent` is the canonical club event (six GSIs). The four tables of the retired event model and their env vars stay in the stack, `RETAIN`ed and no longer read by the API, until R5 removes them (owner-confirmed; see `docs/NAMING.md`); never deploy infra during the event migration freeze (a deploy rewrites the Lambda env map and drops `EVENT_WRITES`).
- AWS Lambda — Python 3.12, loaded from `../api/lambda_function.zip`
- Cognito User Pool + two clients (web, api)
- S3 bucket (`jmanage-bucket`)

## Deployment flow

`api/` and `infra/` live side by side in the monorepo. CDK reads the Lambda zip from `../api/lambda_function.zip` (relative to `infra/`).

1. Make changes in `api/`
2. `cd ../api && ./package_for_lambda.sh` (requires Docker)
3. `cd ../infra && cdk deploy`

In CI this is done by `.github/workflows/infra-deploy.yml` (builds the zip from `api/`, then `cdk deploy`).

## Changing infra safely (no AWS account needed)

See "Adding or changing a DynamoDB table" in [`../api/CONTRIBUTING.md`](../api/CONTRIBUTING.md#5-adding-or-changing-a-dynamodb-table-or-any-infra).
Short version: `make infra-synth` to check, `make synth-diff BASE=<other checkout>` to compare, never `cdk deploy`
locally (GitHub Actions deploys after merge), never rename or re-key an existing table. The `infra-ci`
check fails with "needs owner review" on removals/replacements.
