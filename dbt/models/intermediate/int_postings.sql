-- Each posting as of its latest snapshot, classified by role family and seniority.
-- Regex patterns sit in call blocks (macros/cross_db.sql) so the same rules run on DuckDB and BigQuery.
with latest as (
    select *
    from {{ ref('stg_postings') }}
    where true  -- BigQuery needs a WHERE next to QUALIFY
    qualify row_number() over (partition by posting_id order by snapshot_date desc) = 1
),

classified as (
    select
        *,
        (filter_reason is null or filter_reason not like 'title: not a data%')
          -- AI-training, rating and annotation gigs ("Biology - Graduates - AI Training", "AI Data Rater")
          -- pass the collector's title filter but are not data roles (4,166 postings on 2026-11-22).
          and not {% call regex_match("coalesce(lower(title), '')") %}ai train|train(ing)? ai|ai tutor|\brater\b|data label|annotat|(data|research|recording) contributor|participants?\b|evaluation specialist|ai (code|voice|web search) evaluat|evaluator\b|teleoperat|data collection operator|generative ai associate|human.in.the.loop|flexible hours|ai power user{% endcall %}
            as is_data_role,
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
        -- "AI" alone is not enough: "Product Manager, AI Agents" or "AI Strategist" go to Other data.
        when {% call regex_match('t') %}machine learning|\bml\b|\bmlops|deep learning|applied scien|research (engineer|scien)|computer vision|\bnlp\b|\bllms?\b{% endcall %}
          or ({% call regex_match('t') %}\bai\b|\bgenai\b|artificial intelligence{% endcall %}
              and {% call regex_match('t') %}engineer|scien|research|develop|architect|programm|model{% endcall %}) then 'ML / AI'
        when {% call regex_match('t') %}data engineer|analytics engineer|etl|data platform|data infrastructure{% endcall %} then 'Data engineering'
        when {% call regex_match('t') %}scien|statistic|quantitative|quant\b{% endcall %} then 'Data science'
        -- An analyst title needs a data word to count as Analytics. "Tax Analyst" or "Security Analyst" go to Other data.
        when {% call regex_match('t') %}analy|\bbi\b|business intelligence|insight|reporting{% endcall %}
          and {% call regex_match('t') %}data|analytics|\bbi\b|business intelligence|insight|reporting|statistic|sql|tableau|power ?bi|looker|dashboard|metric|measurement|(product|marketing|growth|web|digital) analy{% endcall %} then 'Analytics'
        else 'Other data'
    end as role_family,
    case
        when {% call regex_match('t') %}intern\b|internship|co-op|\bcoop\b|apprentice|werkstudent|working student|praktik|stagiaire|^\W*stage\b|\bstage de\b{% endcall %} then 'Intern'
        when filter_reason = 'title: senior'
          or {% call regex_match('t') %}senior|\bsr\.?\b|staff|principal|\blead\b|manager|director|head of|\biii\b|\biv\b{% endcall %} then 'Senior'
        when {% call regex_match('t') %}new grad|entry|junior|\bjr\.?\b|associate|graduate|early.career|\bgrads?\b|\btrainee\b|\blevel 1([^-/]|$)|\bi\b$|\b1\b${% endcall %} then 'Entry level'
        else 'Mid / unspecified'
    end as seniority
from classified
