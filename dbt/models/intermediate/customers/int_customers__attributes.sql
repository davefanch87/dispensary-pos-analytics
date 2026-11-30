/*
    Identifying attributes observed for each vendor customer record, over time.

    A "record" is how a vendor identifies a customer:
      leafledger:<loyalty_id>          (phone, name, DOB; no email)
      canopy:<customer_id>             (phone, email, name, DOB)
      greentill:<phone>|<email>        (no customer id at all, and no DOB,
                                        so each distinct contact pair is a record)

    One row per (record, attribute type, value). Attributes that link records:
      phone      10-digit normalized
      email      lower/trimmed
      name_dob   first|last|dob (only where DOB is known)
*/

with observations as (
    select distinct
        'leafledger:' || loyalty_id as record_key,
        'leafledger' as vendor,
        customer_phone as phone,
        null::string as email,
        customer_first_name as first_name,
        customer_last_name as last_name,
        customer_dob as dob
    from {{ ref('stg_leafledger__orders') }}
    where loyalty_id is not null

    union all

    select distinct
        'canopy:' || customer_id,
        'canopy',
        phone,
        email,
        first_name,
        last_name,
        dob
    from {{ ref('stg_canopy__customer_versions') }}

    union all

    select distinct
        'greentill:' || coalesce(customer_phone, '-') || '|' || coalesce(customer_email, '-'),
        'greentill',
        customer_phone,
        customer_email,
        customer_first_name,
        customer_last_name,
        null::date
    from {{ ref('stg_greentill__receipts') }}
    where customer_phone is not null or customer_email is not null
),

unpivoted as (
    select record_key, vendor, 'phone' as attr_type, phone as attr_value
    from observations
    where phone is not null

    union all

    select record_key, vendor, 'email', email
    from observations
    where email is not null

    union all

    select
        record_key,
        vendor,
        'name_dob',
        lower(first_name) || '|' || lower(last_name) || '|' || dob::string
    from observations
    where dob is not null and first_name is not null and last_name is not null
)

select distinct record_key, vendor, attr_type, attr_value,
    {{ audit_columns() }}
from unpivoted
