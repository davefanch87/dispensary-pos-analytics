-- One row per sale (all vendors). revenue_amount counts completed sales only:
-- voided sales never happened and refunds here are full refunds.

with units as (
    select sale_key, sum(quantity) as units
    from {{ ref('int_sale_lines') }}
    group by 1
)

select
    sales.sale_key,
    sales.vendor,
    sales.vendor_sale_id,
    sales.store_id,
    sales.customer_key,
    sales.business_date,
    sales.sold_at_utc,
    sales.sale_status,
    sales.customer_key is null as is_walk_in,
    sales.payment_method,
    sales.line_count,
    units.units,
    sales.gross_amount,
    sales.discount_amount,
    sales.net_amount,
    sales.tax_amount,
    sales.total_amount,
    iff(sales.sale_status = 'completed', sales.net_amount, 0) as revenue_amount,
    {{ audit_columns() }}
from {{ ref('int_sales') }} as sales
inner join units using (sale_key)
