# SportsManage

SportsManage is a multi-tenant SaaS for running sports clubs and academies:
members, calendar and training sessions, tournaments (groups, teams,
players, matches), payments and invoicing, a club shop, voting, finance and
notifications.

> **Naming.** The project used to be called *jmanage*. The name stays in a few deployed AWS identifiers
> because renaming them would make CloudFormation replace live resources (see `docs/NAMING.md`). Do not
> "fix" them.

This single repository holds everything. If you are new, read this file first,
then `ARCHITECTURE.md` (how the pieces fit together), then the `CLAUDE.md` of
the part you will work on.

## Repository layout

```
sportsmanage/
├── api/      FastAPI backend (Python 3.12). Deployed as one AWS Lambda.
├── web/      React 18 + Vite single-page app (Minimal UI kit, MUI). Deployed on Vercel.
├── infra/    AWS CDK (Python): DynamoDB tables, Cognito, Lambda functions, S3.
├── docs/     Shared docs: plans/, shared-dev-data-risk-matrix.md, MIGRATION.md
├── tools/    Helper scripts (e.g. run the local API against prod data, read-only)
├── .github/workflows/   CI: api-ci.yml, infra-ci.yml, web-ci.yml (PR checks), api-deploy.yml, infra-deploy.yml (deploys)
├── Makefile             Shortcuts: make help
├── ARCHITECTURE.md      Architecture and core concepts across the 3 parts
└── CLAUDE.md            Guidance for Claude Code (the AI assistant) in this repo
```

Each part has its own `CLAUDE.md` with its commands and conventions
(`api/CLAUDE.md`, `web/CLAUDE.md`, `infra/CLAUDE.md`).

## How the parts fit together

- The **web** app talks to the **api** over HTTPS and signs users in with
  **Cognito** (AWS Amplify on the client).
- The **api** stores data in **DynamoDB** (one table per entity) and files in
  **S3**. Every record belongs to an `account_id` (the tenant).
- **infra** creates the tables, the Cognito user pool, the Lambda functions
  and their environment variables. When you add a new table you change infra
  first, then the api.
- `infra/` loads the Lambda code from `api/lambda_function.zip`, so `api/` and
  `infra/` must stay next to each other at the repo root.

## Prerequisites

- **Git** (and a GitHub account with access to this repository).
- **Python 3.12** (api and infra).
- **Node.js 20** and **yarn** (web). Use yarn: `web/yarn.lock` is the lockfile
  that is kept up to date (`web/package-lock.json` is old, do not use `npm ci`).
- **AWS CLI** configured with a profile that can reach the dev account
  (only needed to run against dev data, to run `cdk`, or the seed scripts).
- **Docker** (only to build the Lambda zip locally with `api/package_for_lambda.sh`;
  CI builds the zip without Docker).
- **AWS CDK CLI** (`npm install -g aws-cdk`) to run `cdk synth` / `cdk deploy`
  from `infra/`. Normally CI deploys for you.

## Run each part locally

Never commit `.env` files. Ask the owner for the dev values; this repo only
lists variable names.

### api (FastAPI, port 8085)

```bash
cd api
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# create api/.env (not committed). Names it needs include:
#   <ENTITY>_TABLE_NAME / <ENTITY>_..._GSI for each DynamoDB table, BUCKET_NAME,
#   USER_POOL_ID, USER_POOL_API_CLIENT_ID, ACCOUNT_ID, AWS_REGION, ENV, LOG_LEVEL,
#   SLACK_WEBHOOK_URL, COURIER_AUTH_TOKEN, ONESIGNAL_APP_ID, ONESIGNAL_REST_API_KEY
python app.py          # uvicorn with hot reload on http://localhost:8085
```

In production the table names and pool ids are injected by CDK as Lambda
environment variables; locally you provide them in `.env`. To run the local API
against prod data in **read-only** mode (writes return 403) see
`tools/run_local_api_prod_readonly.py` (run it from `api/`).

### web (React + Vite, port 3031)

```bash
cd web
yarn install
# create web/.env (not committed). Names: VITE_SERVER_URL, VITE_ASSET_URL,
#   VITE_AWS_AMPLIFY_USER_POOL_ID, VITE_AWS_AMPLIFY_USER_POOL_WEB_CLIENT_ID,
#   VITE_AWS_AMPLIFY_REGION, VITE_MAGICBELL_API_KEY (copy web/.env.example to web/.env as a starting point)
yarn dev               # http://localhost:3031
```

Point `VITE_SERVER_URL` at your local API (`http://localhost:8085`) or at the
dev API. The API only allows CORS from `localhost:3030` / `3031` and the Vercel
domains.

### infra (AWS CDK)

