with orders as (
    select * from {{ ref('base_leafledger__orders_latest') }}
),

lines as (
    select
        orders.raw:order_id::string as order_id,
        li.value as line
    from orders,
        lateral flatten(input => orders.raw:line_items) as li
),

line_discounts as (
    select
        lines.order_id,
        lines.line:line_id::number as line_id,
        sum(d.value:amount_cents::number) as discount_cents,
        listagg(d.value:code::string, ',') within group (order by d.index) as discount_codes
    from lines,
        lateral flatten(input => lines.line:discounts) as d
    group by 1, 2
)

select
    lines.order_id,
    lines.line:line_id::number as line_id,
    lines.order_id || '-' || lines.line:line_id::string as order_line_id,
    lines.line:product_id::string as vendor_product_id,
    lines.line:sku::string as sku,
    lines.line:name::string as product_name,
    lines.line:category::string as category,
    lines.line:weight_g::number(6, 2) as weight_g,
    lines.line:thc_mg::number(6, 0) as thc_mg,
    lines.line:qty::number as quantity,
    {{ cents_to_dollars('lines.line:unit_price_cents') }} as unit_price,
    {{ cents_to_dollars('lines.line:qty::number * lines.line:unit_price_cents::number') }} as gross_amount,
    {{ cents_to_dollars('coalesce(line_discounts.discount_cents, 0)') }} as discount_amount,
    line_discounts.discount_codes,
    {{ audit_columns() }}
from lines
left join line_discounts
    on line_discounts.order_id = lines.order_id
    and line_discounts.line_id = lines.line:line_id::number
