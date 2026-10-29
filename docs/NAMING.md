# Naming: SportsManage (formerly jmanage)

The project is called **SportsManage**. Everything we own in the repo uses that name: the repository,
the README and docs, the Python package `infra/sportsmanage_infra`, the CDK class `SportsManageInfraStack`,
the Slack deploy labels.

## What still says "jmanage" and must NOT be renamed

These names are live in AWS (or in public URLs). Changing one makes CloudFormation create a new, empty
resource and delete or orphan the old one, or breaks existing clients. They are identifiers, not branding.

| Identifier | Where | Why it stays |
|---|---|---|
| `JmanageInfraStack` / `JmanageInfraStack-dev` | `infra/app.py` (stack id) | The CloudFormation stack name. It prefixes every DynamoDB table name (`JmanageInfraStack-dev-*`); a new stack id means new empty tables. |
| `JmanageInfraStack-dev-*` table names | IAM policy, dev-seed safety checks, docs | Same reason. The dev-seed `safety.py` and `infra/iam/dev-contributor-policy.json` match on this prefix. |
| `jmanage-bucket` | `BUCKET_NAME`, S3 policy, guide videos in `web/` | S3 bucket names cannot be renamed; the data would have to be copied. |
| `jmanage-api-dev`, `jmanage-api-prod`, `jmanage-payment-scheduler-*` | Lambda `function_name`, `api-deploy.yml` | Changing `function_name` replaces the function. |
| `JmanageUserPool`, clients `jmanage-web` / `jmanage-api` | Cognito in the stack | The pool and client ids are baked into the web app and the Lambda env. |
| `jmanage.app`, `dev-jmanage-web.vercel.app` | `BASE_ACTION_URL` defaults | Real URLs used in links sent to users. They change only when the domain changes. |
| `jmanage-web#NNN` | code comments, `docs/plans/` | References to issues and PRs of the old (archived) repositories. |

`docs/plans/` and the dated specs under `api/docs`, `web/docs` are historical records and keep the names
they were written with.

## If you ever do want to rename the AWS side

It is a data migration, not a refactor: deploy a new stack under the new name, copy the DynamoDB tables
(PITR restore or export/import), copy the bucket, then cut over the env vars, Cognito and the web build.
Plan it as its own project. Never rename a stack id or `function_name` in a normal PR; `tools/synth_diff.py`
(run by `infra-ci.yml`) flags such a change as "needs owner review".

## How the rename was verified

`python tools/synth_diff.py --base <checkout before the rename> --head .` synthesizes both stacks (dev and
prod) of each tree offline and compares the CloudFormation templates. The result must be identical.
