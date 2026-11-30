select * from {{ ref('mart_posting_lifetime') }}
where p25_days_open < 0
