# Runbook: participation fold cutover (M-P)

> Historical record: the cleanup release (R5 + C) deleted the tooling this runbook references (`api/migrations/participation_fold/`, `api/migrations/event_migration/`); git history has it.

> Note (2026-11-26): release P2 removed the API's compatibility window (old-wire maps, the two old patch routes, the `legacy event wire served` log); a rollback then reverted P2, then P1, then the W1 web. Since the cleanup release the rollback section is history only: C stripped the maps and the tooling, `reverse_fold` included, was deleted.

This is the cutover of release P1 of `docs/superpowers/plans/2026-11-25-participation-fold-in.md`. It moves every
per-person fact of the club events (sign-ups, attendance, call-ups, stats) from the three maps on the `ClubEvent`
items into one `Participation` row per event and person. Prod writes happen only inside a short freeze that the
owner schedules and announces. Run it on dev first, as a full rehearsal with the write checks, and paste the dev
output (counts, notes, conflict ids, timings; never names) into the P1 PR for the review and the owner.

Who decides: the owner approves the slot, the conflict decisions and any write outside the freeze. The operator
runs the steps, stops at the first unexpected output and tells the owner. A rollback is the owner's call; the
operator proposes it with the evidence.

## What users notice

During the freeze (steps 4 to 10, about 15 to 20 minutes) every RSVP, attendance, stat, call-up and event edit
answers "Mantenimiento: los eventos no se pueden editar por unos minutos." Reads keep working.

Between step 6 (P1 is live) and the end of step 7 (the fold) the old web reads its people from rows that are not
folded yet: event lists and details show nobody signed up, and matches show no call-up. Attendance, stats,
analytics, the votation preview, the public overview and the insights stay right. Run steps 6 and 7 back to back to
keep this to a minute or two. The freeze notice says so, for example: "Entre las 22:00 y las 22:20 no se pueden
editar eventos, asistencias ni convocatorias. Durante unos minutos las listas de confirmados y las convocatorias
pueden verse vacías; nada se pierde."

After the cutover the documented changes are: "Convocado" follows attendance on the server for a rostered player
(no coach screen needs to open), a match counts as "registrada" only after a coach saves the call-up, and the
public overview shows its real numbers (commit 7ce26ae fixes its event projection; before it, the overview could
be empty). Nothing else changes on screen.

## Before the day

1. P0 is done: the owner reviewed `conflicts.md` and `decisions.json` holds a decision for every pair (default: the
   attendance value, "booker", for all 24 known pairs).
2. P1 is reviewed and ready on its branch, not merged. No `infra/**` change is merged or deployed from step 4 to
   step 10: a `cdk deploy` rewrites the Lambda env and drops `EVENT_WRITES`.
3. Two checkouts. The main checkout `/Users/juan.arevalo/repos/sportsmanage` on the P1 commit runs the fold
   scripts. A PRE-P1 checkout runs the "before" reads: on prod it is `main` as deployed, on dev it is `develop`
   before the merge. Create it once:

       git -C /Users/juan.arevalo/repos/sportsmanage worktree add ~/sportsmanage-pre-p1 origin/main

   (for dev use `origin/develop`). The P1 `usage_report.py` counts sign-ups from rows that exist only after the
   fold, so the "before" usage report MUST come from this pre-P1 checkout.
4. The shell of both checkouts has the AWS profile of the environment and the table names of the API Lambda
   exported. For prod (dev: `jmanage-api-dev`; its tables have `-dev-` in the name):

       export FN=jmanage-api-prod ENV=prod
       eval "$(aws lambda get-function-configuration --function-name $FN --query Environment.Variables --output json \
         | python3 -c 'import json,sys; v=json.load(sys.stdin); print("\n".join(f"export {k}={v[k]}" for k in v if k.endswith("_TABLE_NAME")))')"

   This only reads and exports names; if the read fails nothing is exported and every script stops (exit 2) on the
   missing names. Every script prints its table names first and stops (exit 2) on a dev/prod mix or a mismatch
   with `--env`.
