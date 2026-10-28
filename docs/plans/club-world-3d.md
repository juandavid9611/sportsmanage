# Club World: a Three.js 3D page for SportsManage club data

**Status:** Approved by owner ("all four layers, no more questions until there is something to iterate") | **Slug:** club-world-3d | **Created:** 2026-10-20

## Goal
A production-grade 3D "club campus" page showing real SportsManage data, layered by access: public, members, admins. First club: Vittoria (account `vittoriacd`), generic underneath.

## Decisions made without further questions (owner can overturn them while iterating)
- **Concept:** a small floating campus at dusk with a pitch at the centre and one building per kind of data. Stylized low-poly, procedural geometry only (no external 3D assets: small bundle, no licensing).
- **Layers and buildings**
  - Public: Trophy Hall (public tournaments, champions), The Pitch (recent/upcoming matches and results), Club Board (aggregate club stats).
  - Members (any logged-in member of the club): Training Ground (sessions, attendance, commitment, the club's lateness/attendance aggregates), Roster Lounge (categories and roster the member can already see in the app).
  - Admins: Treasury Vault (payments: collected, pending, overdue; aggregates and counts first). Expenses/finance tables are NOT included: that backend (issue #175) does not exist.
  - A locked building is visible to everyone but shows a "log in / members only / admins only" state, never data.
- **Privacy rules (hard):**
  - Public layer never shows any individual club player's name, photo, attendance, payments or contact data. Aggregates only. Tournament data that is already public on the public tournament pages (team names, scores, standings, top scorers) may appear.
  - The public club endpoint is opt-in per account (`settings.public_world_enabled`, default off => 404).
  - Members/admin layers use the EXISTING authenticated endpoints and the caller's own token and role; no new privileged endpoints in v1. Per-person payment rows are not shown in 3D (counts and totals only).
- **Route:** `/world` (public route, lazy chunk). Account identified by `CONFIG.publicAccountId` (VITE_PUBLIC_ACCOUNT_ID) for the public layer; the logged-in layers use the active account.
- **Stack:** `three`, `@react-three/fiber@8`, `@react-three/drei@9` (React 18). Added only to the lazy `/world` chunk (dynamic import; manual vendor chunk for three).
- **Accessibility and fallbacks:** every building reachable from a keyboard-navigable list and a plain accessible "list view" of all the same data; `prefers-reduced-motion` disables flights/animation; no-WebGL or small/low-power devices get the list view by default; canvas has an aria-label; DPR capped; pause render loop when tab hidden; dispose geometries/materials on unmount.
- **No fake data in the production path.** Loading/empty/error states for every building. A clearly separated dev-only demo toggle is NOT included.
- **Tracking:** "tracking" = the data the app already records (attendance, lateness, goals/assists, lineups/minutes, commitment, votations/MVP, payment status). No new visitor analytics in v1.

## Architecture
- **API (`jmanage-api`)**
  - `GET /public/clubs/{account_id}/overview` (unauthenticated, opt-in) returns sanitized aggregates: club name/logo, counts (active players, categories), matches played/W/D/L/goals for/against, recent and upcoming matches (date, rival title, score, outcome), public tournaments with champion, training sessions count, average attendance % (aggregate). No person-level fields. Allowlist-built response (see `core/public_fields.py` pattern).
  - Opt-in flag in account settings; documented how to set it.
- **Web (`jmanage-web`)**
  - `src/sections/world/` : `world-view.jsx` (shell: canvas + overlay + list view switch), `scene/` (campus, camera rig, buildings, lights, postprocessing-free), `layers/` (registry + one module per layer: public/members/admin, each `{id, minRole, Building, Panel, useData}`), `list-view/`, `hooks/` (role detection, capability checks, reduced motion), `data/` (hooks per layer on existing SWR actions + the new public hook).
  - `src/pages/world/index.jsx` + route in `src/routes/sections/main.jsx` (public).
  - Role gating from `useAuthContext`/`useWorkspace` (real role, never the admin-preview override).

## Delivery order
1. API public overview endpoint + tests (parallel with 2).
2. Web: shell + public layer + list view + fallbacks (registry contract defined here).
3. Web: members layer + admin layer on the registry.
4. Review, lint/build, bundle check (world chunk size), PRs. Release order: API first.

## Verification
- API: unit tests (allowlist, opt-in 404, aggregates), faked-env router check.
- Web: lint + build project-wide, `npm run build` chunk listing (world chunk separate, main bundle unchanged), no-use-before-define scan. Visual/interaction review by the owner (no browser automation here).

## Open items for iteration (not blocking v1)
- Visual direction tuning (palette, building shapes), copy, camera feel.
- Whether to expose named top scorers of the club publicly (needs consent policy).
- Treasury vault richer content once the finance backend exists.
- Multi-club support (public club identifier per account, per-club privacy settings).

---

## Update 2026-10-20: layout redesign + dev "full data mode" (owner decisions)

### Grounds layout (replaces the single-island clump)
A real club venue, not one cluster: entrance gate with the club name + stats board; main stadium (matches/results); clubhouse (trophy room public, admin wing = treasury); ONE TRAINING FIELD PER CATEGORY generated from the club's real categories (public overview `categories: [{id,name,activePlayers}]`), each with a name sign, cones for that category's trainings this month, a locker building with that category's roster, and figures on the field for the confirmed players of the next training; fence, paths, trees, car park. Registry must accept dynamic (runtime-generated) layer descriptors for the category fields.

### Who is attending (members layer)
Next 5 trainings (chip selector), confirmed players as figures with hover names, panel list "X confirmed of Y invited". Photos come from the users list (never the stored booker avatar: it is often a dead 1h presigned URL), initials as fallback.

### Dev "full data mode" (owner: "this is dev data, it is supposed to show full data; do not care about permissions for now")
- Enabled ONLY when `VITE_WORLD_FULL_DATA=true` AND the page host is localhost/127.0.0.1 or `*.vercel.app` (so it can never switch on at the production custom domain, even if the variable leaks into a production env). Default OFF. Documented in `.env.example`; must never be set for production.
- In full mode, for a logged-in user the client unlocks every building (no client-side role gating). The SERVER still enforces roles on the existing authenticated endpoints (a 401/403 shows the forbidden state); no endpoint is loosened and no new unauthenticated endpoint exposes personal data. The public API endpoint stays aggregate-only because that code ships to prod.
- Person-level data shown in full mode, from existing authenticated endpoints: names/avatars/shirt numbers, per-person attendance, lateness, goals and assists (tours' bookers, user metrics), per-person payment status and amounts (payment requests, admin), roster with position/status. Deliberately NOT shown even in dev: national ID numbers, home address, health data (rh, eps), emergency contacts: no visualization needs them, and keeping them out costs nothing. Owner can ask for them explicitly.
- Default (non-dev) behaviour is unchanged: the privacy rules in the first section still apply.
