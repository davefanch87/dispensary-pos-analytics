{{ config(materialized='table') }}

-- All vendors' sales in one table: a plain union of the per-vendor conform
-- models (identical columns, enforced by model contracts) plus the resolved
-- customer. Adding a vendor = one more model in this list.

{% set vendor_models = ['int_leafledger__sales', 'int_greentill__sales', 'int_canopy__sales'] %}

with unioned as (
    {% for m in vendor_models %}
    select * from {{ ref(m) }}
    {% if not loop.last %}union all{% endif %}
    {% endfor %}
)

select
    unioned.* exclude (audit_created_dt, audit_updated_dt),
    identity.customer_key,
    {{ audit_columns() }}
from unioned
left join {{ ref('int_customers__identity_map') }} as identity
    on identity.record_key = unioned.customer_record_key
