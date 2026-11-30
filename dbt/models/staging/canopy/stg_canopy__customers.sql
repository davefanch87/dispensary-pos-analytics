-- Current state of each Canopy customer. Attribute changes (new email, phone,
-- last name) arrive as U rows; history can be kept later with a dbt snapshot.

with customers as (
    {{ cdc_current_state(source('raw', 'canopy_customers'), 'customer_id') }}
)

select
    raw:customer_id::number as customer_id,
    raw:first_name::string as first_name,
    raw:last_name::string as last_name,
    {{ normalize_email('raw:email::string') }} as email,
    {{ normalize_phone('raw:phone::string') }} as phone,
    raw:dob::date as dob,
    is_deleted,
    {{ epoch_ms_to_utc('raw:_ts_ms') }} as last_changed_at_utc,
    raw:_seq::number as last_change_seq,
    {{ audit_columns() }}
from customers
