select
    store_id,
    store_name,
    city,
    market,
    vendor as pos_vendor,
    timezone,
    license_number,
    total_tax_rate,
    {{ audit_columns() }}
from {{ ref('int_stores') }}
