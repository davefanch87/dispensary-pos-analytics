{{ config(
    materialized='incremental',
    unique_key='sale_line_key',
    incremental_strategy='merge',
    merge_exclude_columns=['audit_created_dt'],
    on_schema_change='append_new_columns'
) }}

/*
    One row per sale line, with the sale's store, date, customer and status
    copied on so product analysis needs no join. Sum money from fct_sales for
    sale totals (line amounts can be a cent off after discount allocation).

    Incremental: a run reprocesses a line when the line OR its sale was written
    upstream after this table's latest audit_updated_dt. The sale side matters:
    a refund changes only int_sales.sale_status, yet the line's revenue_amount
    must drop to 0.
*/

{% if is_incremental() %}
    {% set watermark %}(select max(audit_updated_dt) from {{ this }}){% endset %}
{% endif %}

select
    lines.sale_line_key,
    lines.sale_key,
    lines.product_id,
    sales.store_id,
    sales.customer_key,
    sales.business_date,
    sales.sale_status,
    sales.vendor,
    lines.vendor_product_name,
    lines.category,
    lines.quantity,
    lines.unit_price,
    lines.gross_amount,
    lines.line_discount_amount + lines.allocated_order_discount_amount as discount_amount,
    lines.net_amount,
    iff(sales.sale_status = 'completed', lines.net_amount, 0) as revenue_amount,
    {{ audit_columns() }}
from {{ ref('int_sale_lines') }} as lines
inner join {{ ref('int_sales') }} as sales using (sale_key)
{% if is_incremental() %}
where lines.audit_updated_dt > {{ watermark }}
    or sales.audit_updated_dt > {{ watermark }}
{% endif %}
