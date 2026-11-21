# Convenience commands for the SportsManage monorepo. Run `make help`.
# Nothing here needs AWS credentials. Run from the repo root.

.DEFAULT_GOAL := help
PYTHON ?= python3.12

.PHONY: help api-venv api-test web-install web-dev web-lint web-build infra-venv infra-synth synth-diff hooks secrets-scan

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-14s %s\n", $$1, $$2}'

api-venv: ## Create api/.venv with the API runtime + test dependencies
	cd api && $(PYTHON) -m venv .venv
	cd api && .venv/bin/pip install -r requirements-dev.txt

api-test: ## Run the API test suite (no AWS needed; creates api/.venv if missing)
	@test -x api/.venv/bin/python || $(MAKE) api-venv
	cd api && .venv/bin/python -m pytest tests -q

# web uses yarn (web/yarn.lock is the maintained lockfile; package-lock.json is stale).
web-install: ## Install web dependencies (yarn, frozen lockfile)
	cd web && yarn install --frozen-lockfile

web-dev: ## Start the web dev server on http://localhost:3031 (needs web/.env)
	cd web && yarn dev

web-lint: ## ESLint on the web
	cd web && yarn lint

web-build: ## Production build of the web
	cd web && yarn build

# infra: synth needs no credentials. The stack reads these env vars at synth time (dummies are fine)
# and loads the Lambda code from api/lambda_function.zip (any file works for a synth; this target
# creates a throwaway dummy one when the real zip is absent and removes it afterwards).
#   SLACK_WEBHOOK_URL_DEV  ONESIGNAL_APP_ID_DEV  ONESIGNAL_REST_API_KEY_DEV
# Never run `cdk deploy` yourself: GitHub Actions deploys after merge.
infra-venv: ## Create infra/.venv with the CDK libraries
	cd infra && $(PYTHON) -m venv .venv
	cd infra && .venv/bin/pip install -r requirements.txt

infra-synth: ## Offline synth of the dev and prod stacks (dummy env vars, dummy lambda zip, no AWS)
	@test -x infra/.venv/bin/python || $(MAKE) infra-venv
	infra/.venv/bin/python tools/synth_diff.py --head .

synth-diff: ## Compare HEAD against a base checkout: make synth-diff BASE=/path/to/other/checkout
	@test -n "$(BASE)" || (echo "usage: make synth-diff BASE=/path/to/base/checkout" && exit 2)
	infra/.venv/bin/python tools/synth_diff.py --base $(BASE) --head .

# Secrets: CI scans every pull request (.github/workflows/secret-scan.yml). Same tool, same pinned image.
hooks: ## Enable the pre-commit guard for this clone (blocks .env files, runs gitleaks if installed)
	git config core.hooksPath .githooks
	@echo "pre-commit guard enabled (.githooks/pre-commit)"

secrets-scan: ## Scan the whole git history for committed secrets (needs Docker; known old findings are in .gitleaksignore)
	docker run --rm -v "$(CURDIR):/repo:ro" zricethezav/gitleaks:v8.24.2 detect --source /repo --redact=100 --no-banner
