-- Kaplan-Meier survival of data-role postings, by role family plus an 'All data roles' row set.
-- Clock: days from the day the collector first saw a posting (first_seen_at) to the last day it saw the posting open
-- (last_seen_at). A closed posting ('gone') is an event at that day. An open posting is right-censored at its own
-- last_seen_at, the last time the collector confirmed it was still up. See schema.yml for why this clock and this
-- censoring date were chosen. Days are UTC calendar dates on both DuckDB and BigQuery.
-- One row per role family and day t where at least one posting closed or was censored.
--   at_risk   postings still being followed at the start of day t (closed or censored on day t or later)
--   events    postings that closed at day t
--   censored  open postings whose follow-up ends at day t
--   survival  product-limit estimate S(t) = product over days u <= t of (1 - events_u / at_risk_u)
-- The product is computed as exp(sum(ln(1 - d/n))), which runs on DuckDB and BigQuery. A day where every posting at
-- risk closes (d = n) would need ln(0), so it is flagged instead and S(t) is 0 from that day on.
with postings as (
    select
        role_family,
        {{ days_between(utc_date('first_seen_at'), utc_date('last_seen_at')) }} as t_days,
        case when is_closed then 1 else 0 end as closed
    from {{ ref('int_postings') }}
    where is_data_role
      and first_seen_at is not null
      and last_seen_at is not null
      and last_seen_at >= first_seen_at
),

grouped as (
    select role_family, t_days, closed from postings
    union all
    select 'All data roles' as role_family, t_days, closed from postings
),

by_day as (
    select
        role_family,
        t_days,
        sum(closed)     as events,
        sum(1 - closed) as censored
    from grouped
    group by role_family, t_days
),

risk as (
    select
        *,
        sum(events + censored) over (
            partition by role_family order by t_days desc
            rows between unbounded preceding and current row
        ) as at_risk
    from by_day
),

steps as (
    select
        *,
        max(case when events = at_risk then 1 else 0 end) over (
            partition by role_family order by t_days
            rows between unbounded preceding and current row
        ) as reached_zero,
        sum(case when events < at_risk then ln(1 - 1.0 * events / at_risk) else 0 end) over (
            partition by role_family order by t_days
            rows between unbounded preceding and current row
        ) as log_survival
    from risk
)

select
    role_family,
    t_days,
    at_risk,
    events,
    censored,
    case when reached_zero = 1 then 0 else round(exp(log_survival), 6) end as survival
from steps
