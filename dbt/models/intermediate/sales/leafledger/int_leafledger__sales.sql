/*
    LeafLedger orders conformed to the shared sales shape.
    Discounts already sit on lines (LeafLedger pre-allocates order promos), so
    order_discount_amount is 0. Void/refund time is the version's updated_at.
*/

with lines as (
    select
        order_id,
        sum(gross_amount) as gross_amount,
        sum(discount_amount) as line_discount_amount,
        count(*) as line_count
    from {{ ref('stg_leafledger__order_lines') }}
    group by 1
),

prepared as (
    select
        'leafledger' as vendor,
        o.order_id as vendor_sale_id,
        o.vendor_store_code,
        o.created_at_utc as sold_at_utc,
        o.order_status as sale_status,
        iff(o.order_status = 'voided', o.updated_at_utc, null) as voided_at_utc,
        iff(o.order_status = 'refunded', o.updated_at_utc, null) as refunded_at_utc,
        iff(o.loyalty_id is null, null, 'leafledger:' || o.loyalty_id) as customer_record_key,
        l.gross_amount,
        l.line_discount_amount,
        0 as order_discount_amount,
        o.total_tax as tax_amount,
        o.payment_method,
        l.line_count
    from {{ ref('stg_leafledger__orders') }} as o
    inner join lines as l using (order_id)
)

{{ select_conformed_sales('prepared') }}
