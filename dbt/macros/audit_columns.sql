{#-
    Audit columns: when this model's build wrote each row (UTC).

    The value is the dbt run's start time, compiled in as a literal so a view
    keeps its build time instead of returning the current time on every query.

    Full rebuild (today): every row in a table carries the same run timestamp.
    Incremental (later), with the merge strategy:
      - new rows (the merge's insert branch) get every column, so both audit
        columns are set to that run's timestamp
      - existing rows (the merge's update branch) keep their audit_created_dt,
        because merge_exclude_columns=['audit_created_dt'] leaves it out of
        the update list; audit_updated_dt moves to the current run
    audit_updated_dt is the watermark downstream incremental models filter on.
-#}

{% macro audit_timestamp() -%}
    '{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}'::timestamp_ntz
{%- endmacro %}

{% macro audit_columns() -%}
    {{ audit_timestamp() }} as audit_created_dt,
    {{ audit_timestamp() }} as audit_updated_dt
{%- endmacro %}
