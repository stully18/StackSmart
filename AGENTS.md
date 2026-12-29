# StackSmart Agent Guide

## Workflow

- Always work on `dev`; never work directly on `main`.
- Merge `dev` into `main` only when the user explicitly asks. `main` deploys to Vercel.
- Keep changes focused and follow existing patterns.
- Make one commit per requested task once stable, using a Conventional Commit title.
- Include a short commit body stating what changed, why, and what verification was performed.
- Preserve unrelated working-tree changes.

## MCP Connections and Deployments

- At the start of every task, check which project MCP connections are available. StackSmart uses Vercel for the frontend (project `stacksmart`) and the backend (project `stacksmart-api`), and Neon for the database and authentication (Neon Auth).
- Before operating on a service, verify its MCP connection with a read-only request and confirm the StackSmart project and target environment. Prefer the relevant MCP tools for service operations.
- If a connection is missing or fails, report the limitation and use an available authenticated CLI or other supported fallback when possible. Do not assume an advertised tool is connected or claim an unverified operation succeeded.
- For any deployment triggered by the task, monitor each affected service until it reaches a successful terminal state. Inspect build and runtime logs when failures occur, fix task-related problems, and verify the resulting deployment corresponds to the intended commit and environment.
- After deployment, check the affected live route or API flow and relevant service health, including database connectivity when affected. A successful build alone does not complete deployment verification.
- Report deployment results and any verification blockers. Deployment checks do not authorize merging `dev` into `main`; that still requires the user's explicit request.

## Repository Map

- `stacksmart/frontend/app`: Next.js App Router pages, layouts, auth, settings, and financial tools.
- `stacksmart/frontend/components`: shared feature components.
- `stacksmart/frontend/app/components`: application navigation, feedback, alerts, and landing-page components.
- `stacksmart/frontend/lib`: API helpers, Neon Auth client and token helpers, and loan persistence.
- `stacksmart/frontend/types`: shared frontend types.
- `stacksmart/backend/app/main.py`: FastAPI app and API route wiring.
- `stacksmart/backend/app/services`: business logic and external-provider integrations.
- `stacksmart/backend/app/middleware/auth.py`: Neon Auth token verification (EdDSA, checked against the JWKS URL).
- `stacksmart/backend/app/models`: API request and response schemas.
- `stacksmart/backend/app/jobs`: standalone Stock of the Day and market-data jobs.
- `stacksmart/backend/app/config/stock_watchlist.py`: Stock of the Day candidate universe.
- `stacksmart/backend/migrations/neon`: manually applied Neon SQL migrations. The older files beside this folder are Supabase history; do not run them.
- `stacksmart/backend/tests` and `stacksmart/frontend`: backend and frontend tests.
- `docs` and `stacksmart/docs`: setup, schema, and integration notes.

## Frontend Guidance

- Start route work in the relevant `app/**/page.tsx` and nearby layout.
- Shared auth and financial state are provided by `AuthContext` and `FinancialContext` in `app/context`.
- Auth uses Neon Auth through the `/api/auth/[...path]` proxy route, with sessions in HTTP-only cookies. Protected pages gate access in their client components. New users pick a username before using saved features.
- When changing a protected page, preserve the loading-before-redirect flow to avoid auth races and double redirects.
- API calls use `NEXT_PUBLIC_API_URL`. Prefer `lib/api.ts` for shared API behavior; some existing flows call endpoints directly.
- The browser never talks to the database; all data goes through FastAPI with a short-lived token. Never put backend secrets in frontend code or `NEXT_PUBLIC_` variables.
- For UI or UX changes, use the Playwright skill to open and visually inspect the affected route or flow. Verify only the affected flow unless broader coverage is requested.
- Follow existing Tailwind styles and check responsive behavior on changed screens.

## Backend Guidance

- Start API changes in `app/main.py`, then follow the request schema, service, and tests.
- Keep business logic in `services` where existing patterns allow; keep provider I/O behind existing client, fetcher, or cache seams.
- Authentication is applied to selected endpoints, not globally. Check the route’s dependencies before changing its behavior or describing it as protected.
- Treat database URLs, the Neon Auth cookie secret, and provider API keys as secrets. The API connects as the restricted `stacksmart_api` role, never the owner, and sets `app.user_id` in each transaction for row-level security.
- Admin access comes from the role in Neon Auth and is checked by the backend on every request. Never hard-code an admin email.
- AI plan generation uses OpenRouter with the fixed free Nemotron model and has no application per-user generation quota. Preserve authentication, user ownership, UUID-based generation tracking, and safe failure diagnostics. Provider limits still apply; do not reintroduce application quotas without a user request.
- Stock of the Day jobs are started by Vercel Schedules (`stacksmart/backend/vercel.json`) through `/api/jobs/*`, which require `CRON_SECRET`. They must finish within the 300-second function limit. Preserve their date, trading-day, idempotency, and persistence behavior when changing them.

## Database and Migrations

- The user grants standing authorization to run SQL and create or modify tables, schema, functions, policies, and related database objects when needed to complete a requested StackSmart task. Carry out necessary database work through the project MCP connection or an available authenticated fallback without asking for routine SQL approval again.
- Confirm the target project and environment, inspect the existing schema, and preserve existing data when making database changes. Keep database work within the requested task's scope.
- Test schema changes on a Neon branch before `production`. The root `.env.local` may point at `production`.
- Record schema changes in a version-controlled SQL migration, apply it to the intended environment when required by the task, and verify the resulting schema and affected behavior. Report what was applied and where.
- Migrations are SQL applied manually; do not assume a migration CLI or unique numeric prefixes.
- Read related schema and setup documentation before changing database behavior.
- Preserve RLS, grants, ownership checks, and function security properties. Include explicit policies and grants in schema changes where needed.
- Prefer idempotent SQL when consistent with the existing migration and deployment approach.

## Verification

- Run the smallest relevant check; do not run broad suites by default.
- Frontend tests: `cd stacksmart/frontend && npm test`.
- Frontend production build: `cd stacksmart/frontend && npm run build`.
- Backend tests: `cd stacksmart/backend && pytest -q`.
- For auth, routing, or page-render changes, exercise the affected route or flow directly.
- For frontend UI or UX changes, complete the Playwright visual inspection described above.
- Report checks performed and any material limits in the final response.
