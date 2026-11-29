{#-
    Collapse a CDC change log (rows with raw:_op I/U/D and raw:_seq) to the
    current state per key.

    Returns the latest I/U version of every key, plus:
      is_deleted       true when a D row arrived after that version
      deleted_at_utc   when the delete happened
    Deleted keys are kept (soft delete) so voids stay countable downstream.
-#}
{% macro cdc_current_state(relation, key) %}
    with versions as (
        select *
        from {{ relation }}
        where raw:_op::string in ('I', 'U')
        qualify row_number() over (
            partition by raw:{{ key }}::number
            order by raw:_seq::number desc
        ) = 1
    ),

    deletes as (
        select
            raw:{{ key }}::number as key_value,
            max(raw:_seq::number) as delete_seq,
            max({{ epoch_ms_to_utc('raw:_ts_ms') }}) as deleted_at_utc
        from {{ relation }}
        where raw:_op::string = 'D'
        group by 1
    )

    select
        versions.*,
        deletes.key_value is not null as is_deleted,
        deletes.deleted_at_utc
    from versions
    left join deletes
        on deletes.key_value = versions.raw:{{ key }}::number
        and deletes.delete_seq > versions.raw:_seq::number
{% endmacro %}
