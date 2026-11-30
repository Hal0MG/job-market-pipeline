{#
  The few places DuckDB and BigQuery SQL differ, so every model runs on both targets (dev = DuckDB, bigquery).

  Regex patterns written in a model go inside a call block, so Jinja never touches their backslashes:
      {% call regex_match('t') %}\bml\b|machine learning{% endcall %}
  On BigQuery the pattern becomes a raw string r'...'; on DuckDB a plain '...' (DuckDB does not process escapes).
#}

{% macro regex_match(expr) -%}
  {%- set pattern = caller() | trim -%}
  {%- if target.type == 'bigquery' -%}
    regexp_contains({{ expr }}, r'{{ pattern }}')
  {%- else -%}
    regexp_matches({{ expr }}, '{{ pattern }}')
  {%- endif -%}
{%- endmacro %}

{# A regex test where the pattern is a column (the skills seed). #}
{% macro regex_match_column(expr, pattern_column) -%}
  {%- if target.type == 'bigquery' -%}
    regexp_contains({{ expr }}, {{ pattern_column }})
  {%- else -%}
    regexp_matches({{ expr }}, {{ pattern_column }})
  {%- endif -%}
{%- endmacro %}

{# Collector timestamps are ISO 8601 strings such as 2026-11-18T01:45:48+00:00. #}
{% macro to_timestamp(expr) -%}
  {%- if target.type == 'bigquery' -%}
    safe.parse_timestamp('%Y-%m-%dT%H:%M:%E*S%Ez', {{ expr }})
  {%- else -%}
    cast({{ expr }} as timestamptz)
  {%- endif -%}
{%- endmacro %}

{# A date string, or null when it does not parse. #}
{% macro to_date_or_null(expr) -%}
  {%- if target.type == 'bigquery' -%}
    safe_cast({{ expr }} as date)
  {%- else -%}
    try_cast({{ expr }} as date)
  {%- endif -%}
{%- endmacro %}


{# Whole days from start_date to end_date. #}
{% macro days_between(start_date, end_date) -%}
  {%- if target.type == 'bigquery' -%}
    date_diff({{ end_date }}, {{ start_date }}, day)
  {%- else -%}
    date_diff('day', {{ start_date }}, {{ end_date }})
  {%- endif -%}
{%- endmacro %}

{# The Monday that starts the ISO week of a date. #}
{% macro week_start(date_expr) -%}
  {%- if target.type == 'bigquery' -%}
    date_trunc({{ date_expr }}, isoweek)
  {%- else -%}
    cast(date_trunc('week', {{ date_expr }}) as date)
  {%- endif -%}
{%- endmacro %}

{# The UTC calendar date of a timestamp, whatever the session time zone (DuckDB casts in the session zone). #}
{% macro utc_date(ts) -%}
  {%- if target.type == 'bigquery' -%}
    date({{ ts }}, 'UTC')
  {%- else -%}
    cast(timezone('UTC', {{ ts }}) as date)
  {%- endif -%}
{%- endmacro %}
