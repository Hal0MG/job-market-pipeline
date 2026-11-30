-- Within a role family, S(t) can only stay the same or drop as t grows. The 1e-9 allows for float rounding.
with ordered as (
    select
        role_family,
        t_days,
        survival,
        lag(survival) over (partition by role_family order by t_days) as previous_survival
    from {{ ref('mart_posting_survival') }}
)
select *
from ordered
where survival > previous_survival + 1e-9
