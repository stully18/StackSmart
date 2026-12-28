-- StackSmart on Neon, 004: calculated values, so none of them is stored twice.
-- security_invoker makes each view obey the caller's row-level security.
begin;

-- Dollar amounts always add up to the plan's monthly_amount, to the cent. Same rule as the plan
-- generator in ai_financial_planner.py; change both together. Largest percentage first, then
-- ticker: each fund gets its share rounded half up, capped at what is left, and the last fund
-- gets whatever remains.
create or replace view public.plan_allocation_details
with (security_invoker = true) as
with shares as (
  select a.plan_id, a.ticker, a.percentage, a.reason, a.price_at_recommendation,
         p.monthly_amount as plan_amount,
         sum(round(p.monthly_amount * a.percentage / 100, 2)) over running as running_share,
         round(p.monthly_amount * a.percentage / 100, 2) as share,
         row_number() over running as position,
         count(*) over (partition by a.plan_id) as fund_count
  from public.plan_allocations a
  join public.plans p on p.plan_id = a.plan_id
  window running as (partition by a.plan_id order by a.percentage desc, a.ticker collate "C"
                     rows between unbounded preceding and current row)
)
select s.plan_id,
       s.ticker,
       f.name,
       f.category,
       f.expense_ratio,
       s.percentage,
       case when s.position = s.fund_count then s.plan_amount
            else least(s.plan_amount, s.running_share) end
         - least(s.plan_amount, s.running_share - s.share) as monthly_amount,
       s.reason,
       s.price_at_recommendation
from shares s
join public.funds f on f.ticker = s.ticker;

-- weight is the rescaled weight: factors with no data get 0 and the rest grow to fill the total.
create or replace view public.stock_pick_factor_scores
with (security_invoker = true) as
with joined as (
  select p.pick_date,
         w.factor_code,
         f.raw_value,
         coalesce(f.zscore, 0) as zscore,
         case when f.raw_value is null then 0 else w.weight end as usable_weight,
         sum(w.weight) over (partition by p.pick_date) as total_weight,
         sum(case when f.raw_value is null then 0 else w.weight end)
           over (partition by p.pick_date) as available_weight
  from public.stock_picks p
  join public.factor_weights w on w.version = p.weights_version
  left join public.stock_pick_factors f
    on f.pick_date = p.pick_date and f.factor_code = w.factor_code
), weighted as (
  select pick_date, factor_code, raw_value, zscore,
         coalesce(usable_weight * total_weight / nullif(available_weight, 0), 0)::double precision as weight
  from joined
)
select pick_date, factor_code, raw_value, zscore, weight,
       zscore * weight as weighted_contribution
from weighted;

create or replace view public.stock_pick_results
with (security_invoker = true) as
select p.pick_date,
       p.ticker,
       p.weights_version,
       p.created_at,
       sum(s.weighted_contribution) as composite_score,
       jsonb_object_agg(s.factor_code, jsonb_build_object(
         'raw_value', s.raw_value,
         'zscore', s.zscore,
         'weight', s.weight,
         'weighted_contribution', s.weighted_contribution)) as factor_breakdown
from public.stock_picks p
join public.stock_pick_factor_scores s on s.pick_date = p.pick_date
group by p.pick_date, p.ticker, p.weights_version, p.created_at;

-- Returns are fractions: 0.05 means 5%.
create or replace view public.stock_pick_performance
with (security_invoker = true) as
with prices as (
  select pick_date,
         max(pick_price) filter (where horizon_days = 0)  as price_at_pick,
         max(pick_price) filter (where horizon_days = 1)  as price_1d,
         max(pick_price) filter (where horizon_days = 5)  as price_5d,
         max(pick_price) filter (where horizon_days = 20) as price_20d,
         max(spy_price)  filter (where horizon_days = 0)  as spy_price_at_pick,
         max(spy_price)  filter (where horizon_days = 1)  as spy_price_1d,
         max(spy_price)  filter (where horizon_days = 5)  as spy_price_5d,
         max(spy_price)  filter (where horizon_days = 20) as spy_price_20d
  from public.stock_pick_prices
  group by pick_date
)
select k.pick_date,
       k.ticker,
       r.price_at_pick,
       r.price_1d,
       r.price_5d,
       r.price_20d,
       r.price_1d  / r.price_at_pick - 1 as return_1d,
       r.price_5d  / r.price_at_pick - 1 as return_5d,
       r.price_20d / r.price_at_pick - 1 as return_20d,
       r.spy_price_1d  / r.spy_price_at_pick - 1 as spy_return_1d,
       r.spy_price_5d  / r.spy_price_at_pick - 1 as spy_return_5d,
       r.spy_price_20d / r.spy_price_at_pick - 1 as spy_return_20d
from public.stock_picks k
join prices r on r.pick_date = k.pick_date;

commit;