5. An admin id token for the HTTP checks: log in to the app, copy a fresh `.idToken` and `export SM_ID_TOKEN=...`
   (a leading "Bearer " is fine). It is never printed; an expired token is refused, so take a fresh one at step 9.
   Also note the API base URL, the account id and the workspace ids (`WS=ws1,ws2`).

## The steps

Run from `/Users/juan.arevalo/repos/sportsmanage/api` unless a step says the pre-P1 checkout. `OUT` is the export
folder of the day, for example `OUT=~/sportsmanage-exports/prod-20261201T2200`; it holds personal data and stays
outside the repo (0700 folder, 0600 files). The Lambda env map holds secrets: it is changed only through
`lambda_env.py` (steps 4 and 10), which never writes it to disk. Set `VMONTH` (the `YYYY-MM` of the votation
previews, for example `VMONTH=2026-11`) once and pass `--month $VMONTH` to EVERY `verify_fold.py` run: the default is
the current UTC month, and a 22:00 Bogota slot is already the next day in UTC, so a cutover near a month end would
otherwise compare two different months (verify refuses that). Set the month of the usage report once, with the exact
Spanish month name the report uses in its file names, for example `MONTH=10 MES=octubre YEAR=2026`. If that month's
report is tracked in git (today only `abril_2026`), run `git checkout -- migrations/` in that checkout afterwards.

0. Save the current code and env for a rollback (writes allowed):

       mkdir -m 700 -p $OUT
       curl -s -o $OUT/lambda-before.zip "$(aws lambda get-function --function-name $FN --query Code.Location --output text)"
       chmod 600 $OUT/lambda-before.zip
       aws lambda get-function-configuration --function-name $FN --query Environment.Variables.EVENT_WRITES

       unzip -tq $OUT/lambda-before.zip

   Expected: a zip of a few MB that `unzip -tq` reports as without errors (an expired download URL or a failed
   read gives an empty or broken file: stop and download it again), and `null` (or `"on"`) for `EVENT_WRITES`.

1. Export and back up the four tables:

       .venv/bin/python -m migrations.participation_fold.export_tables --env $ENV --out $OUT

   Expected: the four table names, one line per table with its item count and the ARN of its on-demand backup, and
   "Export written to $OUT/<env>-<timestamp>" (four `<table>.jsonl.gz` files and `manifest.json`). Exit 0. Exit 3
   means point-in-time recovery is off on a table: stop.

2. Snapshot the screens and count the invoice users with the PRE-P1 code (writes allowed). The snapshot only
   calls the live API, which still runs the old code, so it runs from the main checkout. The usage report reads
   the tables directly, so it MUST run from the pre-P1 checkout (same exported names):

       cd /Users/juan.arevalo/repos/sportsmanage/api
       .venv/bin/python -m migrations.participation_fold.verify_fold --base-url <API URL> --account <account id> \
         --workspaces $WS --month $VMONTH --snapshot $OUT/before.json
       cd ~/sportsmanage-pre-p1/api
       /Users/juan.arevalo/repos/sportsmanage/api/.venv/bin/python migrations/usage_report.py --month $MONTH --year $YEAR
       mv migrations/usage_report_${MES}_${YEAR}.log $OUT/before-usage.log
       mv migrations/reporte_vittoria_${MES}_${YEAR}.html $OUT/before-invoice.html
       cd /Users/juan.arevalo/repos/sportsmanage/api   # back to the main checkout for step 3

   Expected: "read statuses: 200: N" (the participations reads answer 404 on the old code; that is listed as NOT
   200 and is fine) and "snapshot of N reads written". The usage report prints its four sections.

