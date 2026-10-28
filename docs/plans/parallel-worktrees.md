# Parallel worktrees — run multiple feature branches locally without collisions

> **Historical plan (pre-monorepo).** Written when `jmanage-api`, `jmanage-web` and `jmanage-infra` were three
> separate repositories that had to be siblings. In the monorepo they are `api/`, `web/` and `infra/` inside one
> repository, so a single `git worktree add` covers all three. The port/CORS/localStorage ideas below may still be
> useful; the multi-repo layout and the `bin/new-worktree.sh` script do not apply.

**Status:** Approved 2026-05-14 (awaiting user review before execution) | **Slug:** parallel-worktrees | **Created:** 2026-05-14

## Goal
Let the solo developer run two (or more) jmanage feature branches side-by-side on one machine without port clashes, CORS rejection, or localStorage trampling. Shared dev AWS stays the data backend — no Docker, no LocalStack, no per-user infra.

## Approach
Every collision point is currently a hard-coded constant. Make each one env-driven, with the current value as the default so today's workflow is untouched. Then add one script (`bin/new-worktree.sh`) that creates a parallel checkout with offset ports pre-wired in a fresh `.env`.

Concretely, four hard-coded values today block parallel work, and `localhost` localStorage is shared across ports by default:
- Vite port (`vite.config.js:8`)
- uvicorn port (`app.py:81–82`)
- CORS origins list (`app.py:33–39`)
- `axiosInstance` origin (driven by `VITE_SERVER_URL` — already env-driven, used as the scope key)
- localStorage auth/workspace keys are unscoped → tab A trampolines tab B

## Affected subprojects
- jmanage-api (base branch: `develop`)
- jmanage-web (base branch: `develop`)
- jmanage-infra — **not touched**; sibling-dir requirement on `jmanage_infra_stack.py:455,502` is preserved by the new-worktree script
- Repo root (not a git repo) — new `bin/` directory + minor CLAUDE.md update

## Original prompt
> i need to work on archiitectural changes to make project more robust by … me to work on different worktrees at the same time

Refocused per user direction (2026-05-14): drop coworker insulation and DDB-Local work entirely; just enable parallel local feature work.

## Lay of the land
- **`jmanage-web/vite.config.js:8`** — `const PORT = 3031` used at `server.port` and `preview.port` (lines 38–39). Single constant; one env-driven change unblocks the web side.
- **`jmanage-api/app.py:81–82`** — `uvicorn.run(..., port=8085, reload=True)` hard-codes the API port.
- **`jmanage-api/app.py:33–39`** — CORS middleware whitelists only `http://localhost:3030` and `http://localhost:3031`. Any new web port is silently CORS-blocked.
- **`jmanage-web/src/utils/axios.js:7`** — `axiosInstance.baseURL` reads `CONFIG.site.serverUrl` (which reads `VITE_SERVER_URL` at `src/config-global.js:10`). Already env-driven — we'll reuse it as the natural scope key for localStorage.
- **`jmanage-web/src/auth/context/amplify/auth-provider.jsx`** — reads/writes `activeAccountId` (lines 79, 88, 129) and `activeAccountRole` (line 89) from bare-string localStorage keys. Worktrees on the same `localhost` share these.
- **`jmanage-web/src/workspace/workspace-provider.jsx`** — same problem for `selectedWorkspaceId` (lines 23, 38).
- **Other localStorage keys** (`i18nextLng`, `onesignal-asked`, `documents-feature-seen`, `invoice-payment-tour-seen`) are user preferences, NOT API/account state — intentionally left unscoped so they stay shared across worktrees.
- **Per-subproject `.git`** — each of `jmanage-api`, `jmanage-web`, `jmanage-infra` is its own git repo; the monorepo root is not. So a "new worktree" needs three `git worktree add` calls — one per subproject — kept in a sibling layout that `jmanage_infra_stack.py:455,502` requires (`../jmanage-api/lambda_function.zip`).
- **Branch defaults today:** `jmanage-api` → `develop`, `jmanage-web` → `develop`, `jmanage-infra` → `main`. The script must respect these.
- Per [[jmanage-solo-dev-workflow]]: new branches stay local; no `git push -u` unless the user asks for a PR.

## Tasks

### 1. Make the Vite port env-driven — jmanage-web
- **Files:**
  - `jmanage-web/vite.config.js` — replace `const PORT = 3031` (line 8) with `const PORT = Number(process.env.VITE_PORT) || 3031`. Lines 38–39 already reference `PORT`; no other changes.
- **Verification:**
  - `cd jmanage-web && VITE_PORT=3032 npm run dev` — Vite logs `Local: http://localhost:3032/`.
  - `npm run dev` alone still binds `3031`.

### 2. Make the uvicorn port env-driven — jmanage-api
- **Files:**
  - `jmanage-api/app.py` (lines 81–82) — change the `uvicorn.run(..., port=8085, ...)` call to `port=int(os.getenv("API_PORT", "8085"))`. `os` is already imported in the file.