```bash
cd infra
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# the stack needs the Lambda zip: build it first
(cd ../api && ./package_for_lambda.sh)      # needs Docker, creates api/lambda_function.zip
cdk ls
cdk synth              # preview the CloudFormation template (dev stack by default)
cdk diff               # compare with what is deployed
```

`CDK_ENV=prod` selects the prod stack, anything else is `dev`. The stack also
reads `SLACK_WEBHOOK_URL_DEV|PROD`, `ONESIGNAL_APP_ID_DEV|PROD` and
`ONESIGNAL_REST_API_KEY_DEV|PROD` from the environment (names only here).
You normally do not run `cdk deploy` yourself: CI does it (see below).

No AWS account? `make infra-synth` synthesizes the stack offline with dummy values for
`SLACK_WEBHOOK_URL_DEV`, `ONESIGNAL_APP_ID_DEV`, `ONESIGNAL_REST_API_KEY_DEV` (and the `_PROD` ones) and a dummy
`api/lambda_function.zip` (removed afterwards). `make synth-diff BASE=<other checkout>` compares two trees.

## Working on the API

You can change, test and review API code **without an AWS account**.

1. Prerequisites: Git, **Python 3.12** and `make` (nothing else, no AWS CLI, no Docker, no `.env`).
2. From the repo root:
   ```bash
   make api-venv      # creates api/.venv and installs api/requirements-dev.txt (once)
   make api-test      # runs the whole test suite (~460 tests, about 30 seconds)
   ```
   Run `make help` to see every command. The tests fake DynamoDB and S3 with `moto`, so they never touch AWS.
3. Read **[`api/CONTRIBUTING.md`](./api/CONTRIBUTING.md)** before your first change: where a new endpoint goes,
   how to write a test, the rules about money, tenants and permissions, and the PR checklist. It also explains
   how to add a DynamoDB table safely.
4. Open a pull request into `develop`. CI (`api-ci`) runs the tests on every PR and the owner reviews it.
   By team agreement, changes under `api/` and `infra/` are not merged without the owner's approval (GitHub
   does not enforce this on the free plan, see the note under "Flow").

When do you need AWS access? Only to run the API **against real dev data** (`python app.py` with a `.env`).
The owner can give you a dev-only identity: see [`docs/dev-aws-access.md`](./docs/dev-aws-access.md). Never use prod
credentials or prod table names. You never deploy by hand: merging to `develop` deploys dev through GitHub Actions
(and `main` is production).

## Tests and checks

```bash
# api  (no AWS needed; or simply: make api-test)
cd api
pip install -r requirements-dev.txt
python -m pytest tests -q

# web  (there is no unit-test framework; lint + build are the gate)
cd web
yarn lint              # same as: npm run lint
yarn build             # same as: npm run build
yarn fm:check          # prettier check (optional)

# infra
cd infra
pip install pytest
python -m pytest tests/unit -q
```

Before opening a PR, run the checks of every part you touched.

## Branches, environments and deploys

| Branch    | Environment | What deploys it |
|-----------|-------------|-----------------|
| `develop` | **dev**     | GitHub Actions (api, infra) and Vercel (web) |
| `main`    | **prod**    | GitHub Actions (api, infra) and Vercel (web) |

Flow:

1. Create a branch from `develop` (`feat/short-name` or `fix/short-name`).
2. Open a pull request **into `develop`**. CI runs lint + build for web changes.
3. After the owner approves and merges, `develop` deploys to **dev**: test there.
4. The owner opens a release PR **`develop` -> `main`**. Merging deploys **prod**.

Never push directly to `main` or `develop` and never force-push.

> **Not enforced by GitHub.** The repository is private on the free plan, where branch protection and rulesets
> are not applied (the ruleset `protect-develop-main` exists and starts working if the plan is upgraded). Two
> things replace it: the rule above is a team agreement, and the prod deploy jobs only run for the owner
> (`github.actor` guard in `api-deploy.yml` and `infra-deploy.yml`), so a push to `main` by anyone else deploys
> nothing to prod. The guard prevents accidents; it is not a security boundary.

### Automation around pull requests

| What | Where | Does |
|------|-------|------|
| PR template | `.github/pull_request_template.md` | Checklist shown when you open a PR (checks run, no secrets, infra rules, Decimal money) |
| Labels | `.github/labeler.yml`, `labeler.yml` workflow | Adds `api` / `web` / `infra` / `ci` / `docs` and `owner-review` from the files changed |
| Slack | `notify-slack.yml` | Pings when someone other than the owner opens a PR (with the areas it touches) and when a CI check fails. Webhook: secret `SLACK_WEBHOOK_URL_REVIEWS`, else `SLACK_WEBHOOK_URL_DEV` |
| Secret scan | `secret-scan.yml`, `.gitleaksignore` | `gitleaks` over the commits a PR or push adds; fails on any new credential. Locally: `make secrets-scan` (Docker) |
| Pre-commit guard | `.githooks/pre-commit`, `make hooks` | Refuses `.env` files, and runs gitleaks if it is installed. Run `make hooks` once per clone |
| Claude Code guardrails | `.claude/settings.json` | Rules for every Claude Code session in this repo: no `cdk deploy`, no push to `main`/`develop`, no force push, no `gh pr merge`/`gh workflow run`/`gh secret`, no AWS write or IAM commands, no reading `.env` or `~/.aws`; asks before other pushes, `aws`, and edits to `.github/`, `infra/`, `.claude/`, `.githooks/`, `Makefile` |

