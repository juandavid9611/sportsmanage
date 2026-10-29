# Optional: a dev-only AWS identity for contributors

Most work needs NO AWS: `make api-test` runs on moto and `make infra-synth` is offline. Give a contributor
AWS access only when he must run the API against real DEV data.

Dev and prod live in **one AWS account and region (`us-west-2`)**. There is no account boundary between
them, so the only protection is the policy below: it allows names that start with `JmanageInfraStack-dev-`
and explicitly denies every other DynamoDB table (the prod tables are called `JmanageInfraStack-...` without
`dev`). Belt and braces: a mistake in the Allow part is still stopped by the Deny.

Template: [`infra/iam/dev-contributor-policy.json`](../infra/iam/dev-contributor-policy.json).

## For the owner: create the identity (you do this, nothing here is automated)

1. Replace the placeholders in a COPY of the policy (do not commit the real values):
   - `<ACCOUNT_ID>`: the 12-digit AWS account id.
   - `<DEV_USER_POOL_ID>`: the id of the DEV Cognito user pool, e.g. `us-west-2_xxxxxxxxx`. Read it from the
     dev Lambda: `aws lambda get-function-configuration --function-name jmanage-api-dev --query 'Environment.Variables.USER_POOL_ID'`
     (do not copy the other variables of that output; they include secrets).
2. Create an IAM user (or an IAM Identity Center permission set) for the contributor and attach the policy
   (name it `sportsmanage-dev-contributor`). Prefer a user with no console access and one access key, or SSO if you use it.
3. Send the access key to him through a password manager, never by chat/email in clear text.
4. Review it every few months, and delete the key when he stops needing it. If a key leaks: deactivate it in IAM at once.
5. Check the table name prefix once with your admin profile (`aws dynamodb list-tables`): dev tables must start with
   `JmanageInfraStack-dev-` and prod ones with `JmanageInfraStack-` followed by a capital letter. This template assumes CDK's default
   naming (stack name + logical id) and was checked against the live account on 2026-10-29 (30 dev tables, 30 prod tables, no others; IAM policy simulator: 17 allow/deny cases, 0 mismatches).

What the policy allows:

| Service | Actions | Scope |
|---|---|---|
| DynamoDB | `GetItem, BatchGetItem, Query, Scan, PutItem, UpdateItem, DeleteItem, BatchWriteItem, ConditionCheckItem, DescribeTable` (the same set CDK's `grant_read_write_data` gives the API; transactions use these actions) | `table/JmanageInfraStack-dev-*` and its indexes |
| DynamoDB | `ListTables` | `*` (the API does not support narrowing it; names are visible, data is not) |
| Cognito | `ListUsers, SignUp, AdminGetUser, AdminUpdateUserAttributes, AdminDeleteUser, AdminDisableUser, AdminEnableUser, AdminCreateUser, AdminSetUserPassword` (the `pool.grant(api, ...)` list of the stack) | the DEV user pool only |
| S3 | `GetObject, PutObject, DeleteObject`; `ListBucket` only with prefix `dev/*` | `jmanage-bucket/dev/*` (the API builds keys as `<ENV>/accounts/...`, see `repositories/s3_keys.py`, and `ENV=dev` in dev) |
| CloudWatch Logs | `DescribeLogStreams, FilterLogEvents, GetLogEvents` | `/aws/lambda/jmanage-api-dev` only |
| Deny | all data/table DynamoDB actions on anything that is not `JmanageInfraStack-dev-*` | explicit Deny wins over any Allow |

Not included on purpose: IAM, CloudFormation/CDK, Lambda (no code updates), SNS/SES, anything prod.

Not verified: the policy was not run through the IAM policy validator or Access Analyzer (that needs AWS), only
checked as valid JSON. Test it the first time with the contributor's profile (commands below) and fix by reading
the `AccessDenied` message, which names the missing action.

## For the contributor (Daniel): use it

1. Install the AWS CLI v2, then create a named profile (never put these keys in the repo or in `.env`):

   ```bash
   aws configure --profile sportsmanage-dev
   # AWS Access Key ID / Secret: from the owner, Default region: us-west-2, Output: json
   export AWS_PROFILE=sportsmanage-dev     # in the terminal where you run the API
   ```

2. Confirm you are the right identity, then confirm you reach DEV and only DEV:

   ```bash
   aws sts get-caller-identity
   aws dynamodb list-tables --query "TableNames[?starts_with(@, 'JmanageInfraStack-dev-')] | [0]"
   aws dynamodb describe-table --table-name <the dev table name printed above> --query Table.TableStatus
   ```

   The last command prints `"ACTIVE"`. A table whose name does NOT start with `JmanageInfraStack-dev-` must answer
   `AccessDeniedException`: if it ever works, stop and tell the owner.

3. Local API: copy the `.env` values from the owner into `api/.env` (not committed). Rules:
   - `ENV=dev`, `AWS_REGION=us-west-2`.
   - Every `*_TABLE_NAME` must be the **dev** table (`JmanageInfraStack-dev-...`). The owner gives you the list.
   - `USER_POOL_ID` / `USER_POOL_API_CLIENT_ID` of the DEV pool, `BUCKET_NAME=jmanage-bucket`.
   - **Never put a prod table name, prod pool id or prod key in your `.env`.** If a name has no `-dev-` in it, it is not yours.
     Dev data is a scrubbed copy of prod (`docs/shared-dev-data-risk-matrix.md`), but writes there are still real writes.
   - Then `make api-venv` and `cd api && .venv/bin/python app.py` (http://localhost:8085).

4. Logs of the deployed dev API: `aws logs tail /aws/lambda/jmanage-api-dev --since 30m`.

Leave `AWS_PROFILE` unset (or switch terminal) when you are not working against dev, so that tests and tools
never see real credentials (`api/tests/conftest.py` already neutralizes them for the tests).
