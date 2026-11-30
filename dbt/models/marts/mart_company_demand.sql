-- How many data roles each company has, and how many are entry level.
with data_roles as (
    select * from {{ ref('int_postings') }} where is_data_role
),

-- The company's most common role family. Ties go to the alphabetically first family, so reruns agree.
family_rank as (
    select
        company,
        role_family,
        row_number() over (partition by company order by count(*) desc, role_family) as rn
    from data_roles
    group by company, role_family
)

select
    d.company,
    count(*)                                                            as data_postings,
    count(case when d.seniority in ('Entry level', 'Intern') then 1 end) as entry_level_postings,
    count(case when d.seniority = 'Senior' then 1 end)                  as senior_postings,
    count(case when not d.is_closed then 1 end)                         as open_postings,
    round(avg(case when d.is_remote then 1 else 0 end), 3)              as remote_share,
    max(f.role_family)                                                  as main_role_family
from data_roles d
left join family_rank f
  on f.company = d.company and f.rn = 1
group by d.company
