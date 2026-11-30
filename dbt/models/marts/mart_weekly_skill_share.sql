-- Weekly share of open, described data-role postings that ask for each skill, by role family and seniority.
-- A posting counts in a week (ISO week, starting Monday) if it was open at some point that week: its span from
-- first seen to last seen (UTC dates) overlaps the week, or a snapshot that week shows it open (status not 'gone').
-- The span rule keeps postings that closed early in a week before that week's first snapshot.
-- Only weeks with at least one snapshot get rows.
-- Role family, seniority and skills come from the posting's latest version, so a week's numbers can shift slightly
-- when a title or description changes later. Every skill gets a row in every group and week, including zero shares,
-- so a skill that appears in one week does not drop out of the trend in another.
with snapshot_weeks as (
    select distinct {{ week_start('snapshot_date') }} as week_start
    from {{ ref('stg_postings') }}
),

open_on_snapshot as (
    select
        {{ week_start('snapshot_date') }} as week_start,
        posting_id
    from {{ ref('stg_postings') }}
    where status <> 'gone'
),

open_by_span as (
    select w.week_start, p.posting_id
    from snapshot_weeks w
    join {{ ref('int_postings') }} p
      on  {{ week_start(utc_date('p.first_seen_at')) }} <= w.week_start
      and {{ week_start(utc_date('p.last_seen_at')) }} >= w.week_start
),

open_weeks as (
    select distinct week_start, posting_id
    from (
        select week_start, posting_id from open_on_snapshot
        union all
        select week_start, posting_id from open_by_span
    ) u
),

described as (
    select w.week_start, p.posting_id, p.role_family, p.seniority
    from open_weeks w
    join {{ ref('int_postings') }} p on p.posting_id = w.posting_id
    join {{ ref('stg_descriptions') }} d on d.posting_id = w.posting_id
    where p.is_data_role
),

totals as (
    select week_start, role_family, seniority, count(*) as postings
    from described
    group by week_start, role_family, seniority
),

hits as (
    select d.week_start, d.role_family, d.seniority, k.skill, count(*) as postings_with_skill
    from described d
    join {{ ref('int_posting_skills') }} k on k.posting_id = d.posting_id
    group by d.week_start, d.role_family, d.seniority, k.skill
)

select
    t.week_start,
    t.role_family,
    t.seniority,
    s.category,
    s.skill,
    coalesce(h.postings_with_skill, 0)                          as postings_with_skill,
    t.postings,
    round(coalesce(h.postings_with_skill, 0) / t.postings, 4)   as share_of_postings
from totals t
cross join {{ ref('skills') }} s
left join hits h
  on  h.week_start = t.week_start
  and h.role_family = t.role_family
  and h.seniority = t.seniority
  and h.skill = s.skill