The Claude rules are guardrails, not a security boundary: a rule matches the command text as written
(`git -C . push origin main` is not the same text as `git push origin main`). For hard enforcement use the
sandbox or a hook. The same goes for the workflow guards above.


What each workflow does (the deploys are path-filtered, so a change only deploys its own part; the CI checks run on every PR so they can be required once branch protection is enforced):

| Workflow | Runs when | Does |
|----------|-----------|------|
| `api-deploy.yml`   | push to `develop` / `main` touching `api/**`, unless the same push also touches `infra/**` (then Deploy Infra ships the API code) | builds `lambda_function.zip`, updates Lambda `jmanage-api-dev` (develop) or `jmanage-api-prod` (main), notifies Slack |
| `infra-deploy.yml` | push to `develop` / `main` touching `infra/**`, or manually (Run workflow, choose dev/prod) | builds the zip from `api/`, runs `cdk deploy` for dev (develop) or prod (main), notifies Slack |
| `api-ci.yml`       | every pull request | installs `requirements-dev.txt`, runs the API tests with no AWS variables. Does not deploy |
| `infra-ci.yml`     | every pull request | synthesizes the CDK stack for base and PR offline (`tools/synth_diff.py`), fails with "needs owner review" on removals/replacements. No AWS credentials |
| `web-ci.yml`       | every pull request | `yarn install --frozen-lockfile`, lint, build. Does not deploy: Vercel builds the web |

A change to a new DynamoDB table needs an infra deploy **before** the api code
that uses it reaches the same environment.

## Environments and secrets

- Two AWS environments: **dev** and **prod** (separate Lambda functions,
  DynamoDB tables and Cognito pools, same AWS account/region `us-west-2`).
- Secrets live in three places, never in git:
  - **GitHub Actions secrets** (repo settings): `AWS_ACCESS_KEY_ID`,
    `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `SLACK_WEBHOOK_URL_DEV`,
    `SLACK_WEBHOOK_URL_PROD`, `ONESIGNAL_APP_ID_DEV`, `ONESIGNAL_APP_ID_PROD`,
    `ONESIGNAL_REST_API_KEY_DEV`, `ONESIGNAL_REST_API_KEY_PROD`.
  - **Vercel project settings** for the web `VITE_*` variables.
  - **Your local `.env` files** (`api/.env`, `web/.env`, `infra/.env`), which are git-ignored.
- If you ever commit a secret by mistake, tell the owner immediately so it can
  be rotated; deleting the commit is not enough.
- Dev data: `infra/scripts/dev_seed/README.md` explains how dev gets a scrubbed
  copy of prod and fixed test users. `docs/shared-dev-data-risk-matrix.md`
  describes the risks of that.

## Your first change (walkthrough)

Example: change a label in the web app.

1. Get the code and a branch:
   ```bash
   git clone <repo-url> sportsmanage
   cd sportsmanage
   git switch develop
   git pull
   git switch -c fix/my-first-change
   ```
2. Set up the web part: `cd web && yarn install` and create `web/.env` (ask the owner).
3. Run it: `yarn dev`, open http://localhost:3031 and find the screen.
4. Edit the file (UI text is in `web/src/locales/langs/{es,en}/common.json`; screens are in
   `web/src/sections/` and `web/src/pages/`). Keep `es` and `en` keys in sync.
5. Check it: `yarn lint` and `yarn build` must pass.
6. Commit and push:
   ```bash
   git status
   git add web/src/locales/langs/es/common.json   # add only the files you changed
   git commit -m "fix(web): rename label X"
   git push -u origin fix/my-first-change
   ```
7. Open a pull request into `develop` on GitHub. Wait for the `Web CI` check to
   go green and for the owner's review. After the merge, check the change on the dev site.

If something goes wrong with git, stop and ask; do not use `--force` or
`git reset --hard` without talking to the owner first.

## More documentation

- `ARCHITECTURE.md` - tenancy model, layers, conventions, "adding a feature" checklist.
- `api/CLAUDE.md`, `web/CLAUDE.md`, `infra/CLAUDE.md` - per-part commands and rules.
- `docs/plans/` - design plans for features (historical and in-progress).
- `docs/MIGRATION.md` - how this monorepo was created from the three old repositories.
