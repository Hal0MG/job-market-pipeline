-- The risk set must shrink by exactly the closures and censorings of the previous day,
-- and the 'All data roles' rows must add up to the role families.
with ordered as (
    select
        role_family,
        t_days,
        at_risk,
        events,
        censored,
        lead(at_risk) over (partition by role_family order by t_days) as next_at_risk
    from {{ ref('mart_posting_survival') }}
),

broken_chain as (
    select role_family, t_days, 'risk set does not shrink by events + censored' as problem
    from ordered
    where next_at_risk is not null and next_at_risk <> at_risk - events - censored
       or next_at_risk is null and at_risk <> events + censored
),

totals as (
    select
        sum(case when role_family = 'All data roles' then events + censored else 0 end)  as all_rows,
        sum(case when role_family <> 'All data roles' then events + censored else 0 end) as family_rows
    from {{ ref('mart_posting_survival') }}
)

select role_family, t_days, problem from broken_chain
union all
select 'All data roles', null, 'all-roles total differs from the sum of role families'
from totals
where all_rows <> family_rows
