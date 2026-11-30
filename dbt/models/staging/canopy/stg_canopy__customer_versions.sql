-- Every version of every Canopy customer (inserts and updates), not just the
-- current state. Identity matching needs old phones/emails too, because other
-- vendors may have seen the customer before the change.

select
    raw:customer_id::number as customer_id,
    raw:_seq::number as change_seq,
    raw:_op::string as change_op,
    {{ epoch_ms_to_utc('raw:_ts_ms') }} as changed_at_utc,
    raw:first_name::string as first_name,
    raw:last_name::string as last_name,
    {{ normalize_email('raw:email::string') }} as email,
    {{ normalize_phone('raw:phone::string') }} as phone,
    raw:dob::date as dob,
    {{ audit_columns() }}
from {{ source('raw', 'canopy_customers') }}
where raw:_op::string in ('I', 'U')
