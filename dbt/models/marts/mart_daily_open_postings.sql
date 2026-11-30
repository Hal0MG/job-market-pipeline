-- Open data-role postings on each snapshot day. Each daily snapshot adds one point per group.
select
    s.snapshot_date,
    p.role_family,
    p.seniority,
    count(*) as open_postings
from {{ ref('stg_postings') }} s
join {{ ref('int_postings') }} p using (posting_id)
where p.is_data_role
  and s.status <> 'gone'
group by all