- **Verification:**
  - `cd jmanage-api && source .venv/bin/activate && API_PORT=8086 python app.py` — log shows `Uvicorn running on http://0.0.0.0:8086`.
  - `python app.py` with no env var — still 8085.

### 3. Make API CORS origins env-driven — jmanage-api
- **Files:**
  - `jmanage-api/app.py` (lines 33–39) — replace the hard-coded `origins = ["http://localhost:3031", "http://localhost:3030"]` with a parse of `API_CORS_ORIGINS` env var (comma-separated). Default to the existing two values when the env var is absent, so current behavior is preserved.
- **Verification:**
  - Default behavior: an `OPTIONS /accounts/my-accounts` request from `Origin: http://localhost:3031` returns 200 with `Access-Control-Allow-Origin: http://localhost:3031`.
  - With `API_CORS_ORIGINS=http://localhost:3030,http://localhost:3031,http://localhost:3032` set, the same OPTIONS from `:3032` succeeds.
  - With env var set but missing `:3032`, the OPTIONS response from `:3032` comes back **HTTP 200 but without an `Access-Control-Allow-Origin: http://localhost:3032` header** — Starlette's `CORSMiddleware` doesn't 4xx on disallowed origins; it just omits the allow header so the browser blocks. (Don't grep for a 403 — there isn't one.)

### 4. Scope web localStorage keys by API origin — jmanage-web
- **Files:**
  - `jmanage-web/src/config-global.js` — derive `keyPrefix` from `new URL(VITE_SERVER_URL).host` (host = `hostname:port`; **not** `URL.hostname`, which strips the port and would collapse worktrees back to a shared `localhost` prefix). Slugify (`:` → `_`). Export as `CONFIG.storage.keyPrefix`. Example values: `"localhost_8085__"`, `"localhost_8086__"`. Inline-comment the keys that intentionally stay unprefixed (see below) so a future reader doesn't accidentally migrate them.
  - `jmanage-web/src/auth/context/amplify/auth-provider.jsx` — at lines 79, 88, 89, 129 swap the bare `"activeAccountId"` / `"activeAccountRole"` strings for `${CONFIG.storage.keyPrefix}activeAccountId` etc. Import `CONFIG` from `src/config-global.js`.
  - `jmanage-web/src/workspace/workspace-provider.jsx` — same treatment at lines 23 and 38 for `"selectedWorkspaceId"`.
  - **Keys intentionally NOT prefixed** (cross-worktree sharing is desirable — they are user prefs, not API/account state):
    - `i18nextLng` — language pref
    - `onesignal-asked` — one-time push opt-in flag
    - `documents-feature-seen`, `invoice-payment-tour-seen` — one-time UX hint flags
  - **Migration policy:** do NOT rewrite already-stored keys. A one-time "remembered active account" loss on first run is acceptable; the user re-selects once and subsequent loads work.
- **Verification:**
  - Open `http://localhost:3031` (worktree A → API on 8085) and `http://localhost:3032` (worktree B → API on 8086) in the same browser. Log in to each. Change active workspace in worktree A; reload worktree B; B keeps its own workspace selection.
  - DevTools → Application → Local Storage shows `localhost_8085__activeAccountId` / `localhost_8086__activeAccountId` as distinct entries; `i18nextLng` is a single shared entry without a prefix.

### 5. Add `bin/new-worktree.sh` at the repo root — repo root
- **Files:**
  - `/Users/juan.arevalo/repos/jmanage/bin/new-worktree.sh` (new, `chmod +x`). Behavior:
    - **Args:** `$1` = slug (required, kebab-case, e.g. `tournament-export`); `$2` = port offset (optional, default `1`; the script also validates 1–9 and rejects 0).
    - **Layout:** creates `/Users/juan.arevalo/repos/jmanage-<slug>/`. Inside, runs three `git worktree add` calls — one each from `<main>/jmanage-api`, `<main>/jmanage-web`, `<main>/jmanage-infra` — landing at `jmanage-<slug>/jmanage-api`, `…/jmanage-web`, `…/jmanage-infra`. This preserves the sibling layout that `jmanage_infra_stack.py:455,502` depends on.
    - **Branches:** defaults to creating a new branch named `<slug>` in each subproject. Base branches: `develop` for api and web, `main` for infra (matches current state). The script checks the actual current branch of each source repo and uses that as the base, so it stays correct if the dev rebases onto a different base.
    - **`.env` seeding:** copies the source tree's `jmanage-api/.env` and `jmanage-web/.env` into the new worktree (infra has no `.env` today — skip silently if absent). Then **upserts** the per-worktree keys: if the key already exists in the file, replace its value; if absent, append. None of the new keys exist in the current live `.env` files (verified: `API_PORT`, `API_CORS_ORIGINS`, `VITE_PORT` are not present today), so a naive `sed -i 's/^KEY=.*/.../'` would silently no-op — implement as a small bash function (`upsert_env_var FILE KEY VALUE`) or a tiny Python one-liner. Keys to upsert:
      - api `.env`: `API_PORT=$((8085 + offset))`, `API_CORS_ORIGINS=http://localhost:3030,http://localhost:3031,http://localhost:$((3031 + offset))`
      - web `.env`: `VITE_PORT=$((3031 + offset))`, `VITE_SERVER_URL=http://localhost:$((8085 + offset))` (this one likely exists in the source `.env`, so will replace)
    - **Safety:** hard-fails (non-zero exit, clear message) if `jmanage-<slug>/` already exists, if `jmanage-api/.env` or `jmanage-web/.env` is missing in the source tree, or if a branch named `<slug>` already exists in any subproject.
    - **Cross-pairing CORS caveat:** the main checkout's api `.env` still defaults to allowing only `:3030,:3031`. If the dev ever runs the main api but the new worktree's web (or vice versa), the main api will CORS-block the new web port. Each (api, web) pair within a single worktree talks to itself by default, so this only matters for unusual cross-pairing. Script footer must call this out so the dev isn't surprised.
    - **No push:** branches stay local; aligns with [[jmanage-solo-dev-workflow]].
    - **Footer:** echoes the new directory, both port numbers, and the next `cd` + run commands.
