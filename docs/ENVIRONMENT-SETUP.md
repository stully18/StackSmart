# Environment Setup

Copy each `.env.example`, fill it in, and never commit the result.

| Part | Template | Your file |
|---|---|---|
| Backend and jobs | `stacksmart/backend/.env.example` | `stacksmart/backend/.env` |
| Frontend | `stacksmart/frontend/.env.example` | `stacksmart/frontend/.env.local` |

## Backend

| Variable | Needed | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | Pooled Neon connection for the restricted `stacksmart_api` role. Never the owner: row-level security does not limit it. |
| `NEON_AUTH_BASE_URL` | Yes (API) | Neon Auth URL for the same branch. Used to verify tokens. |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `ENABLE_AI_FINANCIAL_PLANS` | For AI plans | See [OpenRouter setup](OPENROUTER-SETUP.md) |
| `ALPHA_VANTAGE_API_KEY` | Recommended | Market data and news for Stock of the Day |
| `CRON_SECRET` | Live site only | Vercel sends it when it starts a scheduled job. Create with `openssl rand -hex 32`. |
| `DATABASE_POOL_SIZE`, `FRONTEND_URL` | No | Connection pool size; one extra allowed website |
| `DATABASE_URL_OWNER` | Tests only | Turns on the database tests. Use a Neon test branch. Never set it on a server or point it at production. |

## Frontend

| Variable | Needed | Purpose |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | Yes | Backend address |
| `NEON_AUTH_BASE_URL` | Yes | Neon Auth URL for the same branch as the backend |
| `NEON_AUTH_COOKIE_SECRET` | Yes | Signs session cookies. Create one per environment with `openssl rand -base64 32`. |
| `NEXT_PUBLIC_FORMSPARK_FEEDBACK_ENDPOINT` | No | Written feedback notes |

Anything starting with `NEXT_PUBLIC_` is visible in the browser, so never put a secret there.

## Hosting

Both parts run on Vercel, from the same repository, and `main` is the live branch.

| Project | Root directory | Settings |
|---|---|---|
| `stacksmart` | `stacksmart/frontend` | The Frontend table above |
| `stacksmart-api` | `stacksmart/backend` | The Backend table above, plus `XDG_CACHE_HOME=/tmp` (the only writable folder there) |

`stacksmart/backend/vercel.json` sets the region (Ohio, next to the database), the time limit and the Stock of the Day schedules.

## Local development

- Use a Neon test branch, not `production`. The root `.env.local` created by the Neon CLI may point at `production`.
- The Neon CLI and `@neon/auth` ask for Node 20.19 or newer.
- Neon's shared Google keys and email sender are for development only.

See [Database schema](DATABASE-SCHEMA.md) for creating the tables.
