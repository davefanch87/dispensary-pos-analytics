-- One row per GreenTill receipt line. Product names stay as typed by
-- budtenders ("BLUE DREAM - 1/8"); matching to the catalog happens downstream.

select
    store_code || ':' || receipt_no as receipt_id,
    line_no,
    store_code || ':' || receipt_no || ':' || line_no as receipt_line_id,
    trim(item_name) as product_name,
    case category
        when 'Flower' then 'flower'
        when 'Pre-Roll' then 'preroll'
        when 'Vape Cartridge' then 'vape'
        when 'Edible' then 'edible'
        when 'Concentrate' then 'concentrate'
        else lower(category)
    end as category,
    category as vendor_category,
    try_to_number(qty) as quantity,
    {{ parse_money('unit_price') }} as unit_price,
    try_to_number(qty) * {{ parse_money('unit_price') }} as gross_amount,
    {{ parse_money('line_discount') }} as discount_amount,
    {{ audit_columns() }}
from {{ ref('base_greentill__sales_lines') }}
