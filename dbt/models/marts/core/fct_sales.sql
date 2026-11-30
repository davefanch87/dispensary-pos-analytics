{{ config(
    materialized='incremental',
    unique_key='sale_key',
    incremental_strategy='merge',
    merge_exclude_columns=['audit_created_dt'],
    on_schema_change='append_new_columns'
) }}

/*
    One row per sale (all vendors). revenue_amount counts completed sales only:
    voided sales never happened and refunds here are full refunds.

    Incremental: a run reprocesses a sale when the sale OR any of its lines was
    written upstream after this table's latest audit_updated_dt (units comes
    from the lines). New sales are inserted; changed sales are updated, keeping
    their original audit_created_dt.
*/

{% if is_incremental() %}
    {% set watermark %}(select max(audit_updated_dt) from {{ this }}){% endset %}
{% endif %}

with sales as (
    select *
    from {{ ref('int_sales') }}
    {% if is_incremental() %}
    where audit_updated_dt > {{ watermark }}
        or sale_key in (
            select sale_key from {{ ref('int_sale_lines') }}
            where audit_updated_dt > {{ watermark }}
        )
    {% endif %}
),

units as (
    select sale_key, sum(quantity) as units
    from {{ ref('int_sale_lines') }}
    where sale_key in (select sale_key from sales)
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
from sales
inner join units using (sale_key)
