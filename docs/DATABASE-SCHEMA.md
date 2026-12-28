# Database Schema

StackSmart uses Neon Postgres, with sign-in handled by Neon Auth. The SQL in `stacksmart/backend/migrations/neon/` is the source of truth. The numbered files directly under `stacksmart/backend/migrations/` belong to the old Supabase database and are kept as history.

## Applying it

1. Enable Neon Auth on the branch. `users` has a foreign key to `neon_auth."user"`.
2. Run `001` to `005` in order as the database owner. They can be re-run safely.
3. Set the API role's login by hand, never in a file: `alter role stacksmart_api login password '...'`.

Test on a Neon branch before running anything on `production`.

## User tables

| Table | Key | Notes |
|---|---|---|
| `users` | `user_id` (Neon Auth user ID) | Unique username, ignoring case; null until chosen. Email and name stay only in Neon Auth. |
| `financial_profiles` | `user_id` | One per user. Any answer may be null. |
| `loans` | `loan_id` | The browser creates the UUID, so a retried save updates the same row. |
| `plans` | `plan_id` | One per generation attempt. `ai_model` is null for rule-based plans. |
| `plan_allocations` | `plan_id`, `ticker` | Percentage, reason and price at the time. Savings plans are `HYSA` at 100%. |
| `feedback` | `feedback_id` | Screen and reaction |
| `app_events` | `event_id` | Usage events. `user_id` is cleared when the account is deleted. |

Lookup tables: `loan_types`, `risk_levels`, `financial_goals`, `event_types`, `funds`.

## Stock of the Day tables

| Table | Key |
|---|---|
| `stock_picks` | `pick_date` |
| `stock_pick_factors` | `pick_date`, `factor_code` |
| `stock_pick_prices` | `pick_date`, `horizon_days` (0, 1, 5, 20) |
| `factor_weight_sets` | `version` |
| `factor_weights` | `version`, `factor_code` |
| `market_data_cache` | `provider`, `cache_key` |

## Calculated, not stored

Views derive these values: `plan_allocation_details` (dollar amounts), `stock_pick_factor_scores`, `stock_pick_results` (composite score) and `stock_pick_performance` (returns).

## Access rules

- The API and both jobs connect as `stacksmart_api`, which owns nothing and cannot bypass row-level security.
- Each request sets the user inside its transaction: `select set_config('app.user_id', <id from the verified token>, true)`. Without it, user tables return no rows and refuse writes.
- `current_user_is_admin()` reads the role from Neon Auth, `admin_stats()` returns totals only, and `delete_current_account()` deletes the signed-in user.
- Deleting a user removes their profile, loans, plans and feedback. Events remain without the user link.
