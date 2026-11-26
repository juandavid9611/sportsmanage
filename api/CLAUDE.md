# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
source .venv/bin/activate
python app.py                  # Run locally on port 8085 (uvicorn, hot reload)
make api-test                  # (repo root) run the tests, no AWS needed; see CONTRIBUTING.md

# Package for Lambda deployment (requires Docker)
./package_for_lambda.sh        # Produces lambda_function.zip
```

## Architecture

FastAPI 0.115+ backend deployed as AWS Lambda via the Mangum adapter (`handler = Mangum(app)`). Python 3.12. Data stored in DynamoDB (one table per entity). Files in S3.

### Layered structure

```
api/           → FastAPI routers; one file per domain (events, users, payments, …)
api/schemas/   → Pydantic request/response models
services/      → Business logic — no HTTP, no DB access
repositories/  → DynamoDB + S3 only; one file per entity
di.py          → Manual dependency injection; all service/repo wiring lives here
core/          → Cross-cutting: logging, error handlers, request context, camelCase aliasing
migrations/    → One-off data migration scripts (run manually)
```

When adding a new domain: create the router in `api/`, schemas in `api/schemas/`, service in `services/`, repo in `repositories/`, and wire them together in `di.py`.

### Dependency injection

`di.py` contains factory functions (`get_*_service()`) used as FastAPI `Depends()` arguments. All construction of services and repos is done here — routers never instantiate repos directly.

### Auth & permissions (`auth.py`)

- `get_current_user` — validates Cognito JWT, returns claims
- `get_user_accounts` — looks up account memberships from DynamoDB (not JWT claims, to avoid staleness)
- `get_account_id` — resolves account from `X-Account-Id` header or `account_id` query param
- `PermissionChecker(["admin"])` — account-level role guard, used as a `Depends()`
- `WorkspacePermissionChecker(["admin"])` — workspace-level role guard

### Club events

One canonical `Event` per club event (training, match, other) in the `ClubEvent` table: rules in `core/events.py`,
storage in `repositories/event_repo_ddb.py` (`EventRepo`, `resolve` also accepts legacy calendar and match ids),
reads and writes in `services/event_service.py` (`EventService`), routes in `api/events.py` (`/events`, snake_case).
- Every event write checks `EventWrites` (`EVENT_WRITES=frozen` answers 503 during the migration freeze).
- The per-person facts of an event (sign-up, attendance, call-up, stats) are `Participation` rows, one per event
  and person (`core/participation.py` rules, `services/participation_service.py`, `repositories/participation_repo_ddb.py`):
  `GET /events/{id}/participations`, `PATCH /events/{id}/participations/{person_id}`; every event view (list and
  item) carries `participations` and `participation_summary` (`include=participations` is accepted and redundant).
  The readers (users analytics, votation, public overview, insights) count only attendance records
  (`core.participation.is_attendance_record`). The old per-person wire (event maps, `{name, value}` patch routes,
  the lineup `status` alias) was removed in P2 of `docs/superpowers/plans/2026-11-25-participation-fold-in.md`.
- The old calendar, details and club-match routes were removed in R4: `/events` is the only event API (old ids
  still resolve through `EventRepo.resolve`).
- `migrations/event_migration/` is the one-off copy into `ClubEvent` and its tooling (deleted in R5).
- `migrations/participation_fold/` folds the frozen event maps into the rows and holds the cutover tooling:
  `export_tables.py`, `fold_participation.py` (dry run; `--execute` only while `EVENT_WRITES=frozen`),
  `reconcile_fold.py`, `verify_fold.py`, `reverse_fold.py`, `lambda_env.py` (checked freeze/unfreeze). Runbook: `docs/runbooks/participation-fold-cutover.md`.
  `strip_event_maps.py` (release C) strips the frozen maps from `ClubEvent` and `calendar_event_id` from the rows.
  Never touch prod tables outside the owner's freeze; exports and reports go to `~/sportsmanage-exports/`.
- Guards: `tests/test_no_old_tables.py` (no code reads the retired tables or their switches),
  `tests/test_no_tour_term.py` and `tests/test_no_booker_term.py` (the retired terms stay out of the code;
  allowlists and history in `docs/NAMING.md`).

### API response format

Pydantic models use camelCase aliases via `camel_alias` from `core/casing.py` so the API speaks camelCase to the frontend while Python code stays snake_case internally.

## Env vars (`.env`)

DynamoDB table names and Cognito pool IDs are injected by CDK at deploy time as Lambda environment variables. For local development, set them manually in `.env`.
