/*
    What the same catalog product actually sells for, by market and month.
      avg_shelf_price     gross / units: the price on the menu
      avg_realized_price  net / units: what customers paid after discounts
      price_vs_list       shelf price relative to catalog list price
    Completed sales only.
*/

with lines as (
    select
        lines.product_id,
        stores.market,
        date_trunc(month, lines.business_date) as month_start,
        lines.store_id,
        lines.quantity,
        lines.gross_amount,
        lines.net_amount
    from {{ ref('fct_sale_lines') }} as lines
    inner join {{ ref('dim_stores') }} as stores using (store_id)
    where lines.sale_status = 'completed'
)

select
    lines.month_start,
    lines.market,
    lines.product_id,
    products.product_name,
    products.category,
    products.list_price,
    count(distinct lines.store_id) as stores_selling,
    sum(lines.quantity) as units_sold,
    sum(lines.net_amount) as net_revenue,
    round(sum(lines.gross_amount) / sum(lines.quantity), 2) as avg_shelf_price,
    round(sum(lines.net_amount) / sum(lines.quantity), 2) as avg_realized_price,
    round(1 - sum(lines.net_amount) / nullif(sum(lines.gross_amount), 0), 4) as discount_rate,
    round(sum(lines.gross_amount) / sum(lines.quantity) / products.list_price, 3) as price_vs_list,
    {{ audit_columns() }}
from lines
inner join {{ ref('dim_products') }} as products using (product_id)
group by 1, 2, 3, 4, 5, 6
