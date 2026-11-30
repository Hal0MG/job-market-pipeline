-- One row per posting per snapshot day, with types fixed.
select
    cast(snapshot_date as date)                  as snapshot_date,
    id                                           as posting_id,
    company_id,
    trim(company)                                as company,
    trim(title)                                  as title,
    ats,
    locations                                    as locations_json,
    coalesce(remote = 1, false)                  as is_remote,
    {{ to_date_or_null('posted_at') }}           as posted_on,
    {{ to_timestamp('first_seen') }}             as first_seen_at,
    {{ to_timestamp('last_seen') }}              as last_seen_at,
    status,
    filter_reason
from {{ source('raw', 'postings') }}
