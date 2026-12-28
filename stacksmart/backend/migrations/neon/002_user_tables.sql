-- StackSmart on Neon, 002: tables that belong to a user.
-- Neon Auth must already be enabled on the branch: users.user_id points at neon_auth."user".
begin;

do $$
begin
  if to_regclass('neon_auth."user"') is null then
    raise exception 'Enable Neon Auth on this branch before running 002_user_tables.sql';
  end if;
end;
$$;

create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

-- Email and name stay in neon_auth."user". username is null until the user picks one.
create table if not exists public.users (
  user_id uuid primary key references neon_auth."user"(id) on delete cascade,
  username text constraint users_username_format check (username ~ '^[A-Za-z0-9_]{3,20}$'),
  created_at timestamptz not null default now()
);

create unique index if not exists users_username_lower_key on public.users (lower(username));

-- Any field may be null: the user has not answered it yet.
create table if not exists public.financial_profiles (
  user_id uuid primary key references public.users(user_id) on delete cascade,
  monthly_budget numeric(14, 2) check (monthly_budget >= 0),
  current_savings numeric(15, 2) check (current_savings >= 0),
  has_emergency_fund boolean,
  risk_level text references public.risk_levels(code),
  goal_code text references public.financial_goals(code),
  time_horizon_years integer check (time_horizon_years between 1 and 50),
  updated_at timestamptz not null default now()
);

-- The browser creates loan_id, so there is no default. A retried save updates the same row.
create table if not exists public.loans (
  loan_id uuid primary key,
  user_id uuid not null references public.users(user_id) on delete cascade,
  loan_type text not null references public.loan_types(code),
  loan_name text not null check (length(btrim(loan_name)) between 1 and 120),
  principal numeric(14, 2) not null check (principal >= 0),
  interest_rate_percent numeric(7, 4) not null check (interest_rate_percent between 0 and 100),
  minimum_payment numeric(14, 2) not null check (minimum_payment >= 0),
  term_months integer check (term_months > 0),
  sort_order integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists loans_user_id_sort_order_idx
  on public.loans (user_id, sort_order, created_at);

-- One row per generation attempt. ai_model is null for rule-based plans.
create table if not exists public.plans (
  plan_id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users(user_id) on delete cascade,
  risk_level text not null references public.risk_levels(code),
  monthly_amount numeric(14, 2) not null check (monthly_amount >= 0),
  goal_text text check (length(goal_text) <= 500),
  status text not null default 'pending' check (status in ('pending', 'completed', 'failed')),
  ai_model text,
  error_code text,
  created_at timestamptz not null default now(),
  completed_at timestamptz,
  constraint plans_finished_has_time check ((status = 'pending') = (completed_at is null)),
  constraint plans_error_only_when_failed check (error_code is null or status = 'failed')
);

create index if not exists plans_user_id_created_at_idx
  on public.plans (user_id, created_at desc);

-- Dollar amounts are not stored: plans.monthly_amount x percentage. Savings plans are HYSA at 100%.
create table if not exists public.plan_allocations (
  plan_id uuid not null references public.plans(plan_id) on delete cascade,
  ticker text not null references public.funds(ticker),
  percentage numeric(7, 4) not null check (percentage > 0 and percentage <= 100),
  reason text,
  price_at_recommendation numeric(14, 4) check (price_at_recommendation > 0),
  primary key (plan_id, ticker)
);

create index if not exists plan_allocations_ticker_idx on public.plan_allocations (ticker);

create table if not exists public.feedback (
  feedback_id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users(user_id) on delete cascade,
  source text not null check (length(btrim(source)) between 1 and 120),
  reaction text not null check (reaction in ('useful', 'confusing', 'missing-context', 'bug')),
  created_at timestamptz not null default now()
);

create index if not exists feedback_user_id_idx on public.feedback (user_id);

-- Events outlive the account: deleting a user clears user_id and keeps the row.
create table if not exists public.app_events (
  event_id uuid primary key default gen_random_uuid(),
  user_id uuid references public.users(user_id) on delete set null,
  event_type text not null references public.event_types(code),
  occurred_at timestamptz not null default now()
);

create index if not exists app_events_user_id_occurred_at_idx
  on public.app_events (user_id, occurred_at desc);
create index if not exists app_events_occurred_at_idx
  on public.app_events (occurred_at);
-- One daily_visit per user per UTC day. The API inserts with a plain ON CONFLICT DO NOTHING.
-- Deleted users have a null user_id, and nulls never clash, so their old visits are kept.
create unique index if not exists app_events_one_daily_visit
  on public.app_events (user_id, ((occurred_at at time zone 'UTC')::date))
  where event_type = 'daily_visit';

create or replace trigger financial_profiles_set_updated_at
  before update on public.financial_profiles
  for each row execute function public.set_updated_at();

create or replace trigger loans_set_updated_at
  before update on public.loans
  for each row execute function public.set_updated_at();

commit;
