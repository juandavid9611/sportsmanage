# Migration to the monorepo (owner checklist)

Audience: the repository owner. This lists what only the owner can do. The
monorepo was prepared locally (history of `main` and `develop` of the three
repos imported with `git-filter-repo`, files moved under `api/`, `web/`,
`infra/`, workflows rewritten). **Nothing has been pushed or created on GitHub.**

Branches `feat/*`, `fix/*`, etc. of the old repos were deliberately NOT imported
(in particular `jmanage-web` `feat/finanzas-club`, which holds real financial data).

## Manual steps, in order

1. **Create the PRIVATE GitHub repository** (for example `juandavid9611/sportsmanage`). The three
   current repos are PUBLIC; the new one must be private. Do not add a README/license on creation.
2. **Push `main` and `develop`** from the staging folder (`git remote add origin <ssh-url>`; use the
   `github-personal` SSH host alias). Push only these two branches, no tags needed.
   Set `develop` as default branch if that matches your flow.
3. **Add the Actions secrets** (Settings > Secrets and variables > Actions). Names only; copy the values
   from the old repos' secrets / your password manager. Secrets are per repository and do NOT carry over:
   - `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`
   - `SLACK_WEBHOOK_URL_DEV`, `SLACK_WEBHOOK_URL_PROD`
   - `ONESIGNAL_APP_ID_DEV`, `ONESIGNAL_APP_ID_PROD`
   - `ONESIGNAL_REST_API_KEY_DEV`, `ONESIGNAL_REST_API_KEY_PROD`
   - `GH_PAT` is **no longer needed** (it was only used to check out `jmanage-api` from `jmanage-infra`).
   The AWS IAM user behind the keys is not tied to a repo, so it keeps working; only the GitHub copy of
   the keys has to be re-entered.
4. **Vercel**: in the existing `jmanage-web` project, Settings > Git: connect the new repo; Settings >
   General > **Root Directory = `web`**. Add an **Ignored Build Step** so commits that only touch `api/` or
   `infra/` do not rebuild the web, for example:
   `git diff --quiet HEAD^ HEAD -- .` (exit 0 = nothing changed under `web/` = skip the build; Vercel runs
   it from the Root Directory; verify with a docs-only commit, and note it only compares with the previous commit). Check that the production branch is `main` and the dev preview domain still
   points at `develop`. Environment variables (`VITE_*`) stay in the Vercel project.
   Install command: yarn (the lockfile in use is `web/yarn.lock`).
5. **Branch protection** on `main` and `develop` of the new repo (Settings > Branches, or Rulesets). Apply the
   same settings to both branches. This is what stops the partner from merging unreviewed changes into
   `api/` or `infra/` (see `.github/CODEOWNERS`). Checklist:
   - [ ] Require a pull request before merging
   - [ ] Required approvals: **1**
   - [ ] **Require review from Code Owners** (needs `.github/CODEOWNERS`, already in the repo)
   - [ ] Dismiss stale approvals when new commits are pushed (recommended)
   - [ ] Require status checks to pass before merging, and select: `api-ci`, `web-ci`, `infra-ci`
         (the job names; a check only shows up in the list after it has run once, open a throwaway PR
         touching `api/`, `web/` and `infra/` to make them appear)
   - [ ] Require branches to be up to date before merging (recommended)
   - [ ] Do not allow bypassing the above settings, **except** you as the admin: leave
         "Do not allow bypassing" OFF / add yourself as a bypass actor, so admins are exempt
   - [ ] Block force pushes (Allow force pushes: OFF)
   - [ ] Block deletions (Allow deletions: OFF)
   Caveat: path-filtered workflows do not run when a PR does not touch their paths, and a required check that
   never runs stays "Expected" and blocks the merge. If that bites (for example a docs-only PR), either make
   the three workflows run on every pull request (remove `paths:`) or use a ruleset with path-aware required
   workflows. Decide when you enable the protection and test with a docs-only PR.
6. **Open PRs**: only one is open today (read-only `gh pr list` on the three repos at preparation time):
   - `jmanage-web` **#194** "feat(pagos): pagos en cuotas (abonos parciales)", branch `feat/pagos-cuotas`,
     base `develop`, author danieeelr10-ops. No open PRs in `jmanage-api` or `jmanage-infra`.
   - `jmanage-web` #177 (`feat/finanzas-club`) is already CLOSED (replaced by merged #192
     `feat/finanzas-club-clean`).
   To move #194 the author must re-create it against the new repo: in a fresh clone of the monorepo,
   `git switch -c feat/pagos-cuotas develop`, then bring the commits in with the old repo as a remote and
   `git format-patch` / `git am --directory=web` (or cherry-pick after
   `git filter-repo --to-subdirectory-filter web` on that branch only), push and open a new PR into `develop`.
   Re-check `gh pr list` on all three repos right before the cut-over in case new ones appeared.
7. **Tell the partner to re-clone** the new repo (do not try to reuse the old clones/worktrees) and to
   recreate his local `.env` files (api, web, infra) from the owner's values; `.env` files are not in git.
8. **Cut-over window**: freeze merges in the old repos, make sure `develop` and `main` of the monorepo equal
   the last state of the old ones (compare trees again if anything was merged since), push, then run the
   first workflows by hand: `infra-deploy.yml` > Run workflow (dev) to confirm secrets and the zip path, then a
   no-op change under `api/` on `develop` to confirm `api-deploy.yml`.
9. **Archive the three old repos** (`jmanage-api`, `jmanage-web`, `jmanage-infra`) once the new flow is
   confirmed (Settings > Archive). Before that, **delete or make private the `feat/finanzas-club` branch** in the
   public `jmanage-web` repo (it contains real financial data and is publicly readable today), or make the whole
   repo private first. Deleting a branch does not remove it from forks or caches; consider the data exposed.
   Disable the old repos' Actions (otherwise a push to an old repo could still deploy to AWS), and remove their
   old secrets.
10. **Clean up the ~50 old worktree folders** next to `jmanage-api`/`jmanage-web`/`jmanage-infra` in
    `/Users/juan.arevalo/repos/jmanage/` with `git worktree list` / `git worktree remove` from each old repo
    (one at a time; check for unpushed work first), then `git worktree prune`. The old
    `jmanage-v2` scaffold is empty and can be deleted. The staging folder was renamed to
    `/Users/juan.arevalo/repos/sportsmanage`; keep it there (or re-clone from GitHub).

## Things that behave differently after the move

- Workflows are path-filtered: pushing only `web/` no longer triggers any AWS deploy; pushing `api/` and
  `infra/` together triggers both workflows at once (both can touch the same Lambda; if that is a problem,
  deploy infra first, then the API).
- `infra-deploy.yml` builds the Lambda zip from `api/` in the same commit (before: the API branch with the
  same name, falling back to the default branch).
- `scheduled_handler.py` is still missing from the Lambda zip (`ROOT_PY_FILES` unchanged on purpose, see the
  `# NOTE` in both deploy workflows).
- The commit hashes of the imported history differ from the old repos (history was rewritten to live under
  a sub-folder); old PR links and `jmanage-web#NNN` references in code comments point to the archived repos.
- Size: the history is ~290 MB (mostly the web repo), so the first clone is slow; this was already the case.
