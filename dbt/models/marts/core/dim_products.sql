-- Master catalog, plus how differently the POS vendors name each product.

with name_variants as (
    select
        product_id,
        count(distinct vendor_product_name) as vendor_name_variants,
        count(distinct vendor) as vendors_carrying
    from {{ ref('int_products__vendor_map') }}
    group by 1
)

select
    catalog.product_id,
    catalog.product_name,
    catalog.brand,
    catalog.category,
    catalog.strain,
    catalog.weight_g,
    catalog.thc_mg,
    catalog.thc_pct,
    catalog.list_price,
    coalesce(name_variants.vendor_name_variants, 0) as vendor_name_variants,
    coalesce(name_variants.vendors_carrying, 0) as vendors_carrying,
    {{ audit_columns() }}
from {{ ref('product_catalog') }} as catalog
left join name_variants using (product_id)
