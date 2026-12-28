-- StackSmart on Neon, 005: the restricted API role, row-level security and account functions.
--
-- The API and both scheduled jobs connect as stacksmart_api. The role is created here without a
-- login or password. Set those by hand, never in a file:
--   alter role stacksmart_api login password '...';
-- Create the role with this SQL, not in the Neon console: console roles bypass row-level security.
--
-- For each request the API opens a transaction and first runs
--   select set_config('app.user_id', '<user id from the verified token>', true);
-- The setting ends with the transaction, so it cannot leak through Neon's connection pool.
-- Without it, every user table looks empty and refuses writes.
begin;

do $$
begin
  if not exists (select 1 from pg_catalog.pg_roles where rolname = 'stacksmart_api') then
    create role stacksmart_api nologin noinherit nocreatedb nocreaterole;
  end if;
  if exists (
    select 1 from pg_catalog.pg_roles
    where rolname = 'stacksmart_api' and (rolsuper or rolbypassrls or rolcreaterole)
  ) or exists (
    select 1 from pg_catalog.pg_auth_members
    where member = 'stacksmart_api'::regrole
  ) then
    raise exception 'stacksmart_api has more access than it should; drop it and re-run this file';
  end if;
end;
$$;

-- ---------------------------------------------------------------- functions

create or replace function public.current_app_user_id()
returns uuid
language sql
stable
set search_path = ''
as $$
  select nullif(current_setting('app.user_id', true), '')::uuid;
$$;

-- Reads the role from Neon Auth each time, so removing admin takes effect at once.
create or replace function public.current_user_is_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from neon_auth."user" u
    where u.id = public.current_app_user_id()
      and u."emailVerified"
      and not coalesce(u.banned, false)
      and 'admin' = any (string_to_array(replace(coalesce(u.role, ''), ' ', ''), ','))
  );
$$;

-- Deletes the signed-in user's own Neon Auth account. Foreign keys then remove their sessions,
-- profile, loans, plans and feedback, and clear the user link on their events.
create or replace function public.delete_current_account()
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_user_id uuid := public.current_app_user_id();
begin
  if v_user_id is null then
    raise exception 'No signed-in user' using errcode = '42501';
  end if;
  delete from neon_auth."user" where id = v_user_id;
  return found;
end;
$$;

-- Totals only, never a person's rows. Refuses anyone who is not an admin.
create or replace function public.admin_stats()
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not public.current_user_is_admin() then
    raise exception 'Admin access required' using errcode = '42501';
  end if;

  return jsonb_build_object(
    'total_users', (select count(*) from public.users),
    'signups_by_day', (
      select coalesce(jsonb_agg(jsonb_build_object('date', d.day, 'count', d.n) order by d.day), '[]'::jsonb)
      from (
        select (created_at at time zone 'UTC')::date as day, count(*) as n
        from public.users
        where created_at >= now() - interval '90 days'
        group by 1
      ) d),
    'active_users_7d', (
      select count(distinct user_id) from public.app_events
      where occurred_at >= now() - interval '7 days'),
    'active_users_30d', (
      select count(distinct user_id) from public.app_events
      where occurred_at >= now() - interval '30 days'),
    'returning_users', (
      select count(*) from (
        select user_id from public.app_events
        where user_id is not null
        group by user_id
        having count(distinct (occurred_at at time zone 'UTC')::date) > 1
      ) r),
    'loans_saved', (select count(*) from public.loans),
    'plans_generated', (select count(*) from public.plans where status = 'completed'),
    'top_funds', (
      select coalesce(jsonb_agg(jsonb_build_object('ticker', t.ticker, 'name', t.name, 'plan_count', t.n)
                                order by t.n desc, t.ticker), '[]'::jsonb)
      from (
        select f.ticker, f.name, count(*) as n
        from public.plan_allocations a
        join public.funds f on f.ticker = a.ticker
        group by f.ticker, f.name
        order by n desc, f.ticker
        limit 10
      ) t),
    'feedback_by_reaction', (
      select coalesce(jsonb_agg(jsonb_build_object('reaction', b.reaction, 'count', b.n)
                                order by b.n desc, b.reaction), '[]'::jsonb)
      from (select reaction, count(*) as n from public.feedback group by reaction) b),
    'events_by_type', (
      select coalesce(jsonb_agg(jsonb_build_object('event_type', e.event_type, 'count', e.n)
                                order by e.n desc, e.event_type), '[]'::jsonb)
      from (select event_type, count(*) as n from public.app_events group by event_type) e)
  );
