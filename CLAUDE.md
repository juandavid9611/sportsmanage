# CLAUDE.md

Guidance for Claude Code when working anywhere inside the `sportsmanage`
monorepo. It has three parts, each with its own `CLAUDE.md` with run/build
commands and local conventions — read those for tactical details:

- [`api/CLAUDE.md`](./api/CLAUDE.md) — FastAPI backend (AWS Lambda)
- [`web/CLAUDE.md`](./web/CLAUDE.md) — React + Vite SPA (Vercel)
- [`infra/CLAUDE.md`](./infra/CLAUDE.md) — AWS CDK (Python)

For end-to-end architecture and core design concepts spanning all three
parts, see [`ARCHITECTURE.md`](./ARCHITECTURE.md). For setup, branch flow and
how to ship a change, see [`README.md`](./README.md).

## Layout

```
api/     FastAPI backend (Python 3.12), packaged as lambda_function.zip
web/     React 18 + Vite SPA
infra/   AWS CDK stack (reads ../api/lambda_function.zip)
docs/    shared documentation (plans/, risk matrix, MIGRATION.md)
tools/   helper scripts that do not belong to one part
.github/workflows/   api-ci.yml, infra-ci.yml, web-ci.yml (PRs); api-deploy.yml, infra-deploy.yml (deploys)
Makefile             `make help`: api-venv, api-test, web-*, infra-synth, synth-diff
```

## Rules for the monorepo

- Run commands from inside the part you are changing (`cd api`, `cd web`,
  `cd infra`); each part keeps its own venv / `node_modules` / `.env`.
- Path-filtered deploys: a change under `api/**` deploys only the API, under
  `infra/**` only the infra stack, under `web/**` nothing in AWS (Vercel
  builds the web). A change that touches several parts triggers several
  deploy workflows. The three CI checks (`api-ci`, `infra-ci`, `web-ci`) run on EVERY pull request.
- Branches: `develop` deploys the dev environment, `main` deploys prod.
  Work goes through a PR into `develop`, then a release PR `develop` -> `main`.
- A feature that needs infra + api + web (for example a new DynamoDB table)
  should land in one PR when possible, with the infra change deployed first.
- Never commit `.env` files, `lambda_function.zip`, `node_modules`, `.venv`,
  `cdk.out` or any secret value. Refer to secrets by name only.
- Do not fix unrelated problems inside a feature change; open a separate PR.
- `.claude/settings.json` holds this repo's permission guardrails (no `cdk deploy`, no push to `main`/`develop`,
  no force push, no `.env` reads, AWS and `.github/`/`infra/` edits need confirmation). Do not edit or work around
  it unless the owner asks; if a rule blocks something you need, say so instead of trying another form of the command.
- Run `make hooks` once per clone (blocks `.env` commits). `make secrets-scan` scans the history for credentials.

## Working on the API

- No AWS account is needed to change the API: `make api-venv` once, then `make api-test` (moto fakes
  DynamoDB/S3; `api/tests/conftest.py` fakes the AWS env and the Cognito key download). Python 3.12.
- Read [`api/CONTRIBUTING.md`](./api/CONTRIBUTING.md) first: layers, test pattern (`finance_db` fixture), rules
  (tenant isolation, permission checkers, Decimal money, pagination, conditional transactions, backward
  compatibility) and the PR checklist.
- New or changed DynamoDB table: stack in `infra/`, env var + grant, getter in `api/repositories/ddb_session.py`,
  and the table in `api/tests/finance/conftest.py` `TABLES` (checked by `infra/tests/unit/test_api_fixture_sync.py`).
  Verify with `make api-test` and `make infra-synth`. Never run `cdk deploy`: GitHub Actions deploys after merge.
- AWS credentials are only for running the API against real dev data: `docs/dev-aws-access.md`. Never use prod
  names or keys in a local `.env`. A push to `main` is production.
- `api/` and `infra/` changes need the owner's review (`.github/CODEOWNERS`).

## Required Plugins

At conversation start, check if these Claude Code plugins are available
(their skills appear in the system context). If any are missing, tell the
user to install them:

- **superpowers** — structured workflows (planning, TDD, debugging, code review)
- **code-simplifier** — code quality review and simplification
- **frontend-design** — high-quality UI implementation

Install: `/plugin install <name>@claude-plugins-official` then `/reload-plugins`
