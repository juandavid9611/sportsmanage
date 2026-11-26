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

## Retired term: tour

The club's events used to be three records: a calendar event (`Calendar`), its "tour" (`Tour`: bookers, results,
images, details) and, for a competition match, a club match (`ClubMatch`), plus a derived `Event` read model.
They are now ONE canonical **Event** (table `ClubEvent`, API `/events`), and the word "tour" is retired. It never
meant a trip: it was the template's name for an event's detail page. Plan: `docs/superpowers/plans/2026-11-25-remove-tour-term.md`.

### Decision log (short)

| # | Decision |
|---|---|
| D1 | The term is **Event**: `Event*` in the API, `clubEvent` / `ClubEvent` / `club-event` in the web (JS already uses `event` for DOM and calendar events). |
| D2 | A new table `ClubEvent` (not the old derived `Event` table; never a logical-id rename). |
| D3, D4 | Ids are frozen at the migration (old tour id, else `cal_<calendar id>`, else `cm_<match id>`); the legacy calendar and match ids keep resolving through `calendar_index` / `match_index`. |
| D5 | No dual-write: exports, backups, PITR, a short write freeze (`EVENT_WRITES=frozen`), a create-only copy with a digest-guarded refresh, reconcile and HTTP verification. |
| D6, D8 | `/events` is the only API since R4; the old `/calendar`, `/tours` and club match routes were legacy adapters during R2-R3 and were removed in R4; linking a calendar event to a match is gone. |
| D7 | `/events` speaks snake_case; `tourGuides` became `staff`. |
| D9 | The guided-tour onboarding (walktour: `tour_preferences`, `markTourSeen`, `tour_invoice_*` ...) is a different meaning and is NOT renamed. |
| D10 | Historical docs keep the old term. |
| D14 | A training's title is always generated ("Entrenamiento <Weekday> <d> de <Month> de <yyyy> - <h:mm AM/PM>", Bogota), never typed; the migration moves a non-generic typed title into an empty description. |
| D15 | Categories are exactly match, training, friendly, other (Partido, Entrenamiento, Amistoso, Otro); a friendly is a match for every reader; `money` is gone (mapped to other); migrated matches titled "amistoso" become friendlies. |
| D11, D12, D13 | Dates are ISO UTC (the removed legacy routes rendered epoch ms); when the old records disagreed, the calendar wins for scheduling (training titles change on screen); new image uploads go under `events/`, old keys stay. |

### What may still say it, and until when

| Until | Paths |
|---|---|
| R4 (done 2026-11-25) | nothing left: the API adapters (`/calendar`, `/tours`, club match routes), their tests and golden fixtures, the web redirects of the old `/dashboard/tour/*` pages (`routes/legacy-paths.js`; old links now land on the not-found page) and `ic-tour.svg` are deleted |
| R5 (cleanup release, old tables dropped) | nothing left: `api/migrations/event_migration/**`, its tests and fixtures, `api/migrations/archive/**`, `api/tests/test_no_old_tables.py`, the old-table lines of `api/tests/finance/conftest.py`, the `Tour`, `Calendar`, `ClubMatch` and `Event` constructs of the stack (env vars, grants, outputs; CloudFormation orphans the tables, RETAIN) and the old entries of the dev-seed copy and scrub are deleted |
| forever | historical docs (`docs/superpowers/**`, `docs/plans/**`, `api/docs/**`), this section, `web/src/components/walktour/**`, the guided-tour family (D9), `api/tests/test_no_tour_term.py`, `api/tests/test_no_retired_switches.py` (it names the old env vars it guards), `web/src/utils/no-tour-term.test.js` |

`api/tests/test_no_tour_term.py` enforces this for the API on every test run: it greps every tracked API file with
`(?i)(?<!walk)(?<!pho)tour(?!nament)` (so `tournament`, `walktour` and `photoUrl` do not count), skips the
guided-tour stoplist and fails on any other hit outside the allowlist above. Shrink the allowlist at each release.
`web/src/utils/no-tour-term.test.js` (`node --test`) does the same for the tracked files of `web/src` (names and
content; allowlist since R4: `components/walktour/**` and itself; the guided-tour stoplist lines are skipped).

## Retired term: booker(s)

"Booker" was the travel template's word for a person signed up to a tour. On a club event it held the attendance
record and the stats of a user (the event's `bookers` map), next to the sign-up list (`participants`) and the
call-up (`lineup`). The participation fold-in makes **Participation** the single stored copy of those facts (one
row per event and person) and retires the word: code and wire say `participation(s)`, `attendance`, `call-up` /
`lineup` and `rsvp`; the UI says "Asistencia y estadísticas", "Confirmados", "Convocados sin cuenta", "Titular" /
"Suplente". Plan: `docs/superpowers/plans/2026-11-25-participation-fold-in.md` (decisions D1 to D11; D9 is the
naming one).

### What may still say it, and until when

| Until | Paths |
|---|---|
| until removed | the stored attribute name `bookers`: the one `RETIRED_ATTRIBUTES` line of `api/core/events.py` (it keeps any leftover map off the wire and out of the bodies; the guard allows that line only) |
| C (cleanup release, 2026-11-26) | nothing left in the code: a one-off script stripped the maps from the stored `ClubEvent` items and `calendar_event_id` from the rows, and was deleted afterwards (kept on the unmerged branch `feat/strip-event-maps`); `api/migrations/participation_fold/**`, `api/migrations/event_migration/**`, their tests in `api/tests/migrations/` and `api/tests/fixtures/event_migration/**` are deleted (git history keeps them); the dev seed copies Participation rows and removes any leftover people map from a copied event (its `scrub.py` names the three stored attributes for that) |
| forever | historical docs (`docs/superpowers/**`, `docs/plans/**`, `api/docs/**`, `docs/runbooks/**`), this section, the guard itself |

P2 removed the compatibility window (`api/api/events_compat.py`, `api/core/participation_compat.py`, their tests and
golden fixtures, the old patch body schemas, the old-name wrappers of `EventService`) and renamed every other API
leftover; W1 had already renamed the web files and keys. Since P2, `api/tests/test_no_booker_term.py` (a copy of
`test_no_tour_term.py` with `(?i)booker`; references to the guard by its file name are skipped) and the web grep
fail on any hit outside this allowlist. Shrink it at each release.
