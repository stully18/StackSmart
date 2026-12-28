-- StackSmart on Neon, 003: Stock of the Day and the market data cache, shared by all users.
begin;

create table if not exists public.factor_weight_sets (
  version integer primary key check (version > 0),
  is_active boolean not null default false,
  notes text,
  created_at timestamptz not null default now()
);

-- At most one active set.
create unique index if not exists factor_weight_sets_one_active
  on public.factor_weight_sets (is_active) where is_active;

create table if not exists public.factor_weights (
  version integer not null references public.factor_weight_sets(version) on delete cascade,
  factor_code text not null check (factor_code in (
    'momentum', 'volume', 'analyst_revision', 'news_sentiment', 'technical_setup', 'vol_adjusted_momentum')),
  weight numeric(6, 4) not null check (weight between 0 and 1),
  primary key (version, factor_code)
);

create table if not exists public.stock_picks (
  pick_date date primary key,
  ticker text not null check (ticker ~ '^[A-Z][A-Z0-9.-]{0,9}$'),
  weights_version integer not null references public.factor_weight_sets(version),
  created_at timestamptz not null default now()
);

-- raw_value is null when that day had no data for the factor. Keep that row: the score view
-- needs it to rescale the other weights the way stock_of_the_day_service.score_candidates does.
create table if not exists public.stock_pick_factors (
  pick_date date not null references public.stock_picks(pick_date) on delete cascade,
  factor_code text not null check (factor_code in (
    'momentum', 'volume', 'analyst_revision', 'news_sentiment', 'technical_setup', 'vol_adjusted_momentum')),
  raw_value double precision check (raw_value <> 'NaN'::double precision),
  zscore double precision not null check (zscore <> 'NaN'::double precision),
  primary key (pick_date, factor_code)
);

-- horizon_days 0 is the pick day; 1, 5 and 20 are trading days later.
create table if not exists public.stock_pick_prices (
  pick_date date not null references public.stock_picks(pick_date) on delete cascade,
  horizon_days integer not null check (horizon_days in (0, 1, 5, 20)),
  pick_price double precision check (pick_price > 0 and pick_price < 'Infinity'::double precision),
  spy_price double precision check (spy_price > 0 and spy_price < 'Infinity'::double precision),
  primary key (pick_date, horizon_days),
  constraint stock_pick_prices_has_a_price check (num_nonnulls(pick_price, spy_price) > 0)
);

create table if not exists public.market_data_cache (
  provider text not null,
  cache_key text not null,
  response jsonb not null,
  fetched_at timestamptz not null default now(),
  ttl_seconds integer not null check (ttl_seconds > 0),
  primary key (provider, cache_key)
);

-- Version 1 matches DEFAULT_WEIGHTS in stock_of_the_day_service.py. A re-run changes nothing.
insert into public.factor_weight_sets (version, is_active, notes)
values (1, true, 'Initial default weights per product spec')
on conflict (version) do nothing;

insert into public.factor_weights (version, factor_code, weight) values
  (1, 'momentum', 0.20),
  (1, 'volume', 0.15),
  (1, 'analyst_revision', 0.15),
  (1, 'news_sentiment', 0.20),
  (1, 'technical_setup', 0.10),
  (1, 'vol_adjusted_momentum', 0.20)
on conflict (version, factor_code) do nothing;

commit;
