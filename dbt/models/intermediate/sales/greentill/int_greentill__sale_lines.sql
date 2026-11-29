-- Return-receipt lines drop out via the join to int_greentill__sales
-- (returns are folded into the original sale as a refund).

with prepared as (
    select
        'greentill:' || receipt_id as sale_key,
        'greentill:' || receipt_line_id as sale_line_key,
        line_no as line_number,
        'greentill' as vendor,
        product_name as vendor_product_key,
        product_name as vendor_product_name,
        category,
        quantity,
        unit_price,
        gross_amount,
        discount_amount as line_discount_amount
    from {{ ref('stg_greentill__receipt_lines') }}
)

{{ select_conformed_sale_lines('prepared', ref('int_greentill__sales')) }}
