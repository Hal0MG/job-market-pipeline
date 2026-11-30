-- How long closed data-role postings stayed up, from the posted date to the last day ds-scout saw them.
-- Only postings with a posted date count, and tracking started 2026-11-18, so this gets more reliable as snapshots pile up.
with closed as (
    select
        role_family,
        seniority,
        {{ days_between('posted_on', 'cast(last_seen_at as date)') }} as days_open
    from {{ ref('int_postings') }}
    where is_data_role
      and is_closed
      and posted_on is not null
      and posted_on <= cast(last_seen_at as date)
)

{% if target.type == 'bigquery' %}
-- BigQuery has exact percentiles only as window functions: compute them per group, then keep one row per group.
select
    role_family,
    seniority,
    count(*) over (partition by role_family, seniority)                          as closed_postings,
    percentile_cont(days_open, 0.5) over (partition by role_family, seniority)   as median_days_open,
    percentile_cont(days_open, 0.25) over (partition by role_family, seniority)  as p25_days_open,
    percentile_cont(days_open, 0.75) over (partition by role_family, seniority)  as p75_days_open
from closed
where true
qualify row_number() over (partition by role_family, seniority) = 1
{% else %}
select
    role_family,
    seniority,
    count(*)                         as closed_postings,
    median(days_open)                as median_days_open,
    quantile_cont(days_open, 0.25)   as p25_days_open,
    quantile_cont(days_open, 0.75)   as p75_days_open
from closed
group by all
{% endif %}