end;
$$;

revoke all on function
  public.set_updated_at(),
  public.current_app_user_id(),
  public.current_user_is_admin(),
  public.delete_current_account(),
  public.admin_stats()
from public;

grant execute on function
  public.current_app_user_id(),
  public.current_user_is_admin(),
  public.delete_current_account(),
  public.admin_stats()
to stacksmart_api;

-- ---------------------------------------------------------------- grants

revoke all on all tables in schema public from public, stacksmart_api;
grant usage on schema public to stacksmart_api;

grant select on
  public.loan_types, public.risk_levels, public.financial_goals, public.event_types, public.funds,
  public.factor_weight_sets, public.factor_weights,
  public.plan_allocation_details, public.stock_pick_factor_scores,
  public.stock_pick_results, public.stock_pick_performance
to stacksmart_api;

grant select, insert on public.users to stacksmart_api;
grant update (username) on public.users to stacksmart_api;
grant select, insert, update, delete on
  public.financial_profiles, public.loans, public.plans
to stacksmart_api;
grant select, insert on public.plan_allocations to stacksmart_api;
grant select, insert on public.feedback to stacksmart_api;
-- Write-only: events are read back only as totals through admin_stats().
grant insert on public.app_events to stacksmart_api;

-- Shared data with nothing personal in it, written by the scheduled jobs.
grant select, insert, update, delete on
  public.stock_picks, public.stock_pick_factors, public.stock_pick_prices, public.market_data_cache
to stacksmart_api;

-- ---------------------------------------------------------------- row-level security

alter table public.users enable row level security;
alter table public.financial_profiles enable row level security;
alter table public.loans enable row level security;
alter table public.plans enable row level security;
alter table public.plan_allocations enable row level security;
alter table public.feedback enable row level security;
alter table public.app_events enable row level security;

drop policy if exists own_row on public.users;
create policy own_row on public.users for all to stacksmart_api
  using (user_id = (select public.current_app_user_id()))
  with check (user_id = (select public.current_app_user_id()));

drop policy if exists own_row on public.financial_profiles;
create policy own_row on public.financial_profiles for all to stacksmart_api
  using (user_id = (select public.current_app_user_id()))
  with check (user_id = (select public.current_app_user_id()));

drop policy if exists own_rows on public.loans;
create policy own_rows on public.loans for all to stacksmart_api
  using (user_id = (select public.current_app_user_id()))
  with check (user_id = (select public.current_app_user_id()));

drop policy if exists own_rows on public.plans;
create policy own_rows on public.plans for all to stacksmart_api
  using (user_id = (select public.current_app_user_id()))
  with check (user_id = (select public.current_app_user_id()));

-- plans has its own policy, so this only finds the caller's plans.
drop policy if exists own_rows on public.plan_allocations;
create policy own_rows on public.plan_allocations for all to stacksmart_api
  using (exists (
    select 1 from public.plans p
    where p.plan_id = plan_allocations.plan_id
      and p.user_id = (select public.current_app_user_id())))
  with check (exists (
    select 1 from public.plans p
    where p.plan_id = plan_allocations.plan_id
      and p.user_id = (select public.current_app_user_id())));

drop policy if exists own_rows on public.feedback;
create policy own_rows on public.feedback for all to stacksmart_api
  using (user_id = (select public.current_app_user_id()))
  with check (user_id = (select public.current_app_user_id()));

drop policy if exists insert_own on public.app_events;
create policy insert_own on public.app_events for insert to stacksmart_api
  with check (user_id = (select public.current_app_user_id()));

commit;
