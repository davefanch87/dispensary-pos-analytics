{#- Light-touch parsing helpers shared by staging models. -#}

{% macro cents_to_dollars(col) -%}
    ({{ col }}::number(14, 0) / 100)::number(12, 2)
{%- endmacro %}


{#- "$1,234.50" -> 1234.50 ; "($4.00)" -> -4.00 ; unparseable -> null -#}
{% macro parse_money(col) -%}
    (iff(startswith(trim({{ col }}), '('), -1, 1)
        * try_to_number(regexp_replace({{ col }}, '[^0-9.]', ''), 12, 2))
{%- endmacro %}


{% macro epoch_ms_to_utc(col) -%}
    to_timestamp_ntz({{ col }}::number, 3)
{%- endmacro %}


{#- ISO-8601 string with offset/Z -> timestamp_ntz in UTC -#}
{% macro iso_to_utc(col) -%}
    convert_timezone('UTC', {{ col }}::timestamp_tz)::timestamp_ntz
{%- endmacro %}


{#- Any US phone format -> 10 digits (drops +1 / leading 1); empty -> null -#}
{% macro normalize_phone(col) -%}
    nullif(right(regexp_replace({{ col }}, '[^0-9]', ''), 10), '')
{%- endmacro %}


{% macro normalize_email(col) -%}
    nullif(lower(trim({{ col }})), '')
{%- endmacro %}