- **Verification:**
  - `bin/new-worktree.sh feature-x 1` from a clean state — creates `jmanage-feature-x/{jmanage-api,jmanage-web,jmanage-infra}`. Each subproject is on branch `feature-x`. New api `.env` has `API_PORT=8086`; new web `.env` has `VITE_PORT=3032` and `VITE_SERVER_URL=http://localhost:8086`; api `.env` `API_CORS_ORIGINS` includes `http://localhost:3032`.
  - Side-by-side: in the main checkout run api + web (8085 / 3031); in the new worktree run api + web (8086 / 3032). Log in to both in the same browser; confirm they keep separate active workspaces.
  - `git -C jmanage-api worktree list` (from the main checkout) shows the new worktree.
  - Repeat `bin/new-worktree.sh feature-x 1` — fails with a clear "already exists" message; no partial state.
  - Cleanup test: `git -C jmanage-api worktree remove ../../jmanage-feature-x/jmanage-api` works.

### 6. Document the workflow — jmanage-api, jmanage-web, repo root
- **Files:**
  - `jmanage-api/CLAUDE.md` — add a short "Configurable ports" subsection listing `API_PORT` and `API_CORS_ORIGINS` and pointing at `bin/new-worktree.sh`.
  - `jmanage-web/CLAUDE.md` — add a "Configurable port" subsection (`VITE_PORT`) and a "Worktrees" note explaining that localStorage is now origin-scoped.
  - `/Users/juan.arevalo/repos/jmanage/CLAUDE.md` — add one line under a new "Parallel worktrees" heading: `bin/new-worktree.sh <slug> [offset]` plus the one-paragraph rationale.
- **Verification:**
  - Read each file; confirm the new sections render and mention the env-var names explicitly.

## jmanage invariants checklist
- [x] API repo methods filter by `account_id` — N/A
- [x] New Pydantic schemas use camelCase aliases — N/A
- [x] New API services/repos wired through `di.py` — N/A
- [x] Web imports use `src/...` alias — Task 4 imports `CONFIG` from `src/config-global.js`
- [x] SWR mutations call `mutate()` to invalidate cache — N/A
- [x] Schema changes isolated to `jmanage-infra` task(s) — N/A (infra untouched)
- [x] Migration scripts (if any) flagged as manual-run — N/A

## Follow-ups (out of scope for this PR cycle)
- `.env.example` files for both subprojects — useful for fresh-clone onboarding, but the new-worktree script doesn't need them (it copies the live `.env`).
- `bin/setup.sh` for fresh-clone bootstrap.
- Resolve dual `package-lock.json` / `yarn.lock` in jmanage-web.
- `.nvmrc` for Node version pinning.
- Worktree cleanup helper (`bin/remove-worktree.sh`) — manual `git worktree remove` is fine for now.
- Any data-layer isolation (DDB Local, per-user table prefixes, MinIO, Cognito-Local) — explicitly removed from scope per user direction; can be planned separately later.

## Open questions
- [ ] Port-offset convention: should offset `1` mean `+1` (8086 / 3032) or should we leave a gap to avoid common adjacent-port collisions? Default: `+offset` exactly, no gap. The dev controls the offset, so collisions are their problem to step around.
- [ ] Should `bin/new-worktree.sh` also run `npm install` and `pip install -r requirements.txt` in the new worktree? Default: **no** — it would slow worktree creation noticeably and the dev can run these once per worktree manually. The script's footer will remind them.
