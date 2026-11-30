-- Latest description text per posting, lowercased once for skill matching.
select
    id                         as posting_id,
    description,
    lower(description)         as description_lower,
    length(description)        as description_chars
from {{ source('raw', 'descriptions') }}
where true  -- BigQuery needs a WHERE next to QUALIFY
qualify row_number() over (partition by id order by length(description) desc) = 1
