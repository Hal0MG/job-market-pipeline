-- A share of postings can never fall outside 0..1.
select * from {{ ref('mart_skill_demand') }}
where share_of_postings < 0 or share_of_postings > 1
