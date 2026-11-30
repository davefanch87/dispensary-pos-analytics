/*
    Map every vendor product to the master catalog (product_catalog seed).

    Match order:
      1. sku         exact SKU match (LeafLedger, Canopy)
      2. name_size   name + category + weight/potency (LeafLedger rows with no
                     SKU, Canopy fallback, and all GreenTill typed names)
    match_method records which rule fired, so match quality is auditable.
*/

with catalog as (
    select
        product_id,
        sku,
        lower(product_name) as name_key,
        category,
        weight_g,
        thc_mg
    from {{ ref('product_catalog') }}
),

vendor_products as (
    select distinct
        'leafledger' as vendor,
        vendor_product_id as vendor_product_key,
        product_name as vendor_product_name,
        sku,
        lower(product_name) as name_key,
        category,
        weight_g,
        thc_mg
    from {{ ref('stg_leafledger__order_lines') }}

    union all

    select
        'canopy',
        product_id::string,
        product_name,
        sku,
        lower(product_name),
        category,
        weight_g,
        thc_mg
    from {{ ref('stg_canopy__products') }}

    union all

    select
        'greentill',
        product_name,
        product_name,
        null,
        base_name,
        category,
        weight_g,
        thc_mg
    from {{ ref('int_products__greentill_parsed') }}
)

select
    vp.vendor,
    vp.vendor_product_key,
    vp.vendor_product_name,
    vp.category,
    coalesce(by_sku.product_id, by_name.product_id) as product_id,
    case
        when by_sku.product_id is not null then 'sku'
        when by_name.product_id is not null then 'name_size'
    end as match_method,
    {{ audit_columns() }}
from vendor_products as vp
left join catalog as by_sku
    on by_sku.sku = vp.sku
left join catalog as by_name
    on by_sku.product_id is null
    and by_name.name_key = vp.name_key
    and by_name.category = vp.category
    and equal_null(by_name.weight_g, vp.weight_g)
    and equal_null(by_name.thc_mg, vp.thc_mg)
