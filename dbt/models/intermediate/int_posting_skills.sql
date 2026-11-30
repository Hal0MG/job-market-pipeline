-- Which skills each data-role posting asks for: one row per posting and skill.
select
    p.posting_id,
    s.skill,
    s.category
from {{ ref('int_postings') }} p
join {{ ref('stg_descriptions') }} d using (posting_id)
join {{ ref('skills') }} s
  on {{ regex_match_column('d.description_lower', 's.pattern') }}
where p.is_data_role
