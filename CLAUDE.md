# CLAUDE.md

Guidance for Claude Code when working anywhere inside the `jmanage`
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
.github/workflows/   api-deploy.yml, infra-deploy.yml, web-ci.yml
```

## Rules for the monorepo

- Run commands from inside the part you are changing (`cd api`, `cd web`,
  `cd infra`); each part keeps its own venv / `node_modules` / `.env`.
- Path-filtered CI: a change under `api/**` deploys only the API, under
  `infra/**` only the infra stack, under `web/**` runs lint + build (Vercel
  deploys the web). A change that touches several parts triggers several
  workflows.
- Branches: `develop` deploys the dev environment, `main` deploys prod.
  Work goes through a PR into `develop`, then a release PR `develop` -> `main`.
- A feature that needs infra + api + web (for example a new DynamoDB table)
  should land in one PR when possible, with the infra change deployed first.
- Never commit `.env` files, `lambda_function.zip`, `node_modules`, `.venv`,
  `cdk.out` or any secret value. Refer to secrets by name only.
- Do not fix unrelated problems inside a feature change; open a separate PR.

## Required Plugins

At conversation start, check if these Claude Code plugins are available
(their skills appear in the system context). If any are missing, tell the
user to install them:

- **superpowers** — structured workflows (planning, TDD, debugging, code review)
- **code-simplifier** — code quality review and simplification
- **frontend-design** — high-quality UI implementation

Install: `/plugin install <name>@claude-plugins-official` then `/reload-plugins`
