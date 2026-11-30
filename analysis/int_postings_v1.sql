-- Frozen copy of the first classification rules (dbt/models/intermediate/int_postings.sql at commit 0846a15).
-- analysis/findings.py uses it to compute the before side of the classification fix. Do not edit.
-- Each posting as of its latest snapshot, classified by role family and seniority.
with latest as (
    select *
    from {{ ref('stg_postings') }}
    qualify row_number() over (partition by posting_id order by snapshot_date desc) = 1
),

classified as (
    select
        *,
        (filter_reason is null or filter_reason not like 'title: not a data%') as is_data_role,
        lower(title) as t
    from latest
)

select
    posting_id,
    snapshot_date as last_snapshot_date,
    company_id,
    company,
    title,
    ats,
    locations_json,
    is_remote,
    posted_on,
    first_seen_at,
    last_seen_at,
    status,
    status = 'gone' as is_closed,
    is_data_role,
    case
        when not is_data_role then 'Non-data'
        when regexp_matches(t, 'machine learning|\bml\b|\bai\b|\bmlops|deep learning|applied scien|research (engineer|scien)') then 'ML / AI'
        when regexp_matches(t, 'data engineer|analytics engineer|etl|data platform|data infrastructure') then 'Data engineering'
        when regexp_matches(t, 'scien|statistic|quantitative|quant\b') then 'Data science'
        when regexp_matches(t, 'analy|\bbi\b|business intelligence|insight|reporting') then 'Analytics'
        else 'Other data'
    end as role_family,
    case
        when regexp_matches(t, 'intern\b|internship|co-op|\bcoop\b|apprentice') then 'Intern'
        when filter_reason = 'title: senior'
          or regexp_matches(t, 'senior|\bsr\.?\b|staff|principal|\blead\b|manager|director|head of|\biii\b|\biv\b') then 'Senior'
        when regexp_matches(t, 'new grad|entry|junior|\bjr\.?\b|associate|graduate|early career|\bi\b$|\b1\b$') then 'Entry level'
        else 'Mid / unspecified'
    end as seniority
from classified
