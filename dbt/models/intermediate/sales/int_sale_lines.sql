{{ config(materialized='table') }}

/*
    One row per sale line across all vendors, mapped to the master catalog.
    All amounts pre-tax.

    Order-level discounts (GreenTill order discount, Canopy ticket discount)
    are spread across lines in proportion to each line's post-line-discount
    amount, so line net_amount supports product-level revenue. Rounding the
    allocation to cents can leave a sale's lines a cent off its net_amount;
    int_sales is the source of truth for sale totals.
*/

with sales as (
    select sale_key, vendor, vendor_sale_id, order_discount_amount
    from {{ ref('int_sales') }}
),

product_map as (
    select * from {{ ref('int_products__vendor_map') }}
),

stores as (
    select store_id, total_tax_rate from {{ ref('int_stores') }}
),

leafledger as (
    select
        'leafledger:' || l.order_id as sale_key,
        'leafledger:' || l.order_line_id as sale_line_key,
        l.line_id as line_number,
        'leafledger' as vendor,
        l.vendor_product_id as vendor_product_key,
        l.product_name as vendor_product_name,
        l.category,
        l.quantity,
        l.unit_price,
        l.gross_amount,
        l.discount_amount as line_discount_amount
    from {{ ref('stg_leafledger__order_lines') }} as l
),

greentill as (
    select
        'greentill:' || l.receipt_id,
        'greentill:' || l.receipt_line_id,
        l.line_no,
        'greentill',
        l.product_name,
        l.product_name,
        l.category,
        l.quantity,
        l.unit_price,
        l.gross_amount,
        l.discount_amount
    from {{ ref('stg_greentill__receipt_lines') }} as l
),

canopy as (
    select
        'canopy:' || l.ticket_id,
        'canopy:' || l.line_id,
        row_number() over (partition by l.ticket_id order by l.line_id),
        'canopy',
        l.product_id::string,
        p.product_name,
        p.category,
        l.quantity,
        round(round(l.line_total_incl_tax / (1 + s.total_tax_rate), 2) / l.quantity, 2),
        round(l.line_total_incl_tax / (1 + s.total_tax_rate), 2),
        0::number(12, 2)
    from {{ ref('stg_canopy__ticket_lines') }} as l
    inner join {{ ref('stg_canopy__tickets') }} as t using (ticket_id)
    inner join stores as s using (store_id)
    left join {{ ref('stg_canopy__products') }} as p using (product_id)
),

unioned as (
    select * from leafledger
    union all
    select * from greentill
    union all
    select * from canopy
),

with_alloc as (
    select
        u.*,
        sales.order_discount_amount,
        u.gross_amount - u.line_discount_amount as pre_order_discount_amount,
        sum(u.gross_amount - u.line_discount_amount) over (partition by u.sale_key)
            as sale_pre_order_discount_amount
    from unioned as u
    -- inner join drops GreenTill return-receipt lines (returns aren't sales)
    inner join sales using (sale_key)
)

select
    w.sale_line_key,
    w.sale_key,
    w.line_number,
    w.vendor,
    pm.product_id,
    pm.match_method as product_match_method,
    w.vendor_product_key,
    w.vendor_product_name,
    w.category,
    w.quantity,
    w.unit_price,
    w.gross_amount,
    w.line_discount_amount,
    coalesce(round(
        w.order_discount_amount * w.pre_order_discount_amount
        / nullif(w.sale_pre_order_discount_amount, 0),
        2
    ), 0)::number(12, 2) as allocated_order_discount_amount,
    w.pre_order_discount_amount - allocated_order_discount_amount as net_amount
from with_alloc as w
left join product_map as pm
    on pm.vendor = w.vendor
    and pm.vendor_product_key = w.vendor_product_key
