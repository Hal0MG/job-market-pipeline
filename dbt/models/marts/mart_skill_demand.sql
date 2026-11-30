-- Share of data-role postings that ask for each skill, by role family and seniority.
with described as (
    select p.*
    from {{ ref('int_postings') }} p
    join {{ ref('stg_descriptions') }} using (posting_id)
    where p.is_data_role
),

totals as (
    select role_family, seniority, count(*) as postings
    from described
    group by all
),

hits as (
    select d.role_family, d.seniority, k.skill, k.category, count(*) as postings_with_skill
    from described d
    join {{ ref('int_posting_skills') }} k using (posting_id)
    group by all
)

select
    h.role_family,
    h.seniority,
    h.category,
    h.skill,
    h.postings_with_skill,
    t.postings,
    round(h.postings_with_skill / t.postings, 4) as share_of_postings
from hits h
join totals t using (role_family, seniority)