3. Dry run with the decisions, and compare with the P0 report:

       .venv/bin/python -m migrations.participation_fold.fold_participation --env $ENV \
         --decisions $OUT/decisions.json --report $OUT/dry1

   (copy the reviewed `decisions.json` from the P0 folder into `$OUT` first). Expected: counts close to P0 (about
   279 events and 5.1k rows on prod; about 24 conflict pairs; `deletes_lineup_row` about 231), no line "conflict
   pairs without a decision". A NEW conflict pair goes to the owner now; record the decision in `decisions.json`
   and rerun into a new folder. Check the notes too: `non_dict_booker` must be 0, or each listed id acknowledged by
   the owner (the fold drops such an entry); `name_mismatch` ids are expected (the attendance name wins);
   `lineup_row_drift` must be 0, or each listed row acknowledged by the owner (a `lineup#` row whose content differs
   from its lineup map entry holds data the fold deletes with the row; it stays only in the step 1 export);
   `attendance_id_mismatch` lists attendance entries whose `id` is not their user id: the owner acknowledges them
   (the old web's attendance grid keys players by that id, the compat wire renders the user id; verify ignores the
   `id` of exactly these entries).

4. Freeze. `lambda_env.py` merges `EVENT_WRITES=frozen` into the WHOLE env map: it reads the configuration and
   its RevisionId, refuses when the map is missing or lacks a table-name variable (exit 2, nothing written: wrong
   profile, region or expired session), writes the merged map conditioned on the RevisionId, waits, and reads it
   back. It prints counts and AWS error codes only. Never hand-build the map with a shell substitution: a failed
   read would send an empty map and wipe every variable.

       .venv/bin/python -m migrations.participation_fold.lambda_env --function $FN --freeze

   Expected: "<fn>: N variables, EVENT_WRITES=None" (or `'on'` when step 0 showed "on") then "done: N or N+1
   variables, EVENT_WRITES='frozen'", exit 0. The exit code decides what happens next, and the env is never
   changed any other way:
   - exit 2: nothing was written: refused before the update, a failure before anything was sent (reading the
     configuration, no region), or AWS rejected the update itself (InvalidParameterValue, AccessDenied,
     Validation, NotFound). Fix the cause (AWS session, profile, region) and run it again.
   - exit 1 (the map read back differs), 6 (the update may have landed: a timeout or connection error, a
     PreconditionFailed or ResourceConflict after a retry, throttling or another error on the update, or waiting
     or reading back failed, or the last update Failed), 7 (unexpected) or a traceback: the env MAY BE WRITTEN. Do NOT rerun (a rerun could read a
     damaged map, see EVENT_WRITES as wanted and say "Nothing to change"). Stop and tell the owner with the
     variable names it printed. Restoring the env is the owner's call: an infra deploy (`infra-deploy.yml`, a
     `cdk deploy` of the stack) rewrites the whole map from the stack; compare the variables in the console first.
   Confirm in the app (or with curl) that an RSVP answers 503 with the "Mantenimiento" message.

5. Wait 3 minutes (old containers drain; the Lambda timeout is 120 s). Then the frozen dry run:

       .venv/bin/python -m migrations.participation_fold.fold_participation --env $ENV \
         --decisions $OUT/decisions.json --report $OUT/dry2

   Note the printed `digest=<P>`. Expected: the same counts as step 3 (only writes made before the freeze can
   differ), no pair without a decision, and the same `non_dict_booker` check as step 3. `$OUT/dry2/plan.json` is
   the list of documented differences for step 9; the same `lineup_row_drift` and `attendance_id_mismatch` checks
   as step 3.

6. Release P1 (code only, the env is kept). First confirm the merge has no `infra/` change
   (`git diff --stat origin/main...feat/participation-fold-p1 -- infra` prints nothing): an infra push runs
   `cdk deploy`, which rewrites the env map and drops `EVENT_WRITES` in the middle of the freeze. Prod: merge the P1
   branch to `main` with `git merge --no-ff` (a merge commit, so a rollback can `git revert -m 1` it; merging P1
   again after such a revert needs a revert of the revert) and push (`api-deploy.yml` runs
   `update-function-code`); dev: the same to `develop`. Watch the Action
   finish, then confirm:
   `GET /events/<id>/participations?workspace_id=<ws>` answers 200 and a participation PATCH answers 503. Go to
   step 7 at once (see "What users notice").

