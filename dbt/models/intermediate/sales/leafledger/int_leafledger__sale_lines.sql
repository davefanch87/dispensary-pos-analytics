with prepared as (
    select
        'leafledger:' || order_id as sale_key,
        'leafledger:' || order_line_id as sale_line_key,
        line_id as line_number,
        'leafledger' as vendor,
        vendor_product_id as vendor_product_key,
        product_name as vendor_product_name,
        category,
        quantity,
        unit_price,
        gross_amount,
        discount_amount as line_discount_amount
    from {{ ref('stg_leafledger__order_lines') }}
)

{{ select_conformed_sale_lines('prepared', ref('int_leafledger__sales')) }}
