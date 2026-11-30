-- Current Canopy product master with units normalized:
-- weight in grams (cannabis convention: 1 oz = 28 g), edible potency in mg THC.

with products as (
    {{ cdc_current_state(source('raw', 'canopy_products'), 'product_id') }}
)

select
    raw:product_id::number as product_id,
    raw:sku::string as sku,
    raw:upc::string as upc,
    raw:name::string as product_name,
    lower(raw:category::string) as category,
    raw:strain::string as strain,
    raw:thc_pct::number(5, 1) as thc_pct,
    raw:net_weight::number(10, 2) as net_weight,
    raw:uom::string as uom,
    case raw:uom::string
        when 'g' then raw:net_weight::number(10, 2)
        when 'oz' then raw:net_weight::number(10, 2) * 28
    end::number(6, 2) as weight_g,
    iff(raw:uom::string = 'mg', raw:net_weight::number(6, 0), null) as thc_mg,
    is_deleted,
    {{ audit_columns() }}
from products