7. The fold:

       .venv/bin/python -m migrations.participation_fold.fold_participation --env $ENV \
         --decisions $OUT/decisions.json --execute --function $FN --expect-digest <P> --i-have-owner-ok

   Write down the time just before starting it (`date -u +%Y-%m-%dT%H:%M:%SZ`, the "step 7 start" of the
   rollback). Expected: the dry-run output, then "written: N rows updated or created, M events (lineup_saved_at,
   or rollback marks removed), K rows deleted" (M counts the events that get `lineup_saved_at`; on a re-fold after a
   rollback it also counts the events whose rollback marks are removed, listed by the dry run's event writes) and the last line `done digest=<P>`, in under a minute. Refusals: exit 2 without
   `--i-have-owner-ok`, exit 4 (the Lambda is not frozen or
   another function was given), exit 2 (that Lambda serves other tables), exit 5 (a pair has no decision), exit 1
   "the plan changed since the dry run" (something wrote between steps 5 and 7: run step 5 again, look at what
   changed, use the new digest). Exit 1 with "INCOMPLETE" lists writes that did not apply: stay frozen, run step 5
   again (it plans only what is left) and step 7 with its digest; a rerun after a complete run writes 0.

8. Reconcile:

       .venv/bin/python -m migrations.participation_fold.reconcile_fold --env $ENV --decisions $OUT/decisions.json

   Expected: every list at 0 (also `lineup_saved_at`, the events whose call-up date the fold did not write) and
   "No drift.", exit 0. Run it without `--since` here: only then is a missing row drift, and only then is a
   `lineup_saved_at` write the fold missed always drift (with `--since`, an event any app edit touched since then is
   listed apart as `app_written_events`).

9. Verify (fresh `SM_ID_TOKEN`), then count the invoice users with the P1 code:

       .venv/bin/python -m migrations.participation_fold.verify_fold --base-url <API URL> --account <account id> \
         --workspaces $WS --month $VMONTH --compare $OUT/before.json --plan $OUT/dry2/plan.json \
         --accept-public-overview-change
       .venv/bin/python migrations/usage_report.py --month $MONTH --year $YEAR
       mv migrations/usage_report_${MES}_${YEAR}.log $OUT/after-usage.log
       mv migrations/reporte_vittoria_${MES}_${YEAR}.html $OUT/after-invoice.html
       diff $OUT/before-usage.log $OUT/after-usage.log

   Expected: "No differences." and exit 0. `--accept-public-overview-change` skips the public overview, which
   7ce26ae fixes, so its numbers (also its attendance %) are checked only by the owner's eye at step 11. Any other
   DIFF line, a "read only before/after" line or a FAIL read (any non-200 read except the public overview and the
   participations route) is a stop: fix forward while frozen, or roll back. The usage diff must show the same event
   and user counts; besides the generation time, only the name lines of the dry run's `name_mismatch` users may
   differ (the attendance name wins). The write checks need writes, so they run after step 10 (step 11).

10. Unfreeze. First record T_unfreeze, with a margin: take the time BEFORE the env change and subtract one minute,
    so no app write can carry a stamp before it. Then remove `EVENT_WRITES` with the same checked merge:

        date -u -v-1M +%Y-%m-%dT%H:%M:%SZ   # T_unfreeze (macOS; on Linux: date -u -d '-1 minute' ...)
        .venv/bin/python -m migrations.participation_fold.lambda_env --function $FN --unfreeze

    Expected: "done: N variables, EVENT_WRITES=None", exit 0, and an RSVP works again. Exit codes as in step 4:
    exit 2 = nothing written, fix and rerun; exit 1, 6, 7 or a traceback = the env may be written, do NOT rerun,
    stop and tell the owner.

