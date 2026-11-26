# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
npm run dev          # Start dev server on port 3031
npm run build        # Production build
npm run lint         # ESLint
npm run lint:fix     # ESLint with autofix
npm run fm:check     # Prettier check
npm run fm:fix       # Prettier autoformat
```

## Architecture

React 18 + Vite SPA, based on Minimal UI Kit v6.0.1. Auth via AWS Amplify + Cognito. MUI v5 for UI. SWR + axios for data fetching. React Router v6 for routing. react-hook-form + Zod for forms.

**Path alias**: `src/` maps to `./src/` (configured in `vite.config.js`). Always use `src/utils/...` style imports, not relative paths.

### Source layout

- `src/config-global.js` — global config (server URL, Amplify credentials) read from env vars
- `src/auth/` — Amplify auth context and route guards; `useAuthContext()` provides the authenticated user
- `src/workspace/workspace-provider.jsx` — `WorkspaceProvider` context; active workspace persisted in `localStorage`; exposes `useWorkspace()` hook
- `src/actions/` — SWR-based data fetching and mutation functions, one file per domain
- `src/utils/axios.js` — centralizes `axiosInstance` (base URL from config) and the `endpoints` map
- `src/sections/` — feature UI components organized by domain (tournament, calendar, engagement, etc.)

**Club events:** the API stores ONE canonical event (`/events`, snake_case) per training, match or other event;
the web reads and writes it only through `src/actions/club-events.js` (hooks; the requests live in
`src/actions/club-events-api.js` with the client injected, `node --test`; lists follow `next_cursor`; every write
revalidates the cached `/events` keys) and reads it through the pure views of `src/utils/club-event-view.js`
(calendar item, details view model, engagement match row; `node --test`). A competition match IS an event with
`competition_id` (created off the calendar with `competition_only=true`, removed with
`DELETE /events/{id}/competition`). `GET /events` needs workspace membership: an account admin who is not a member gets 403 and the
lists stay empty. The event pages live under `/dashboard/events/*` (`paths.dashboard.events`); the old-path
redirects were removed in R4. `src/utils/no-tour-term.test.js` (`node --test`) keeps the retired term out of
`web/src` (only the guided-tour onboarding family and `components/walktour/**` may say it). See `docs/NAMING.md`.
- `src/pages/` — thin route-level wrappers that render sections
- `src/routes/sections/` — route definitions
- `src/components/` — shared, reusable UI primitives
- `src/layouts/` — layout wrappers (dashboard, auth, etc.)
- `src/theme/` — MUI theme customization

### Multi-tenancy

Users belong to accounts; accounts contain workspaces. `WorkspaceProvider` manages the active workspace selection. Most API calls include workspace context. Switching workspaces updates local state and calls the backend via `updateMyWorkspace()`.

## UI Quality Standards

This app is built on **Minimal UI Kit v6.0.1** — always use its components, never raw HTML or native browser inputs.

**Non-negotiable rules:**
- **Date/time input:** Always use `MobileDateTimePicker` or `DatePicker` from `@mui/x-date-pickers` with `dayjs` — never `<input type="date">` or `<input type="time">`, which render as ugly native browser chrome.
- **Form fields:** Use `TextField` with `size="small"` for compact UIs; check `src/components/hook-form/` for RHF wrappers (`Field.Text`, `Field.MobileDateTimePicker`, etc.) when inside `react-hook-form` contexts.
- **Button variants:** Use `variant="soft"` for secondary/cancel actions (Minimal theme pattern). Use `variant="contained"` for primary. Avoid plain `variant="text"` for button pairs.
- **Neutral backgrounds:** Use `bgcolor: (t) => t.palette.background.neutral` for subtle container backgrounds (not grey hardcoded values).
- **Check existing patterns first:** Before implementing any UI element, grep `src/sections/` for existing usage. Almost everything you need already exists: dialogs, drawers, inline edits, date pickers, selects, etc.
- **Responsive by default:** Never put multiple inline fields in a cramped horizontal `Stack` inside a narrow container. Stack vertically with `spacing` for edit forms; use `flexWrap: 'wrap'` in `sx` (not as a direct prop) only when genuinely needed.
- **No emoji icons in UI** — use `<Iconify icon="...">` from `src/components/iconify` for all icons. Browse icons at `https://icon-sets.iconify.design`.

## Env vars (`.env`)

| Variable | Purpose |
|----------|---------|
| `VITE_SERVER_URL` | API base URL |
| `VITE_ASSET_URL` | S3 asset URL |
| `VITE_AWS_AMPLIFY_USER_POOL_ID` | Cognito User Pool ID |
| `VITE_AWS_AMPLIFY_USER_POOL_WEB_CLIENT_ID` | Cognito web client ID |
| `VITE_AWS_AMPLIFY_REGION` | AWS region |
| `VITE_MAGICBELL_API_KEY` | In-app notifications |
| `VITE_NAV_PILLARS` | `on` / `off` (default `off`): club sidebar grouped by areas (`src/layouts/nav-areas.js`). A browser overrides it with `localStorage.navPillars = 'on' \| 'off'`. Tournament accounts and team owners keep the old nav. Not yet in `.env.example` (add `VITE_NAV_PILLARS=off` there by hand). |
