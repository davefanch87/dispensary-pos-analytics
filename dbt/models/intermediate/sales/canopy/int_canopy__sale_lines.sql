-- Canopy line totals include tax; back it out with the store's combined rate.
-- Canopy has no line-level discounts (the ticket discount is allocated by the
-- shared macro).

with tax_rates as (
    select t.ticket_id, s.total_tax_rate
    from {{ ref('stg_canopy__tickets') }} as t
    inner join {{ ref('int_stores') }} as s
        on s.vendor = 'canopy'
        and s.vendor_store_code = t.vendor_store_code
),

prepared as (
    select
        'canopy:' || l.ticket_id as sale_key,
        'canopy:' || l.line_id as sale_line_key,
        row_number() over (partition by l.ticket_id order by l.line_id) as line_number,
        'canopy' as vendor,
        l.product_id::string as vendor_product_key,
        p.product_name as vendor_product_name,
        p.category,
        l.quantity,
        round(round(l.line_total_incl_tax / (1 + r.total_tax_rate), 2) / l.quantity, 2)
            as unit_price,
        round(l.line_total_incl_tax / (1 + r.total_tax_rate), 2) as gross_amount,
        0 as line_discount_amount
    from {{ ref('stg_canopy__ticket_lines') }} as l
    inner join tax_rates as r using (ticket_id)
    left join {{ ref('stg_canopy__products') }} as p using (product_id)
)

{{ select_conformed_sale_lines('prepared', ref('int_canopy__sales')) }}
