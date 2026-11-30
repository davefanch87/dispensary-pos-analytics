{{ config(materialized='table') }}

-- All vendors' sale lines in one table: a plain union of the per-vendor
-- conform models plus the catalog product each vendor product maps to.

{% set vendor_models = [
    'int_leafledger__sale_lines',
    'int_greentill__sale_lines',
    'int_canopy__sale_lines',
] %}

with unioned as (
    {% for m in vendor_models %}
    select * from {{ ref(m) }}
    {% if not loop.last %}union all{% endif %}
    {% endfor %}
)

select
    unioned.* exclude (audit_created_dt, audit_updated_dt),
    product_map.product_id,
    product_map.match_method as product_match_method,
    {{ audit_columns() }}
from unioned
left join {{ ref('int_products__vendor_map') }} as product_map
    on product_map.vendor = unioned.vendor
    and product_map.vendor_product_key = unioned.vendor_product_key
