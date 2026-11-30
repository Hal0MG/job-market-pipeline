-- A weekly share of postings can never fall outside 0..1, and a skill count can never exceed its denominator.
select *
from {{ ref('mart_weekly_skill_share') }}
where share_of_postings < 0 or share_of_postings > 1
   or postings_with_skill > postings
