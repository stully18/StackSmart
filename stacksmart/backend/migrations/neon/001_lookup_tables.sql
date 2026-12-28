-- StackSmart on Neon, 001: lookup tables and their fixed rows.
-- Run 001-005 in order, as the database owner. Every file can be re-run safely.
begin;

create table if not exists public.loan_types (
  code text primary key,
  display_name text not null unique
);

create table if not exists public.risk_levels (
  code text primary key,
  display_name text not null unique
);

create table if not exists public.financial_goals (
  code text primary key,
  display_name text not null unique
);

create table if not exists public.event_types (
  code text primary key,
  display_name text not null unique
);

-- expense_ratio is a percent (0.03 means 0.03% a year). Null means the app has no figure for it.
create table if not exists public.funds (
  ticker text primary key check (ticker ~ '^[A-Z][A-Z0-9.-]{0,9}$'),
  name text not null,
  category text not null,
  expense_ratio numeric(6, 4) check (expense_ratio between 0 and 100)
);

insert into public.loan_types (code, display_name) values
  ('student_loan', 'Student loan'),
  ('car_loan', 'Car loan'),
  ('credit_card', 'Credit card'),
  ('personal_loan', 'Personal loan'),
  ('other', 'Other')
on conflict (code) do update set display_name = excluded.display_name;

insert into public.risk_levels (code, display_name) values
  ('conservative', 'Conservative'),
  ('moderate', 'Moderate'),
  ('aggressive', 'Aggressive')
on conflict (code) do update set display_name = excluded.display_name;

insert into public.financial_goals (code, display_name) values
  ('wealth_building', 'Wealth building'),
  ('income_generation', 'Income generation'),
  ('capital_preservation', 'Capital preservation'),
  ('debt_freedom', 'Debt freedom')
on conflict (code) do update set display_name = excluded.display_name;

insert into public.event_types (code, display_name) values
  ('account_created', 'Account created'),
  ('sign_in', 'Signed in'),
  ('sign_out', 'Signed out'),
  ('daily_visit', 'Daily visit'),
  ('loan_added', 'Loan added'),
  ('loan_removed', 'Loan removed'),
  ('loan_saved', 'Loan saved'),
  ('report_spawned', 'Report started'),
  ('report_generated', 'Report generated'),
  ('feedback_submitted', 'Feedback submitted')
on conflict (code) do update set display_name = excluded.display_name;

-- Every fund the backend can recommend. Names, categories and fees are copied from
-- personalized_planner.py, market_data_fetcher.py, investment_planner.py and
-- ai_financial_planner.py. The code holds no real fee for SGOV, so it stays null.
-- HYSA is the backend's existing code for a savings account; savings plans use it at 100%.
insert into public.funds (ticker, name, category, expense_ratio) values
  ('VTI',  'Vanguard Total Stock Market ETF',         'US Total Market',         0.03),
  ('VOO',  'Vanguard S&P 500 ETF',                    'US Large Cap Stocks',     0.03),
  ('VXUS', 'Vanguard Total International Stock ETF',  'International Stocks',    0.07),
  ('BND',  'Vanguard Total Bond Market ETF',          'US Bonds',                0.03),
  ('SGOV', 'iShares 0-3 Month Treasury Bond ETF',     'Short US Treasuries',     null),
  ('AGG',  'iShares Core US Aggregate Bond ETF',      'US Bonds',                0.03),
  ('VNQ',  'Vanguard Real Estate ETF',                'Real Estate (REITs)',     0.12),
  ('QQQ',  'Invesco QQQ Trust',                       'US Technology Stocks',    0.20),
  ('VWO',  'Vanguard Emerging Markets ETF',           'Emerging Markets',        0.08),
  ('VXF',  'Vanguard Extended Market ETF',            'US Small/Mid Cap Stocks', 0.06),
  ('HYSA', 'High-Yield Savings Account',              'Cash/Emergency Fund',     0.00)
on conflict (ticker) do update
  set name = excluded.name, category = excluded.category, expense_ratio = excluded.expense_ratio;

commit;