11. On dev first, the write checks in the test workspace (prod only with the owner's OK: `--env prod
    --i-have-owner-ok`):

        .venv/bin/python -m migrations.participation_fold.verify_fold --base-url <dev API URL> --account <account id> \
          --write-checks --env dev --workspace <test workspace>

    Expected: every line "ok" and exit 0. Then the owner's spot check, in the app (the old web, through the old
    wire): one RSVP yes and no, one attendance toggle, one stat edit, one call-up save, and a look at the public
    page and the insights. Then:

        .venv/bin/python -m migrations.participation_fold.verify_fold --base-url <API URL> --account <account id> \
          --workspaces $WS --month $VMONTH --compare $OUT/before.json --plan $OUT/dry2/plan.json \
          --accept-public-overview-change
        .venv/bin/python -m migrations.participation_fold.reconcile_fold --env $ENV --decisions $OUT/decisions.json \
          --since <T_unfreeze>

    Expected: the compare shows only the owner's own edits; the reconcile lists them as `app_written` (and a
    withdrawal as `gone_since`), "No drift.", exit 0. With `--since` the reconcile cannot tell a withdrawal from a
    lost row (both are `gone_since`): the step 8 run is the one that proves no row was lost.

    Then clean up: `$OUT` keeps the exports, the reports, `decisions.json`, `before.json` and `lambda-before.zip`
    (the rollback needs them until C). Delete it all after C + 30 days, as the plan says. No env map was written
    to disk.

12. Release W1 (the web): it reads the people only from `participations`. (Until P2 the API also served the old
    wire to calls without `include=participations` and logged them; P2 removed both, so that log no longer exists.)

## Rollback

The owner decides; the operator proposes it with the evidence. In both paths below, the API releases stay on
`main` (or `develop`) after the Lambda is rolled back, so the next push touching `api/**` would deploy them again
onto data in the old layout. Revert them on that branch as part of the rollback, newest first: P2 (its merge with
`git revert -m 1 <P2 merge commit>`, or its commits newest first if it landed without a merge), THEN the P1 merge
(`git revert -m 1 <P1 merge commit>`); reverting P1 alone conflicts with P2 on top of it. Push once both reverts
are in (the push redeploys the pre-P1 code); nobody pushes to that branch until then.

The web must go back too: the pre-P1 API serves no `participations`, so W1 would show every event without people.
Revert the W1 release of the web (Vercel redeploys the pre-W1 bundle, which reads the old maps) right after the
API is back on the pre-P1 code.

Before step 10 (still frozen), the users wrote nothing:

1. Old code: `aws lambda update-function-code --function-name $FN --zip-file fileb://$OUT/lambda-before.zip`, then
   `aws lambda wait function-updated --function-name $FN`; then revert P2 and P1 and the W1 web (above). The
   reverts alone also work (their push redeploys the old code); the zip is the faster path. The zip swap keeps the
   Lambda env, so `EVENT_WRITES=frozen` stays.
2. If step 7 ran, restore the old row layout without touching the maps (they never changed). Dry run first, then
   execute:

       .venv/bin/python -m migrations.participation_fold.reverse_fold --env $ENV --since <step 7 start> --rows-only \
         --decisions $OUT/decisions.json --i-have-owner-ok
       .venv/bin/python -m migrations.participation_fold.reverse_fold --env $ENV --since <step 7 start> --rows-only \
         --decisions $OUT/decisions.json --i-have-owner-ok --execute --function $FN

   Expected: "people written back into the maps: 0", `lineup_without_match_id: 0`, `app_written_rows: 0`, the
   `lineup#` rows to put, the sign-up-only and guest rows to delete, then "done". `--rows-only` refuses (exit 1,
   nothing written) when a row is neither its fold target nor its old-layout row, or a fold target's row is gone
   (listed `<id> (gone)`): an app write or delete it would undo from the frozen maps. Before the unfreeze that means
   something wrote during the freeze, or (for `(gone)` rows after a step 7 that ended INCOMPLETE) a create the fold
   never wrote: stop and show the owner (`--discard-app-writes` goes ahead, owner OK only). After the unfreeze never use `--rows-only`. A rerun
   writes nothing; run the dry run once more and check it lists nothing to write.
3. Unfreeze (step 10).

The maps and every attendance row come back as the old code had them. What the rollback cannot give back are the
rows the fold deleted because the maps do not hold them (`orphan_row`, `stale_row` of the dry run): only the step 1
export has them. A drifted attendance row (`booker_row_drift`) comes back as its map says (the maps win), and the
old `lineup#` rows are rebuilt in the old mirror's full shape.

After step 10, prefer a fix forward. If the owner decides to roll back: freeze (step 4), wait 3 minutes, then put
the old code back BEFORE the execute (rollback step 1: the zip swap, then the reverts of P2, P1 and W1). The P2 API
no longer drops `lineup#` rows on read, so with it live every read during the execute would show the rebuilt
`lineup#` rows as extra people; the pre-P1 code reads the maps (frozen, so at worst a few minutes stale until the
execute writes the app's changes back). Then the dry run:

    .venv/bin/python -m migrations.participation_fold.reverse_fold --env $ENV --since <T_unfreeze> \
      --decisions $OUT/decisions.json --i-have-owner-ok

It lists the people the app changed (written back into the maps), then the old-layout rows. Stop and show the
owner before executing when any of these lists is not empty: `changed_before_since` (a row changed before
T_unfreeze: written back, but nothing should have written then), `call_up_not_restored` (a call-up made after the
unfreeze on a match without a saved call-up: the old web will not show it) and `lineup_without_match_id` (a call-up
on an event without a legacy match id: no `lineup#` rows can be rebuilt). Then execute with `--execute --function
$FN`. After it, run the dry run again: it must list nothing to write ("events to write: 0", "old-layout rows to
put: 0", "rows to delete: 0"). Check the old code is live (step 1 above, done before the execute) and
unfreeze. PITR (35 days) and the step 1 backups cover the rest.

If that execute (or the `--rows-only` one of the frozen path) does not finish (exit 1), stay frozen and do NOT
unfreeze until it is finished: the API would serve half-rebuilt rows (old attendance rows without sign-ups, so
sign-ups vanish on screen) and its writes would land on rows the rerun rebuilds. Rerun the SAME command with the
SAME `--since`; never switch modes. Another `--since` is refused (exit 2, nothing written: the events carry the
mark of the first run), and a rerun that finds rows written after the first run (`app_written_after_partial`)
refuses (exit 1) unless the owner accepts discarding them (`--discard-app-writes`). The only other way back from a
half-done rollback is to finish the fold again (steps 5 to 9, which also clear the marks; until they are cleared
the reconcile lists those events as `marks_removed`). The run writes every event first (its maps and the mark
`participation_reversed_since`, with `participation_reversed_at` = the laptop's clock at that run) and stops before
any row when an event write fails ("STOPPED before the rows"). A rerun's own row puts are not app writes (they equal
the old layout); a row the API wrote, or an attendance row it deleted (`<id> (gone)`), after the first run is
listed as `app_written_after_partial`. The laptop and the Lambda clocks can differ by a few seconds, so an API write
in those seconds around the first run could be missed; the freeze is what rules that case out (the API cannot
write while frozen), which is why a half-done rollback is never unfrozen.
On the rerun a marked event's maps are final: only its rows are finished from them (`maps_final` lists those
events), so a half-done run cannot read its own old-layout rows as app changes and drop a person or a call-up from
the maps, which by then are the only copy.

If a script damages data: restore the step 1 backup or PITR into a NEW table, compare, and copy back only the
affected items, with the owner's OK.
